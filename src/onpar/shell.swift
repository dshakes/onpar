// onpar's macOS window. Generated into the .app by `onpar desktop`; compiled
// with the swiftc already on the machine. It holds no logic: it starts
// `onpar ui --app`, reads the one line that names the address, and shows it.
// Closing the window closes the server's stdin, which stops the server and
// every engine it started (ADR-0032).
import Cocoa
import WebKit

final class Shell: NSObject, NSApplicationDelegate, WKNavigationDelegate {
    var window: NSWindow?
    let server = Process()
    let toServer = Pipe()
    var origin = ""

    func applicationDidFinishLaunching(_ note: Notification) {
        let res = Bundle.main.resourcePath ?? ""
        let py = ((try? String(contentsOfFile: res + "/python", encoding: .utf8)) ?? "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let fromServer = Pipe()
        server.executableURL = URL(fileURLWithPath: py)
        server.arguments = ["-m", "onpar.cli", "ui", "--app"]
        server.standardInput = toServer
        server.standardOutput = fromServer
        do { try server.run() } catch {
            fail("onpar could not start \(py): \(error.localizedDescription)")
            return
        }
        DispatchQueue.global().async {
            var line = Data()
            while let b = try? fromServer.fileHandleForReading.read(upToCount: 1), !b.isEmpty {
                if b[0] == 10 { break }
                line.append(b)
            }
            let obj = (try? JSONSerialization.jsonObject(with: line)) as? [String: Any]
            DispatchQueue.main.async {
                // Only ever a loopback address: the window must not become a
                // browser for whatever a broken or replaced server prints.
                guard let s = obj?["url"] as? String, let url = URL(string: s),
                      url.scheme == "http", url.host == "127.0.0.1", let port = url.port
                else { self.fail("onpar did not report an address. Run `onpar ui` in a terminal to see why."); return }
                self.origin = "http://127.0.0.1:\(port)/"
                self.show(url)
            }
        }
    }

    func show(_ url: URL) {
        let web = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        web.navigationDelegate = self
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1240, height: 800),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable],
                         backing: .buffered, defer: false)
        w.title = "onpar"
        w.minSize = NSSize(width: 1100, height: 700)
        w.contentView = web
        w.center()
        w.makeKeyAndOrderFront(nil)
        window = w
        NSApp.activate(ignoringOtherApps: true)
        web.load(URLRequest(url: url))
    }

    // The window shows onpar and nothing else. A link elsewhere opens in the
    // user's browser, and only when they clicked it.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if url.absoluteString.hasPrefix(origin) { decisionHandler(.allow); return }
        if action.navigationType == .linkActivated, url.scheme == "https" {
            NSWorkspace.shared.open(url)
        }
        decisionHandler(.cancel)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ note: Notification) {
        try? toServer.fileHandleForWriting.close()
        if server.isRunning {
            server.terminate()
            server.waitUntilExit()
        }
    }

    func fail(_ why: String) {
        let a = NSAlert()
        a.messageText = "onpar could not open"
        a.informativeText = why
        a.runModal()
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let shell = Shell()
app.delegate = shell
app.setActivationPolicy(.regular)
let menu = NSMenu()
let appItem = NSMenuItem(); menu.addItem(appItem)
let appMenu = NSMenu()
appMenu.addItem(withTitle: "Quit onpar", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
appItem.submenu = appMenu
let editItem = NSMenuItem(); menu.addItem(editItem)
let edit = NSMenu(title: "Edit")
edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
editItem.submenu = edit
app.mainMenu = menu
app.run()
