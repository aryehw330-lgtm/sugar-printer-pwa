"""Starts the same program the computer runs, inside the Android app."""
import os
import threading

server = None


def start(data_dir):
    """Returns the PIN. Safe to call again."""
    global server
    if server is None:
        os.environ["SUGAR_DATA"] = data_dir
        import server as program
        web = program.start()
        threading.Thread(target=web.serve_forever, daemon=True).start()
        server = program
    return server.PIN


def set_address(address):
    if server:
        server.wifi_address = address or None
