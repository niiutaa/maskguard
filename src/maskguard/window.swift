// maskguard.app: a small window for masking text on its way to any AI app (Claude chat, ChatGPT, …).
//
// ⌃⌥M opens it over the app in use.  You type in it, so the AI app never holds the real text, not even as a draft.
// Enter masks the text once more, puts only the masked text on the clipboard and pastes it into that app.  If masking
// fails, nothing is copied or pasted.  A copied reply with placeholders opens with its real values.
//
// The clipboard guard (off by default) swaps copied text for its masked version while an AI app is in front.
//
// The rules and the values live in maskguard's Python program: this app runs `python -m maskguard.menu window` and
// talks to it over stdin and stdout.  It makes no network connections, writes no text to disk and logs nothing.
// Built on the user's Mac by `maskguard-helper install-menu`, with Apple's own compiler.

import AppKit
import Carbon.HIToolbox
import ServiceManagement

// MARK: - the Python side

struct Answer: Decodable {
    var ok: Bool
    var text: String?
    var count: Int?
    var parts: [Part]?
    var unknown: Int?
    var error: String?
}

struct Part: Decodable {
    var text: String
    var hidden: Bool
}

struct Setup: Decodable {
    var python: String
    var src: String
    var home: String
}

enum Engine {
    static let home = ProcessInfo.processInfo.environment["MASKGUARD_HOME"].map { URL(fileURLWithPath: $0) }
        ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".maskguard")

    static func ask(_ op: String, _ text: String) -> Answer {
        let failed = Answer(ok: false, error: "the local maskguard process didn't answer")
        guard let data = try? Data(contentsOf: home.appendingPathComponent("window.json")),
              let setup = try? JSONDecoder().decode(Setup.self, from: data),
              let question = try? JSONEncoder().encode(["op": op, "text": text]) else {
            return Answer(ok: false, error: "maskguard isn't set up on this Mac any more. Run its install command again")
        }
        let p = Process(), input = Pipe(), output = Pipe()
        p.executableURL = URL(fileURLWithPath: setup.python)
        p.arguments = ["-m", "maskguard.menu", "window"]
        var env = ProcessInfo.processInfo.environment
        env["PYTHONPATH"] = setup.src
        env["MASKGUARD_HOME"] = setup.home
        env["LC_ALL"] = "en_US.UTF-8"
        p.environment = env
        p.standardInput = input
        p.standardOutput = output
        p.standardError = FileHandle.nullDevice
        do { try p.run() } catch { return failed }
        let stop = DispatchWorkItem { if p.isRunning { p.terminate() } }
        DispatchQueue.global().asyncAfter(deadline: .now() + 25, execute: stop)
        DispatchQueue.global().async {
            try? input.fileHandleForWriting.write(contentsOf: question)
            try? input.fileHandleForWriting.close()
        }
        let out = output.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        stop.cancel()
        return (try? JSONDecoder().decode(Answer.self, from: out)) ?? failed
    }
}

let placeholder = try! NSRegularExpression(pattern: "<<[A-Z]+(?:_[A-Z]+)*_[0-9]{1,9}>>")

func hasPlaceholder(_ s: String) -> Bool {
    placeholder.firstMatch(in: s, range: NSRange(s.startIndex..., in: s)) != nil
}

func privateValues(_ n: Int) -> String { "\(n) private value\(n == 1 ? "" : "s")" }

// MARK: - the window

final class Panel: NSPanel {
    override var canBecomeKey: Bool { true }
    override func cancelOperation(_ sender: Any?) { orderOut(nil) }
    // a menu bar app has no Edit menu, so the usual shortcuts are passed on here, by key position (any keyboard layout)
    override func performKeyEquivalent(with e: NSEvent) -> Bool {
        let flags = e.modifierFlags.intersection([.command, .shift, .option, .control])
        let actions: [UInt16: Selector] = [0: #selector(NSText.selectAll(_:)), 7: #selector(NSText.cut(_:)),
                                           8: #selector(NSText.copy(_:)), 9: #selector(NSTextView.pasteAsPlainText(_:))]
        if flags == .command, let a = actions[e.keyCode] { return NSApp.sendAction(a, to: nil, from: self) }
        if e.keyCode == 6, flags == .command { firstResponder?.undoManager?.undo(); return true }
        if e.keyCode == 6, flags == [.command, .shift] { firstResponder?.undoManager?.redo(); return true }
        if e.keyCode == 13, flags == .command { orderOut(nil); return true }
        return super.performKeyEquivalent(with: e)
    }
}

final class Controller: NSObject, NSTextViewDelegate {
    let panel = Panel(contentRect: NSRect(x: 0, y: 0, width: 620, height: 400),
                      styleMask: [.titled, .closable, .resizable, .nonactivatingPanel, .utilityWindow], backing: .buffered, defer: false)
    let mode = NSSegmentedControl(labels: ["Write a message", "Read a reply"], trackingMode: .selectOne, target: nil, action: nil)
    let top = NSTextView(), bottom = NSTextView()
    let lower = NSTextField(labelWithString: ""), status = NSTextField(wrappingLabelWithString: "")
    let always = NSButton(title: "Always hide selected", target: nil, action: nil)
    let never = NSButton(title: "Never hide selected", target: nil, action: nil)
    let go = NSButton(title: "Put into app  ⏎", target: nil, action: nil)
    let work = DispatchQueue(label: "maskguard")
    var draft = "", reply = "", asked = 0, busy = false
    var copied = false  // the text was handed over by ⌘V: the next message replaces it
    var target: NSRunningApplication?
    var ownChange = -1  // the clipboard as this app last left it

    var reading: Bool { mode.selectedSegment == 1 }

    override init() {
        super.init()
        panel.title = "maskguard"
        panel.level = .floating
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false
        panel.collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary]
        panel.minSize = NSSize(width: 460, height: 300)
        mode.selectedSegment = 0
        mode.target = self
        mode.action = #selector(modeChanged)
        for (b, a) in [(always, #selector(alwaysHide)), (never, #selector(neverHide)), (go, #selector(send))] {
            b.target = self
            b.action = a
            b.bezelStyle = .rounded
        }
        go.keyEquivalent = ""
        lower.font = .systemFont(ofSize: 11, weight: .medium)
        lower.textColor = .secondaryLabelColor
        status.font = .systemFont(ofSize: 12)
        status.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        top.setAccessibilityLabel("Your text")
        bottom.setAccessibilityLabel("Result")
        for t in [top, bottom] {
            t.isRichText = false
            t.font = .systemFont(ofSize: 14)
            t.textContainerInset = NSSize(width: 6, height: 8)
            t.autoresizingMask = [.width]
            t.isVerticallyResizable = true
            t.textContainer?.widthTracksTextView = true
            t.isAutomaticQuoteSubstitutionEnabled = false
            t.isAutomaticDashSubstitutionEnabled = false
            t.isAutomaticTextReplacementEnabled = false
            t.isAutomaticSpellingCorrectionEnabled = false
            t.isContinuousSpellCheckingEnabled = false
            t.allowsUndo = true
        }
        top.delegate = self
        bottom.isEditable = false
        func scroll(_ t: NSTextView) -> NSScrollView {
            let s = NSScrollView()
            s.documentView = t
            s.hasVerticalScroller = true
            s.borderType = .bezelBorder
            return s
        }
        let a = scroll(top), b = scroll(bottom)
        let buttons = NSStackView(views: [always, never, NSView(), go])
        let all = NSStackView(views: [mode, a, lower, b, status, buttons])
        all.orientation = .vertical
        all.alignment = .leading
        all.spacing = 8
        all.edgeInsets = NSEdgeInsets(top: 12, left: 14, bottom: 12, right: 14)
        all.translatesAutoresizingMaskIntoConstraints = false
        let view = panel.contentView!
        view.addSubview(all)
        NSLayoutConstraint.activate([
            all.leadingAnchor.constraint(equalTo: view.leadingAnchor), all.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            all.topAnchor.constraint(equalTo: view.topAnchor), all.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            a.widthAnchor.constraint(equalTo: all.widthAnchor, constant: -28), b.widthAnchor.constraint(equalTo: a.widthAnchor),
            buttons.widthAnchor.constraint(equalTo: a.widthAnchor), status.widthAnchor.constraint(lessThanOrEqualTo: a.widthAnchor),
            b.heightAnchor.constraint(equalTo: a.heightAnchor), a.heightAnchor.constraint(greaterThanOrEqualToConstant: 60),
        ])
        panel.center()
        show(status: "")
        layoutMode()
    }

    // MARK: opening

    func open() {
        if panel.isVisible && panel.isKeyWindow { panel.orderOut(nil); return }
        let pb = NSPasteboard.general
        if pb.changeCount != ownChange, let s = pb.string(forType: .string), hasPlaceholder(s) {
            remember()
            reply = s
            ownChange = pb.changeCount  // shown once; the next time the window opens for writing
            mode.selectedSegment = 1  // a copied reply
        } else if reading {
            remember()
            mode.selectedSegment = 0
        }
        layoutMode()
        if let screen = NSScreen.screens.first(where: { NSMouseInRect(NSEvent.mouseLocation, $0.frame, false) }),
           !screen.visibleFrame.intersects(panel.frame) {
            panel.setFrameOrigin(NSPoint(x: screen.visibleFrame.midX - panel.frame.width / 2,
                                         y: screen.visibleFrame.midY - panel.frame.height / 2))
        }
        panel.makeKeyAndOrderFront(nil)
        panel.makeFirstResponder(top)
        if copied && !reading { top.selectAll(nil) } else {
            top.setSelectedRange(NSRange(location: (top.string as NSString).length, length: 0))
        }
        copied = false
    }

    func remember() { if reading { reply = top.string } else { draft = top.string } }

    @objc func modeChanged() {
        if reading { draft = top.string } else { reply = top.string }
        layoutMode()
        panel.makeFirstResponder(top)
    }

    func layoutMode() {
        top.string = reading ? reply : draft
        lower.stringValue = reading ? "The same reply with the real values (only you see this):" : "What the AI will get:"
        always.isHidden = reading
        never.isHidden = reading
        go.title = reading ? "Copy with real values" : "Put into \(target?.localizedName ?? "app")  ⏎"
        refresh()
    }

    // MARK: the preview

    func textDidChange(_ n: Notification) {
        asked += 1
        let mine = asked
        go.isEnabled = !top.string.isEmpty
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { if mine == self.asked { self.refresh() } }
    }

    func show(status s: String, warning: Bool = false) {
        status.stringValue = s.isEmpty ? " " : s
        status.textColor = warning ? .systemRed : .secondaryLabelColor
    }

    func refresh() {
        asked += 1
        let mine = asked, text = top.string, reads = reading
        go.isEnabled = !text.isEmpty
        if text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            bottom.string = ""
            show(status: reads ? "Copy the AI's reply and paste it above." : "Type here, not in the AI app. Enter puts the masked text there; Shift+Enter starts a new line.")
            return
        }
        work.async {
            if mine != self.asked { return }
            let r = Engine.ask(reads ? "reveal" : "preview", text)
            DispatchQueue.main.async { if mine == self.asked { self.display(r) } }
        }
    }

    func display(_ r: Answer) {
        guard r.ok else {
            bottom.string = ""
            show(status: "Not masked: \(r.error ?? "something went wrong"). Nothing was copied.", warning: true)
            return
        }
        let plain: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: 14), .foregroundColor: NSColor.labelColor]
        let out = NSMutableAttributedString()
        if reading {
            for p in r.parts ?? [] {
                var look = plain
                if p.hidden { look[.underlineStyle] = NSUnderlineStyle.single.rawValue }
                out.append(NSAttributedString(string: p.text, attributes: look))
            }
            let n = (r.parts ?? []).filter { $0.hidden }.count, u = r.unknown ?? 0
            show(status: (n == 0 ? "No hidden values of this Mac in this text." : "Underlined: what the AI didn't see.")
                 + (u > 0 ? " \(u) placeholder\(u == 1 ? " is" : "s are") unknown here." : ""), warning: u > 0)
        } else {
            let s = r.text ?? ""
            out.append(NSAttributedString(string: s, attributes: plain))
            for m in placeholder.matches(in: s, range: NSRange(s.startIndex..., in: s)) {
                out.addAttributes([.backgroundColor: NSColor.systemGreen.withAlphaComponent(0.25),
                                   .font: NSFont.systemFont(ofSize: 14, weight: .semibold)], range: m.range)
            }
            let n = r.count ?? 0
            show(status: n == 0 ? "Nothing private found. Check it yourself: select a name above and press “Always hide selected”."
                 : "🔒 \(privateValues(n)) hidden. Missed something? Select it above and press “Always hide selected”.")
        }
        bottom.textStorage?.setAttributedString(out)
    }

    // MARK: sending

    func textView(_ v: NSTextView, doCommandBy sel: Selector) -> Bool {
        guard v === top, sel == #selector(NSResponder.insertNewline(_:)), !reading else { return false }
        if NSApp.currentEvent?.modifierFlags.contains(.shift) == true {
            v.insertNewlineIgnoringFieldEditor(nil)
        } else {
            send()
        }
        return true
    }

    @objc func send() {
        let text = top.string
        if busy || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return }
        if reading {
            put(bottom.string)
            show(status: "Copied with the real values. Don't paste this into an AI app.")
            return
        }
        busy = true
        go.isEnabled = false
        top.isEditable = false
        show(status: "Masking…")
        asked += 1
        work.async {
            let r = Engine.ask("mask", text)  // again, whatever the preview says
            DispatchQueue.main.async {
                self.busy = false
                self.go.isEnabled = true
                self.top.isEditable = true
                guard r.ok, let masked = r.text else { self.display(r); return }
                if self.top.string != text { self.refresh(); return }
                self.put(masked)
                self.display(r)
                self.finish()
            }
        }
    }

    func put(_ s: String) {
        let pb = NSPasteboard.general
        pb.clearContents()
        pb.setString(s, forType: .string)
        ownChange = pb.changeCount
    }

    func finish() {
        guard AXIsProcessTrusted(), let app = target, !app.isTerminated else {
            show(status: "🔒 Masked text copied. Press ⌘V in \(target?.localizedName ?? "the AI app")."
                 + (AXIsProcessTrusted() ? "" : " To let maskguard paste it for you: shield in the menu bar → Let maskguard paste."))
            copied = true
            panel.orderOut(nil)  // the keyboard goes back to the AI app; the window stays in sight for a moment
            target?.activate()
            panel.orderFrontRegardless()
            DispatchQueue.main.asyncAfter(deadline: .now() + 5) { if !self.panel.isKeyWindow { self.panel.orderOut(nil) } }
            return
        }
        draft = ""
        top.string = ""
        bottom.string = ""
        panel.orderOut(nil)
        app.activate()
        paste(into: app, tries: 20)
    }

    func paste(into app: NSRunningApplication, tries: Int) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) {
            let held = NSEvent.modifierFlags.intersection([.command, .shift, .option, .control])
            if NSWorkspace.shared.frontmostApplication?.processIdentifier != app.processIdentifier || !held.isEmpty {
                if tries > 0 { self.paste(into: app, tries: tries - 1) } else { NSSound.beep() }  // it is still on the clipboard
                return
            }
            let source = CGEventSource(stateID: .privateState)
            for down in [true, false] {
                let e = CGEvent(keyboardEventSource: source, virtualKey: 9, keyDown: down)
                e?.flags = .maskCommand
                e?.post(tap: .cghidEventTap)
            }
        }
    }

    // MARK: the user's own words

    @objc func alwaysHide() { teach("always") }
    @objc func neverHide() { teach("never") }

    func teach(_ op: String) {
        let word = (top.string as NSString).substring(with: top.selectedRange()).trimmingCharacters(in: .whitespacesAndNewlines)
        if word.isEmpty { show(status: "First select the word in the upper box.", warning: true); return }
        work.async {
            let r = Engine.ask(op, word)
            DispatchQueue.main.async { if r.ok { self.refresh() } else { self.display(r) } }
        }
    }
}

// MARK: - the clipboard guard

/// While an AI app is in front, copied text is swapped for its masked version; leaving the app puts the original back.
final class ClipboardGuard {
    static let usual = ["com.anthropic.claudefordesktop", "com.openai.chat", "com.openai.codex"]
    static var apps: [String] {
        get { UserDefaults.standard.stringArray(forKey: "guardedApps") ?? usual }
        set { UserDefaults.standard.set(newValue, forKey: "guardedApps") }
    }
    let controller: Controller
    let work = DispatchQueue(label: "maskguard.clipboard")
    var timer: Timer?, checked = -1, ours = -1, original: [NSPasteboardItem]?
    var told: (String) -> Void = { _ in }

    init(_ c: Controller) { controller = c }

    var on: Bool {
        get { UserDefaults.standard.bool(forKey: "clipboardGuard") }
        set { UserDefaults.standard.set(newValue, forKey: "clipboardGuard"); restart() }
    }

    func restart() {
        timer?.invalidate()
        timer = nil
        if on {
            checked = -1
            timer = Timer.scheduledTimer(withTimeInterval: 0.25, repeats: true) { [weak self] _ in self?.look() }
        } else { giveBack() }
    }

    static func isAI(_ app: NSRunningApplication?) -> Bool { apps.contains(app?.bundleIdentifier ?? "") }

    func giveBack() {
        let pb = NSPasteboard.general
        if let o = original, pb.changeCount == ours {
            pb.clearContents()
            pb.writeObjects(o)
            checked = pb.changeCount
        }
        original = nil
        ours = -1
    }

    /// Everything that was copied, formatting included, so that it can be put back.
    func snapshot(_ pb: NSPasteboard) -> [NSPasteboardItem] {
        (pb.pasteboardItems ?? []).map { old in
            let new = NSPasteboardItem()
            for t in old.types { if let d = old.data(forType: t) { new.setData(d, forType: t) } }
            return new
        }
    }

    func look() {
        guard on else { return }
        let pb = NSPasteboard.general
        guard ClipboardGuard.isAI(NSWorkspace.shared.frontmostApplication) else {
            if original != nil { giveBack() }
            checked = -1
            return
        }
        let now = pb.changeCount
        if now == checked || now == ours || now == controller.ownChange { return }
        checked = now
        let types = pb.types ?? []
        guard !types.contains(.fileURL), let text = pb.string(forType: .string), !text.isEmpty else { return }
        // empty until the masked text is ready, so that a quick ⌘V can't paste the real one
        original = snapshot(pb)
        pb.clearContents()
        ours = pb.changeCount
        let waiting = ours
        work.async {
            let r = Engine.ask("mask", text)
            DispatchQueue.main.async {
                guard pb.changeCount == waiting, self.original != nil else { return }
                guard r.ok, let masked = r.text else {
                    self.told("The copied text couldn't be checked, so it can't be pasted here. It comes back when you leave this app.")
                    return
                }
                if masked == text { self.giveBack(); return }  // nothing private: keep the formatting
                pb.clearContents()
                pb.setString(masked, forType: .string)
                self.ours = pb.changeCount
                self.controller.ownChange = self.ours  // not a reply to read
                self.told("\(privateValues(r.count ?? 0)) hidden in the copied text.")
            }
        }
    }
}

// MARK: - the app

final class App: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let controller = Controller()
    lazy var clipboard = ClipboardGuard(controller)
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let guardItem = NSMenuItem(title: "Mask copied text in AI apps", action: #selector(toggleGuard), keyEquivalent: "")
    let appItem = NSMenuItem(title: "", action: #selector(toggleApp), keyEquivalent: "")
    let pasteItem = NSMenuItem(title: "Let maskguard paste for me…", action: #selector(allowPaste), keyEquivalent: "")
    let loginItem = NSMenuItem(title: "Open at login", action: #selector(toggleLogin), keyEquivalent: "")
    var hotKey: EventHotKeyRef?
    var message: DispatchWorkItem?

    func applicationDidFinishLaunching(_ n: Notification) {
        item.button?.image = NSImage(systemSymbolName: "lock.shield", accessibilityDescription: "maskguard")
        item.button?.imagePosition = .imageLeading
        let menu = NSMenu()
        menu.delegate = self
        menu.addItem(withTitle: "Open maskguard   ⌃⌥M", action: #selector(openWindow), keyEquivalent: "")
        menu.addItem(.separator())
        for i in [guardItem, appItem, pasteItem, loginItem] { menu.addItem(i) }
        menu.addItem(.separator())
        menu.addItem(withTitle: "Quit maskguard", action: #selector(quit), keyEquivalent: "")
        for i in menu.items { i.target = self }
        item.menu = menu

        controller.target = other(NSWorkspace.shared.frontmostApplication)
            ?? NSWorkspace.shared.menuBarOwningApplication.flatMap(other)
        NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: .main) { [weak self] n in
            guard let self, let a = self.other(n.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication) else { return }
            self.controller.target = a
            self.clipboard.look()
            if !self.controller.reading { self.controller.go.title = "Put into \(a.localizedName ?? "app")  ⏎" }
        }
        clipboard.told = { [weak self] in self?.tell($0) }
        clipboard.restart()
        registerHotKey()
        controller.open()
    }

    func other(_ a: NSRunningApplication?) -> NSRunningApplication? {
        a?.processIdentifier == ProcessInfo.processInfo.processIdentifier ? nil : a
    }

    func registerHotKey() {
        var type = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, _, me in
            let app = Unmanaged<App>.fromOpaque(me!).takeUnretainedValue()
            DispatchQueue.main.async { app.openWindow() }
            return noErr
        }, 1, &type, Unmanaged.passUnretained(self).toOpaque(), nil)
        let status = RegisterEventHotKey(UInt32(kVK_ANSI_M), UInt32(controlKey | optionKey),
                                         EventHotKeyID(signature: 0x4D_47_52_44, id: 1), GetApplicationEventTarget(), 0, &hotKey)
        if status != noErr { tell("⌃⌥M is used by another app. Open maskguard from this menu.") }
    }

    /// Next to the shield for a few seconds; counts only, never values.
    func tell(_ s: String) {
        message?.cancel()
        item.button?.title = " " + s
        let w = DispatchWorkItem { [weak self] in self?.item.button?.title = "" }
        message = w
        DispatchQueue.main.asyncAfter(deadline: .now() + 5, execute: w)
    }

    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if !controller.panel.isVisible { controller.open() }
        return false
    }

    func applicationWillTerminate(_ n: Notification) { clipboard.giveBack() }

    func menuNeedsUpdate(_ m: NSMenu) {
        guardItem.state = clipboard.on ? .on : .off
        let t = controller.target
        appItem.isHidden = !clipboard.on || t?.bundleIdentifier == nil
        appItem.title = "    … in \(t?.localizedName ?? "this app")"
        appItem.state = ClipboardGuard.isAI(t) ? .on : .off
        pasteItem.state = AXIsProcessTrusted() ? .on : .off
        loginItem.state = SMAppService.mainApp.status == .enabled ? .on : .off
    }

    @objc func openWindow() { controller.open() }
    @objc func toggleGuard() { clipboard.on.toggle() }
    @objc func toggleApp() {
        guard let id = controller.target?.bundleIdentifier else { return }
        if ClipboardGuard.apps.contains(id) { ClipboardGuard.apps.removeAll { $0 == id } } else { ClipboardGuard.apps.append(id) }
        clipboard.look()
    }
    @objc func quit() { NSApp.terminate(nil) }
    @objc func allowPaste() {
        if !AXIsProcessTrusted() {  // shows the system's own question
            _ = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
        }
    }
    @objc func toggleLogin() {
        do {
            if SMAppService.mainApp.status == .enabled { try SMAppService.mainApp.unregister() } else { try SMAppService.mainApp.register() }
        } catch { tell("That didn't work. You can add maskguard in System Settings → General → Login Items.") }
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
