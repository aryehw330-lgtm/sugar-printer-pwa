// One window for the whole thing: starts the printer program, shows its admin page, stops it on quit.
import Cocoa
import WebKit

let helper = NSHomeDirectory() + "/Desktop/Claude Projects/Sugar Printer PWA/helper"
let base = "http://127.0.0.1:8765"

class App: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var program: Process?  // stays nil if the program was already running
    var tries = 0

    func applicationDidFinishLaunching(_ note: Notification) {
        web = WKWebView(frame: .zero)
        web.uiDelegate = self
        web.navigationDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 620, height: 860),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "Sugar Printer"
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("main")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        web.loadHTMLString("<h2 style='font-family:system-ui;text-align:center;margin-top:40%'>Starting…</h2>", baseURL: nil)
        answering { up in
            if !up { self.startProgram() }
            self.waitForIt()
        }
    }

    func answering(_ done: @escaping (Bool) -> Void) {
        var request = URLRequest(url: URL(string: base + "/admin")!)
        request.timeoutInterval = 2
        URLSession.shared.dataTask(with: request) { _, reply, _ in
            DispatchQueue.main.async { done((reply as? HTTPURLResponse)?.statusCode == 200) }
        }.resume()
    }

    func startProgram() {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: helper + "/venv/bin/python")
        p.arguments = ["server.py"]
        p.currentDirectoryURL = URL(fileURLWithPath: helper)
        var settings = ProcessInfo.processInfo.environment
        settings["PYTHONUNBUFFERED"] = "1"
        p.environment = settings
        let log = NSHomeDirectory() + "/Library/Logs/SugarPrinter.log"
        FileManager.default.createFile(atPath: log, contents: nil)
        if let file = FileHandle(forWritingAtPath: log) {
            p.standardOutput = file
            p.standardError = file
        }
        do { try p.run(); program = p } catch { show("Could not start: \(error.localizedDescription)") }
    }

    func waitForIt() {
        answering { up in
            if up { self.admin() }
            else if self.tries < 30 {
                self.tries += 1
                DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.waitForIt() }
            } else { self.show("The printer program did not start. See Library/Logs/SugarPrinter.log") }
        }
    }

    func show(_ text: String) {
        web.loadHTMLString("<p style='font:17px system-ui;margin:30px'>\(text)</p>", baseURL: nil)
    }

    @objc func admin() { web.load(URLRequest(url: URL(string: base + "/admin")!)) }
    @objc func guest() { web.load(URLRequest(url: URL(string: base + "/guest")!)) }
    @objc func reload() { web.reload() }

    // this computer already knows its own PIN
    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        guard view.url?.path == "/admin",
              let pin = try? String(contentsOfFile: helper + "/pin.txt", encoding: .utf8).trimmingCharacters(in: .whitespacesAndNewlines),
              pin.allSatisfy({ $0.isNumber }) else { return }
        view.evaluateJavaScript("if (localStorage.getItem('pin') !== '\(pin)') { localStorage.setItem('pin', '\(pin)'); location.reload() }")
    }

    // the "open in Chrome" link (printer Wi-Fi setup needs Chrome's Bluetooth)
    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if action.navigationType == .linkActivated, let url = action.request.url, url.path == "/admin" {
            let open = Process()
            open.executableURL = URL(fileURLWithPath: "/usr/bin/open")
            open.arguments = ["-a", "Google Chrome", url.absoluteString]
            try? open.run()
            decisionHandler(.cancel)
        } else { decisionHandler(.allow) }
    }

    func webView(_ view: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping () -> Void) {
        let box = NSAlert()
        box.messageText = message
        box.runModal()
        completionHandler()
    }

    func webView(_ view: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (Bool) -> Void) {
        let box = NSAlert()
        box.messageText = message
        box.addButton(withTitle: "OK")
        box.addButton(withTitle: "Cancel")
        completionHandler(box.runModal() == .alertFirstButtonReturn)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ app: NSApplication) -> NSApplication.TerminateReply {
        guard program?.isRunning == true else { return .terminateNow }
        let box = NSAlert()
        box.messageText = "Quit Sugar Printer?"
        box.informativeText = "The printer stops being kept warm, and the guest tablet stops working."
        box.addButton(withTitle: "Quit")
        box.addButton(withTitle: "Keep running")
        if box.runModal() == .alertFirstButtonReturn { return .terminateNow }
        window.makeKeyAndOrderFront(nil)
        return .terminateCancel
    }

    func applicationWillTerminate(_ note: Notification) { program?.terminate() }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)

let bar = NSMenu()
func menu(_ title: String, _ items: [(String, Selector, String)]) {
    let top = NSMenuItem()
    let list = NSMenu(title: title)
    for (name, action, key) in items { list.addItem(withTitle: name, action: action, keyEquivalent: key) }
    top.submenu = list
    bar.addItem(top)
}
menu("Sugar Printer", [("Quit Sugar Printer", #selector(NSApplication.terminate(_:)), "q")])
menu("Edit", [("Cut", #selector(NSText.cut(_:)), "x"), ("Copy", #selector(NSText.copy(_:)), "c"),
              ("Paste", #selector(NSText.paste(_:)), "v"), ("Select All", #selector(NSText.selectAll(_:)), "a")])
menu("Screens", [("Admin", #selector(App.admin), "1"), ("Guest", #selector(App.guest), "2"), ("Reload", #selector(App.reload), "r")])
app.mainMenu = bar
app.run()
