"""Sugar Printer helper: phones open a web page from this Mac, the Mac talks to the printer over Wi-Fi (UDP).

Run it (or double-click "Start Sugar Printer.command"), then open the address it prints on a phone
that is on the same Wi-Fi. Set DRY_RUN=1 to print the printer messages instead of sending them.
"""
import json
import os
import secrets
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import designs
import gcodefile
import draw

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("SUGAR_DATA") or HERE  # where the PIN and choices are kept; the Android app sets its own
wifi_address = None  # the Android app fills this in
PRINTER_PORT, LISTEN_PORT = 5286, 52086
WEB_PORT = int(os.environ.get("WEB_PORT", "8765"))
DRY_RUN = os.environ.get("DRY_RUN") == "1"
MAX_TEMP = 180
STATUS_FIELDS = ("curTemp", "tarTemp", "printMode", "isLock", "isHaveMaterial", "isHaveBed", "doorStatus", "currentZ")

printers = {}  # sn -> {"ip", "seen", "status"}
files = {}  # random name -> print file the printer will fetch
heating = {}  # sn -> temperature asked for; the printer only keeps heating while it is repeated
lock = threading.Lock()
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


def load_pin():
    path = os.path.join(DATA, "pin.txt")
    if os.path.exists(path):
        with open(path) as f:
            return f.read().strip()
    pin = f"{secrets.randbelow(10000):04d}"
    with open(path, "w") as f:
        f.write(pin + "\n")
    return pin


def send(message, host):
    udp.sendto(json.dumps(message, separators=(",", ":")).encode(), (host, PRINTER_PORT))


def my_address():
    if wifi_address:
        return wifi_address
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # picks the Wi-Fi address, sends nothing
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def search():
    """Keep looking for printers, the same way the Panda app does."""
    while True:
        base = my_address().rsplit(".", 1)[0]
        for host in ("255.255.255.255", base + ".255"):
            try:
                send({"cmd": "HOST"}, host)
            except OSError:
                pass
        with lock:
            known = len(printers)
        if known < 2:  # some routers drop broadcasts, so also ask each address
            for i in range(1, 255):
                try:
                    send({"cmd": "HOST"}, f"{base}.{i}")
                except OSError:
                    pass
        time.sleep(5)


# Printers whose plate is already out, so it is not sent in and out again between candies.
plate_out = set()
our_print = set()  # printing a file from us, which ends with the plate out


# Where the plate is, [x, y] in mm from home, None when not known. The printer does not report it, and
# moving past an end only grinds the motor, so the arrows are stopped here.
where = {}
ENDS = (170, 245)
ARROWS = {"left": (0, -1), "right": (0, 1), "up": (1, -1), "down": (1, 1)}


def arrow_target(sn, action, value):
    """The new position on the arrow's axis (None if not known). Refuses a move past an end."""
    axis, way = ARROWS[action]
    at = where.get(sn, [None, None])[axis]
    if at is None:
        if way < 0:
            raise ValueError("Press Home first, so the arrows know where the end is")
        return None
    to = at + way * (5 if value == 5 else 1)
    if not 0 <= to <= ENDS[axis]:
        raise ValueError("That is the end. It cannot go further.")
    return to


def note_position(sn, action, to=None):
    at = where.setdefault(sn, [None, None])
    if action in ARROWS:
        at[ARROWS[action][0]] = to
    elif action in ("home", "stop"):
        where[sn] = [0, 0]
    elif action == "load":
        at[1] = 95
    elif action in ("print", "draw"):
        where[sn] = [None, None]


def note_action(sn, action):
    if action in ("load", "ready"):
        plate_out.add(sn)
    elif action in ("print", "draw", "stop", "home", "up", "down"):  # these move the plate
        plate_out.discard(sn)
        our_print.discard(sn)
        if action == "print":
            our_print.add(sn)


def note_status(sn, before, after, silent_for):
    if silent_for > 10:  # it was off or away: the plate could be anywhere
        plate_out.discard(sn)
        our_print.discard(sn)
        where.pop(sn, None)
    elif sn in our_print and before == "1" and after == "0":
        our_print.discard(sn)
        plate_out.add(sn)
        where[sn] = [0, 95]  # where our print file leaves it


def listen():
    while True:
        try:
            data, (ip, _) = udp.recvfrom(4096)
            msg = json.loads(data.decode("utf-8", "replace"))
            if msg.get("cmd") == "HOST" and ip != my_address():
                send({"cmd": "SN"}, ip)
            if msg.get("cmd") not in ("HOST", "SN", "Beat"):  # download and print messages, for troubleshooting
                print(time.strftime("%H:%M:%S"), "printer says", str(msg)[:300], flush=True)
            sn = msg.get("sn")
            if msg.get("cmd") in ("SN", "Beat") and sn:
                with lock:
                    p = printers.setdefault(sn, {"ip": ip, "seen": 0, "status": {}})
                    before, silent_for = p["status"].get("printMode"), time.time() - p["seen"]
                    p["ip"], p["seen"] = ip, time.time()
                    p["status"].update({k: msg[k] for k in STATUS_FIELDS if k in msg})
                    note_status(sn, before, p["status"].get("printMode"), silent_for)
        except (OSError, ValueError, AttributeError):
            time.sleep(0.2)


def heat_once():
    """Ask again for every temperature that is switched on, as the Panda app does every 5 seconds."""
    with lock:
        wanted = [(printers[sn]["ip"], temp) for sn, temp in heating.items()
                  if sn in printers and time.time() - printers[sn]["seen"] < 10]
    for ip, temp in wanted:
        try:
            send({"sn": "ALL", "cmd": "Gcode", "gcode": gcode_for("heat", temp)}, ip)
        except OSError:
            pass


def keep_warm():
    while True:
        time.sleep(5)
        if not DRY_RUN:
            heat_once()


def gcode_for(action, value):
    """The only things a phone may ask for. Commands copied from the Panda app."""
    if action == "home":
        return ["G28 X0 Y0"]
    if action == "load":  # where the Panda app parks before the skewer goes in
        return ["G28 Y0 F2000", "G1 Y95 F2500"]
    if action == "heat":
        if type(value) is not int or not 1 <= value <= MAX_TEMP:
            raise ValueError(f"Temperature must be a whole number from 1 to {MAX_TEMP}")
        return [f"M104 T0 S{value}.0"]
    if action == "heat_off":
        return ["M104 T0 S0"]
    if action == "extrude":
        return ["G92 E0", "G1 F250 E1"]
    if action == "retract":
        return ["G92 E0", "G1 F250 E-1"]
    moves = {"left": "X-{} Y0 Z0", "right": "X{} Y0 Z0", "up": "X0 Y-{} Z0", "down": "X0 Y{} Z0"}
    if action in moves:
        step = 5 if value == 5 else 1
        return ["G91", "G0 F750 " + moves[action].format(step), "G90"]
    raise ValueError("Unknown action")


SAMPLE = os.path.join(HERE, "panda-test.stl")  # Panda's own file, kept on this Mac only, to compare with ours


def is_sample(design):
    return (design or {}).get("name") == "Panda test" and os.path.exists(SAMPLE)


def print_messages(body, status):
    if status.get("isHaveBed") != "1" and body.get("skipStickCheck") is not True:  # as the Panda app does
        raise ValueError("Put the skewer in first")
    if status.get("printMode", "0") != "0":
        raise ValueError("The printer is already printing")
    cur, target = float(status.get("curTemp", 0)), float(status.get("tarTemp", 0))
    if target < 60 or abs(cur - target) > 10:
        raise ValueError("Not warmed up yet")
    if is_sample(body.get("design")):
        with open(SAMPLE, "rb") as f:
            data = f.read()
    else:
        design = body.get("design") or {}
        if len(designs.shape(design, body.get("size"))) != 1:
            raise ValueError("Some lines don't touch: the sugar would fall apart")
        data = gcodefile.build(designs.placed(design, body.get("size")), load_event()["styles"].get(design.get("name") if design.get("kind") == "design" else design.get("kind"), "sweet"))
    name = secrets.token_hex(8) + ".gcode"  # Panda's name for it
    files[name] = data
    url = f"http://{my_address()}:{WEB_PORT}/static/{name}"
    return [{"sn": "ALL", "cmd": "CheckPrint"}, {"sn": "ALL", "cmd": "StartPrint", "url": url, "md5sum": "panda3d"}]


drawing = threading.Lock()  # held while a drawing is being sent
cancel = threading.Event()


def plan_drawing(body, status):
    sugar = body.get("sugar") is True
    if status.get("printMode", "0") != "0":
        raise ValueError("The printer is stuck in a print. Turn it off and on.")
    if sugar:
        # skipStickCheck: for when the stick is in but its sensor does not register it.
        if status.get("isHaveBed") != "1" and body.get("skipStickCheck") is not True:
            raise ValueError("Put the skewer in first")
        cur, target = float(status.get("curTemp", 0)), float(status.get("tarTemp", 0))
        if target < 60 or abs(cur - target) > 10:
            raise ValueError("Not warmed up yet")
    flow, speed = body.get("flow"), body.get("speed")
    centre_x, centre_y = body.get("x"), body.get("y")
    if flow not in (0.01, 0.02, 0.04, 0.08, 0.1, 0.15, 0.2) or speed not in (300, 600, 750, 900, 1200):
        raise ValueError("Pick the sugar amount and speed")
    if not all(type(v) in (int, float) and 0 <= v <= 170 for v in (centre_x, centre_y)):
        raise ValueError("Bad position")
    design = body.get("design") or {}
    if sugar and len(designs.shape(design, body.get("size"))) != 1:
        raise ValueError("Some lines don't touch: the sugar would fall apart")
    return draw.plan(designs.placed(design, body.get("size")), sugar, flow, speed, centre_x, centre_y,
                     2 if body.get("layers") == 2 else 1)


def gcode(lines, ip):
    message = {"sn": "ALL", "cmd": "Gcode", "gcode": lines}
    if DRY_RUN:
        print("WOULD SEND to", ip, message, flush=True)
    else:
        send(message, ip)


def start_drawing(chunks, ip):
    if not drawing.acquire(blocking=False):
        raise ValueError("Already drawing. Press Stop first.")
    cancel.clear()

    def run():
        try:
            for lines, seconds in chunks:
                if cancel.is_set():
                    break
                gcode(lines, ip)
                cancel.wait(seconds)
            print(time.strftime("%H:%M:%S"), "drawing", "stopped" if cancel.is_set() else "finished", flush=True)
        finally:
            drawing.release()

    threading.Thread(target=run, daemon=True).start()


EVENT = os.path.join(DATA, "event.json")  # which designs and what size the guest screen uses
SIZES = (60, 80, 100, 120)


MACHINES = os.path.join(DATA, "machines.json")  # so each printer keeps the same number


def machine_number(sn):
    try:
        with open(MACHINES) as f:
            known = json.load(f)
    except (OSError, ValueError):
        known = []
    if sn not in known:
        known.append(sn)
        with open(MACHINES, "w") as f:
            json.dump(known, f)
    return known.index(sn) + 1


def load_event():
    try:
        with open(EVENT) as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    styles = {k: v for k, v in saved.get("styles", {}).items() if v in gcodefile.STYLES and v != "sweet"}
    return {"designs": saved.get("designs"), "size": saved.get("size", 100),  # designs None = all of them
            "styles": styles,  # pictures not listed print as "sweet"
            "draw": saved.get("draw", [1, 2])}  # machines on which guests may draw their own


def save_event(body):
    saved = {**load_event(), **{k: body[k] for k in ("designs", "size", "draw") if k in body}}
    saved["draw"] = [n for n in (1, 2) if n in saved["draw"]]
    if "style" in body:  # one picture's style; "text" and "draw" stand for names and finger drawings
        key = body.get("style_for")
        if body["style"] not in gcodefile.STYLES or key not in (*designs.BUILT_IN, "text", "draw"):
            raise ValueError("Pick a print style")
        saved["styles"].pop(key, None)
        if body["style"] != "sweet":
            saved["styles"][key] = body["style"]
    if saved["designs"] is not None:
        saved["designs"] = [n for n in saved["designs"] if n in designs.BUILT_IN]
        if not saved["designs"]:
            raise ValueError("Tick at least one design")
    if saved["size"] not in SIZES:
        raise ValueError("Pick a size")
    with open(EVENT, "w") as f:
        json.dump(saved, f)


def guest_address():
    """The iPad's address by the computer's name, which stays the same on every Wi-Fi."""
    if wifi_address:
        return f"http://{wifi_address}:{WEB_PORT}/guest"
    try:
        name = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=5).stdout.strip()
    except OSError:
        name = ""
    return f"http://{name + '.local' if name else my_address()}:{WEB_PORT}/guest"


WIFI = os.path.join(DATA, "wifi.json")  # saved Wi-Fi names and passwords: never put in git or the app file


def load_wifi():
    try:
        with open(WIFI) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_wifi(body):
    saved = load_wifi()
    ssid, password = body.get("ssid"), body.get("passwd")
    if not isinstance(ssid, str) or not 0 < len(ssid) <= 64:
        raise ValueError("Fill in the Wi-Fi name")
    if body.get("forget"):
        saved.pop(ssid, None)
    elif isinstance(password, str) and 0 < len(password) <= 64:
        saved[ssid] = password
    else:
        raise ValueError("Fill in the password")
    with open(os.open(WIFI, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(saved, f)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        if secrets.compare_digest(self.headers.get("X-Pin", "").encode(), PIN.encode()):
            return True
        time.sleep(1)  # slows down guessing
        self.reply(403, {"error": "Wrong PIN"})
        return False

    def on_this_computer(self):  # passwords are only given to the computer (or tablet) itself
        return self.client_address[0] == "127.0.0.1"

    def do_GET(self):
        if self.path == "/wifi":
            if not self.on_this_computer():
                return self.reply(403, {"error": "Only on the computer itself"})
            return self.reply(200, load_wifi()) if self.allowed() else None
        if self.path == "/guest":  # the screen guests use: pictures only, no controls
                with open(os.path.join(HERE, "guest.html"), "rb") as f:
                    return self.reply(200, f.read(), "text/html; charset=utf-8")
        if self.path in ("/", "/admin"):
            with open(os.path.join(HERE, "page.html"), "rb") as f:
                return self.reply(200, f.read(), "text/html; charset=utf-8")
        if self.path.startswith("/static/"):  # the printer fetches its print file here, without the PIN
            data = files.get(self.path[len("/static/"):])
            print(time.strftime("%H:%M:%S"), self.client_address[0], "fetched", self.path, len(data or b""), "bytes", flush=True)
            return self.reply(200, data, "application/octet-stream") if data else self.reply(404, {"error": "Not found"})
        if self.path == "/event":
            return self.reply(200, load_event()) if self.allowed() else None
        if self.path == "/designs":
            return self.reply(200, list(designs.BUILT_IN) + (["Panda test"] if os.path.exists(SAMPLE) else []))
        if self.path == "/status":
            if not self.allowed():
                return
            with lock:
                found = [{"sn": sn, "number": machine_number(sn), "online": time.time() - p["seen"] < 10, **p["status"]}
                         for sn, p in sorted(printers.items())]
            return self.reply(200, {"printers": found, "guest": guest_address(), "number_address": f"http://{my_address()}:{WEB_PORT}", "styles": load_event()["styles"]})
        self.reply(404, {"error": "Not found"})

    def do_POST(self):
        if self.path not in ("/command", "/preview", "/print", "/draw", "/event", "/wifi") or not self.allowed():
            return
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 500_000)))
            if self.path == "/wifi":
                if not self.on_this_computer():
                    raise ValueError("Only on the computer itself")
                save_wifi(body)
                return self.reply(200, load_wifi())
            if self.path == "/event":
                save_event(body)
                return self.reply(200, load_event())
            if self.path == "/preview" and is_sample(body):
                return self.reply(200, {"rings": [], "pieces": 1})
            if self.path == "/preview":
                polygons = designs.shape(body, body.get("size"))
                return self.reply(200, {"rings": designs.outline(polygons), "pieces": len(polygons)})
            with lock:
                p = printers.get(body.get("sn"))
                ip = p["ip"] if p and time.time() - p["seen"] < 10 else None
                status = dict(p["status"]) if p else {}
            if not ip:
                return self.reply(409, {"error": "That printer isn't answering"})
            if self.path == "/draw":
                chunks = plan_drawing(body, status)
                start_drawing(chunks, ip)
                note_action(body.get("sn"), "draw")
                note_position(body.get("sn"), "draw")
                print(time.strftime("%H:%M:%S"), "first moves", chunks[1][0][:2], flush=True)
                print(time.strftime("%H:%M:%S"), "draw", "with sugar" if body.get("sugar") else "dry run", "->", ip, flush=True)
                return self.reply(200, {"ok": True, "seconds": round(sum(s for _, s in chunks))})
            if drawing.locked() and body.get("action") not in ("stop", "heat", "heat_off"):
                raise ValueError("Drawing now. Press Stop first.")
            if body.get("action") == "stop":
                cancel.set()
            if self.path == "/print":
                messages = print_messages(body, status)
            elif body.get("action") == "stop":  # the Panda app's own cancel steps
                messages = [{"sn": "ALL", "cmd": "StopPrint"}, {"sn": "ALL", "cmd": "Gcode", "gcode": [
                    "G92 E0", "G1 F250 E-4", "G92 E0", "G91", "G0 F250 Z5", "G90", "G28 X0 Y0"]}]
            elif body.get("action") in ARROWS:
                to = arrow_target(body.get("sn"), body.get("action"), body.get("value"))
                messages = [{"sn": "ALL", "cmd": "Gcode", "gcode": gcode_for(body.get("action"), body.get("value"))}]
            elif body.get("action") == "ready":  # bring the plate out, unless it already is
                messages = [] if body.get("sn") in plate_out else [{"sn": "ALL", "cmd": "Gcode", "gcode": gcode_for("load", None)}]
            else:
                messages = [{"sn": "ALL", "cmd": "Gcode", "gcode": gcode_for(body.get("action"), body.get("value"))}]
            if body.get("action") == "heat":
                with lock:
                    heating[body.get("sn")] = body.get("value")
            elif body.get("action") == "heat_off":
                with lock:
                    heating.pop(body.get("sn"), None)
            for i, message in enumerate(messages):
                if i:
                    time.sleep(0.5)
                if DRY_RUN:
                    print("WOULD SEND to", ip, message, flush=True)
                else:
                    send(message, ip)
            done = "print" if self.path == "/print" else body.get("action")
            note_action(body.get("sn"), done)
            if done == "ready":
                done = "load" if messages else None
            note_position(body.get("sn"), done, to if done in ARROWS else None)
            print(time.strftime("%H:%M:%S"), body.get("action", "print"), "->", ip, flush=True)
            self.reply(200, {"ok": True})
        except (ValueError, TypeError, AttributeError, OSError) as e:
            self.reply(400, {"error": str(e)})


def start():
    """Start looking for printers and serving the pages. Returns the web server, not yet serving."""
    global PIN
    PIN = load_pin()
    udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    udp.bind(("", LISTEN_PORT))
    web = ThreadingHTTPServer(("0.0.0.0", WEB_PORT), Handler)
    threading.Thread(target=listen, daemon=True).start()
    threading.Thread(target=search, daemon=True).start()
    threading.Thread(target=keep_warm, daemon=True).start()
    return web


if __name__ == "__main__":
    web = start()
    print(f"\n  Admin (computer):  http://{my_address()}:{WEB_PORT}/admin\n  Guests (iPad):     {guest_address()}\n  PIN: {PIN}\n\n"
          "  Keep this window open. Press Control-C to stop.\n", flush=True)
    try:
        web.serve_forever()
    except KeyboardInterrupt:
        pass
