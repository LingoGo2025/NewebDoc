import AppKit
import WebKit
import UniformTypeIdentifiers

final class DocumentWindow: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKDownloadDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply {
    let url: URL
    var window: NSWindow?
    private var titleObservation: NSKeyValueObservation?
    private var downloads: [ObjectIdentifier: WKDownload] = [:]
    private var savingAnnotation = false

    init(url: URL) { self.url = url }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let app = NSApplication.shared
        let menu = NSMenu()
        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "結束開啟設計文件", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        menu.addItem(appItem)
        let editItem = NSMenuItem()
        let edit = NSMenu(title: "編輯")
        for (title, action, key) in [
            ("剪下", "cut:", "x"), ("複製", "copy:", "c"),
            ("貼上", "paste:", "v"), ("全選", "selectAll:", "a")
        ] {
            edit.addItem(withTitle: title, action: NSSelectorFromString(action), keyEquivalent: key)
        }
        editItem.submenu = edit
        menu.addItem(editItem)
        app.mainMenu = menu

        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "saveAnnotation")
        let view = WKWebView(frame: .zero, configuration: configuration)
        view.navigationDelegate = self
        view.uiDelegate = self
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1440, height: 960),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable],
                              backing: .buffered, defer: false)
        window.title = "開啟設計文件"
        window.isReleasedWhenClosed = false
        window.contentView = view
        titleObservation = view.observe(\.title, options: [.new]) { [weak window] webView, _ in
            if let title = webView.title, !title.isEmpty {
                window?.title = title
            }
        }
        window.center()
        window.makeKeyAndOrderFront(nil)
        self.window = window
        app.activate(ignoringOtherApps: true)
        view.load(URLRequest(url: url))
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard frame.isMainFrame, let window else {
            completionHandler(nil)
            return
        }
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.svg, .png, .jpeg]
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.beginSheetModal(for: window) { result in
            completionHandler(result == .OK ? panel.urls : nil)
        }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        let source = message.frameInfo.securityOrigin
        let prefix = "data:image/png;base64,"
        guard message.name == "saveAnnotation", message.frameInfo.isMainFrame,
              source.protocol == url.scheme, source.host == url.host, source.port == url.port,
              let window, !savingAnnotation,
              let body = message.body as? [String: String], let filename = body["filename"],
              let encoded = body["data"], encoded.hasPrefix(prefix), encoded.utf8.count <= 82_000_000,
              let image = Data(base64Encoded: String(encoded.dropFirst(prefix.count))),
              image.starts(with: [137, 80, 78, 71, 13, 10, 26, 10]) else {
            replyHandler(nil, "無法讀取要另存的 PNG")
            return
        }
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.png]
        panel.nameFieldStringValue = URL(fileURLWithPath: filename).lastPathComponent
        panel.canCreateDirectories = true
        savingAnnotation = true
        panel.beginSheetModal(for: window) { result in
            self.savingAnnotation = false
            guard result == .OK, let destination = panel.url else {
                replyHandler(false, nil)
                return
            }
            do {
                try image.write(to: destination, options: .atomic)
                replyHandler(true, nil)
            } catch {
                replyHandler(nil, error.localizedDescription)
            }
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let target = action.request.url else {
            decisionHandler(.cancel)
            return
        }
        if target.scheme == url.scheme && target.host == url.host && target.port == url.port {
            decisionHandler(action.shouldPerformDownload ? .download : .allow)
        } else {
            if action.navigationType == .linkActivated && ["http", "https", "mailto"].contains(target.scheme ?? "") {
                NSWorkspace.shared.open(target)
            }
            decisionHandler(.cancel)
        }
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        downloads[ObjectIdentifier(download)] = download
        download.delegate = self
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = suggestedFilename
        panel.begin { result in
            completionHandler(result == .OK ? panel.url : nil)
            if result != .OK { self.downloads.removeValue(forKey: ObjectIdentifier(download)) }
        }
    }

    func downloadDidFinish(_ download: WKDownload) {
        downloads.removeValue(forKey: ObjectIdentifier(download))
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        downloads.removeValue(forKey: ObjectIdentifier(download))
        NSAlert(error: error).runModal()
    }
}

guard CommandLine.arguments.count == 2,
      let url = URL(string: CommandLine.arguments[1]), url.scheme == "http",
      url.host == "127.0.0.1" else { exit(1) }
let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = DocumentWindow(url: url)
app.delegate = delegate
app.run()
