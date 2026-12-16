// Checks messages and files on their way into Claude chat, ChatGPT and other AI apps the user chose.
//
// With the user's permission (Accessibility) this sees four things, and only while one of those apps is in front:
//   Enter or a click on Send     the press is held, the message box is read and checked.  Nothing private: the press goes
//                                through.  Otherwise the maskguard window opens with the masked text; after the user's OK it
//                                replaces the text in the box, the box is read once more, and only then the press goes through.
//   ⌘V                           copied text is masked first; copied files are swapped for masked copies
//   dropping files on the app    the drop is cancelled; masked copies are offered instead
//   Attach / Upload, ⌘U          maskguard asks for the files itself, and attaches masked copies
//
// In every doubt the press is held back and the user is told.  Keys are never stored, and no text is logged.
// Claude's Code tab is left alone: the maskguard plugin checks messages there.

import AppKit
import Carbon.HIToolbox

// MARK: - reading the app in front

enum Focus {
    case box(AXUIElement, String)  // a place to write in, and its text
    case elsewhere                 // a button, a list, a password field: nothing to check
    case unknown                   // the app doesn't say
}

enum Screen {
    /// The plugin's own pages in the Claude app.
    static let codeTab = try! NSRegularExpression(pattern: "^/(epitaxy|code|claude-code-desktop|local_sessions)(/|$)")
    static let account = try! NSRegularExpression(pattern: "^/(login|logout|magic-link|oauth|auth|signup|verify|sso|settings|billing)(/|$)")
    static let send = try! NSRegularExpression(
        pattern: "\\b(send|submit|senden|absenden|envoyer|enviar|invia|verzenden|wyślij|gönder|skicka)\\b|send-button|composer-submit|отправ|надіслати|送信|发送|傳送|보내기",
        options: .caseInsensitive)
    static let attach = try! NSRegularExpression(
        pattern: "\\b(attach|upload)\\b|\\badd\\b.*\\b(files?|photos?|images?|documents?)\\b|прикреп|загрузить|добавить.*(файл|фото|изображ)|datei|télécharger|adjuntar|subir|allega|anexar|添付|アップロード|上传|上傳|첨부",
        options: .caseInsensitive)

    static func matches(_ r: NSRegularExpression, _ s: String) -> Bool {
        r.firstMatch(in: s, range: NSRange(s.startIndex..., in: s)) != nil
    }

    static func get(_ e: AXUIElement, _ name: String) -> AnyObject? {
        var v: CFTypeRef?
        return AXUIElementCopyAttributeValue(e, name as CFString, &v) == .success ? v : nil
    }

    static func element(_ e: AXUIElement, _ name: String) -> AXUIElement? {
        guard let v = get(e, name), CFGetTypeID(v) == AXUIElementGetTypeID() else { return nil }
        return (v as! AXUIElement)
    }

    static func string(_ e: AXUIElement, _ name: String) -> String { get(e, name) as? String ?? "" }

    static func app(_ pid: pid_t, wait: Float = 1) -> AXUIElement {
        let a = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(a, wait)
        return a
    }

    /// Apps made with web technology describe their page only when asked to.
    static func wake(_ pid: pid_t) {
        AXUIElementSetAttributeValue(app(pid), "AXManualAccessibility" as CFString, kCFBooleanTrue)
    }

    static func focus(_ pid: pid_t) -> Focus {
        guard let e = element(app(pid), kAXFocusedUIElementAttribute) else { return .unknown }
        switch string(e, kAXRoleAttribute) {
        case kAXTextAreaRole, kAXTextFieldRole, kAXComboBoxRole:
            if string(e, kAXSubroleAttribute) == kAXSecureTextFieldSubrole { return .elsewhere }
            guard let text = get(e, kAXValueAttribute) as? String else { return .unknown }
            return .box(e, text)
        case "", "AXWebArea", kAXWindowRole, kAXApplicationRole: return .unknown
        default: return .elsewhere
        }
    }

    static func value(_ box: AXUIElement) -> String? { get(box, kAXValueAttribute) as? String }

    static func search(_ pid: pid_t, _ wanted: (AXUIElement, String) -> Bool) -> [AXUIElement] {
        let a = app(pid)
        guard let w = element(a, kAXFocusedWindowAttribute) ?? element(a, kAXMainWindowAttribute) else { return [] }
        var queue = [w], found: [AXUIElement] = [], i = 0
        let until = Date().addingTimeInterval(2)
        while i < queue.count, i < 4000, Date() < until {
            let e = queue[i]
            i += 1
            if wanted(e, string(e, kAXRoleAttribute)) { found.append(e) }
            queue += get(e, kAXChildrenAttribute) as? [AXUIElement] ?? []
        }
        return found
    }

    /// The message box when something else has the focus: the lowest place to write in.
    static func composer(_ pid: pid_t) -> Focus {
        if case .box(let e, let s) = focus(pid) { return .box(e, s) }
        func bottom(_ e: AXUIElement) -> CGFloat {
            var p = CGPoint.zero
            if let v = get(e, kAXPositionAttribute) { AXValueGetValue(v as! AXValue, .cgPoint, &p) }
            return p.y
        }
        guard let e = search(pid, { $1 == kAXTextAreaRole }).max(by: { bottom($0) < bottom($1) }), let s = value(e) else { return .unknown }
        return .box(e, s)
    }

    static func path(of area: AXUIElement) -> String? {
        guard let u = get(area, kAXURLAttribute) as? URL, u.scheme == "https" else { return nil }
        return u.path.isEmpty ? "/" : u.path
    }

    /// The address of the web page around an element, or of the window's page.
    static func page(_ pid: pid_t, around e: AXUIElement? = nil) -> String? {
        var at = e
        for _ in 0..<80 {
            guard let x = at else { break }
            if string(x, kAXRoleAttribute) == "AXWebArea", let p = path(of: x) { return p }
            at = element(x, kAXParentAttribute)
        }
        if e != nil { return nil }
        return search(pid) { $1 == "AXWebArea" }.compactMap(path).first
    }

    /// What is under the pointer: (role, everything that names it), up to the nearest button.  nil: the app didn't answer.
    static func button(_ pid: pid_t, at p: CGPoint) -> (String, String)? {
        var hit: AXUIElement?
        let r = AXUIElementCopyElementAtPosition(app(pid, wait: 0.25), Float(p.x), Float(p.y), &hit)
        if r == .cannotComplete { return nil }
        var at = hit
        for _ in 0..<5 {
            guard let e = at else { break }
            let role = string(e, kAXRoleAttribute)
            if [kAXButtonRole, kAXMenuItemRole, kAXPopUpButtonRole, kAXMenuButtonRole].contains(role) {
                let names = [kAXDescriptionAttribute, kAXTitleAttribute, kAXHelpAttribute, kAXIdentifierAttribute, "AXDOMIdentifier"]
                return (role, names.map { string(e, $0) }.joined(separator: " "))
            }
            at = element(e, kAXParentAttribute)
        }
        return ("", "")
    }

    /// Is the system's "choose a file" window open in this app?
    static func choosingFile(_ pid: pid_t) -> Bool {
        guard let w = element(app(pid, wait: 0.25), kAXFocusedWindowAttribute) else { return false }
        if string(w, kAXIdentifierAttribute) == "open-panel" { return true }
        return (get(w, kAXChildrenAttribute) as? [AXUIElement] ?? []).contains { string($0, kAXIdentifierAttribute) == "open-panel" }
    }
}

// MARK: - the gate

struct FileAnswer: Decodable {
    struct One: Decodable { var name: String; var path: String?; var count: Int?; var notes: [String]?; var error: String? }
    var ok: Bool
    var files: [One]?
    var error: String?
}

func bare(_ s: String) -> String { s.filter { !$0.isWhitespace && $0 != "\u{200B}" && $0 != "\u{FEFF}" } }

final class Gate {
    static let mark: Int64 = 0x6D67_6774  // on the key presses maskguard makes itself
    let controller: Controller
    let work = DispatchQueue(label: "maskguard.gate")
    var tap: CFMachPort?, source: CFRunLoopSource?, timer: Timer?
    var told: (String) -> Void = { _ in }
    var changed: () -> Void = {}

    // one press at a time
    var held: [CGEvent] = []    // what the user pressed; it goes through, or it is dropped
    var typed: [CGEvent] = []   // keys pressed while the check runs: they follow
    var busy = false
    var reviewing = false       // the window is open with a held message
    var swallowUp = false
    var openFor: pid_t = 0

    // files being dragged
    var dragCount = 0, dragState = 0  // 0 nothing, 1 asking, 2 ours (cancelled), 3 not ours
    var dropped: CGEvent?

    init(_ c: Controller) { controller = c }

    var on: Bool {
        get { UserDefaults.standard.bool(forKey: "gate") }
        set { UserDefaults.standard.set(newValue, forKey: "gate"); start() }
    }
    var active: Bool { tap.map { CGEvent.tapIsEnabled(tap: $0) } ?? false }

    // MARK: on and off

    func start() {
        timer?.invalidate()
        timer = nil
        if on { timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in self?.keepGoing() } }
        keepGoing()
    }

    func keepGoing() {
        let was = active
        if on, AXIsProcessTrusted() {
            if tap == nil { makeTap() }
            if let t = tap, !CGEvent.tapIsEnabled(tap: t) { CGEvent.tapEnable(tap: t, enable: true) }
        } else if let t = tap {
            CGEvent.tapEnable(tap: t, enable: false)
            if let s = source { CFRunLoopRemoveSource(CFRunLoopGetMain(), s, .commonModes) }
            CFMachPortInvalidate(t)
            tap = nil
            source = nil
        }
        if active != was {
            if active { for a in NSWorkspace.shared.runningApplications where ClipboardGuard.isAI(a) { Screen.wake(a.processIdentifier) } }
            changed()
        }
    }

    func makeTap() {
        let kinds: [CGEventType] = [.keyDown, .leftMouseDown, .leftMouseUp, .leftMouseDragged]
        let mask = kinds.reduce(CGEventMask(0)) { $0 | (1 << CGEventMask($1.rawValue)) }
        tap = CGEvent.tapCreate(tap: .cgSessionEventTap, place: .headInsertEventTap, options: .defaultTap, eventsOfInterest: mask,
                                callback: { _, type, event, me in
            Unmanaged<Gate>.fromOpaque(me!).takeUnretainedValue().saw(type, event) ? Unmanaged.passUnretained(event) : nil
        }, userInfo: Unmanaged.passUnretained(self).toOpaque())
        guard let t = tap else { return }
        source = CFMachPortCreateRunLoopSource(nil, t, 0)
        CFRunLoopAddSource(CFRunLoopGetMain(), source, .commonModes)
        CGEvent.tapEnable(tap: t, enable: true)
    }

    // replaced in the tests
    var ownWindow: () -> Bool = { NSApp.keyWindow?.isVisible == true }  // the keys go to maskguard itself
    var post: (CGEvent) -> Void = { $0.post(tap: .cgSessionEventTap) }
    var front: () -> NSRunningApplication? = { NSWorkspace.shared.frontmostApplication }
    var guarded: (pid_t) -> Bool = { ClipboardGuard.isAI(NSRunningApplication(processIdentifier: $0)) }

    // MARK: what the user presses

    /// true: let it through.  Runs for every key and click, so it must be quick: the checks come later.
    func saw(_ type: CGEventType, _ e: CGEvent) -> Bool {
        if type == .tapDisabledByTimeout || type == .tapDisabledByUserInput {
            if let t = tap { CGEvent.tapEnable(tap: t, enable: true) }
            return true
        }
        if e.getIntegerValueField(.eventSourceUserData) == Gate.mark { return true }
        switch type {
        case .keyDown: return key(e)
        case .leftMouseDown: return press(e)
        case .leftMouseDragged: return drag(e)
        case .leftMouseUp:
            if swallowUp { swallowUp = false; return false }
            if dragState == 1 { dropped = e.copy(); return false }
            return true
        default: return true
        }
    }

    /// The AI app that gets this event, if it is one.
    func owner(_ e: CGEvent) -> pid_t? {
        if ownWindow() { return nil }
        if let f = front()?.processIdentifier, guarded(f) { return f }
        let t = pid_t(e.getIntegerValueField(.eventTargetUnixProcessID))
        return t > 0 && guarded(t) ? t : nil
    }

    func key(_ e: CGEvent) -> Bool {
        guard let pid = owner(e) else { return true }
        let code = Int(e.getIntegerValueField(.keyboardEventKeycode)), flags = e.flags
        if busy {
            let risky = [kVK_Return, kVK_ANSI_KeypadEnter].contains(code) || (flags.contains(.maskCommand) && [kVK_ANSI_V, kVK_ANSI_U].contains(code))
            if reviewing || held.isEmpty {  // the user went back to the app, or waits for files
                if risky, reviewing { controller.show() }
                return !risky
            }
            if typed.count < 200, let c = e.copy() { typed.append(c) }
            return false
        }
        let command = flags.contains(.maskCommand), control = flags.contains(.maskControl)
        if code == kVK_Return || code == kVK_ANSI_KeypadEnter {
            if flags.contains(.maskShift) || flags.contains(.maskAlternate) { return true }  // a new line
            if e.getIntegerValueField(.keyboardEventAutorepeat) != 0 { return false }
            hold(e, pid) { self.checkText(pid, clicked: false) }
            return false
        }
        if command, !control, code == kVK_ANSI_V {
            hold(e, pid) { self.checkPaste(pid) }
            return false
        }
        if command, !control, code == kVK_ANSI_U, !flags.contains(.maskShift), !flags.contains(.maskAlternate) {
            hold(e, pid) { self.outsideCode(pid) { self.chooseFiles(pid) } }
            return false
        }
        return true
    }

    func press(_ e: CGEvent) -> Bool {
        dragCount = NSPasteboard(name: .drag).changeCount
        dragState = 0
        guard let pid = owner(e), windowOwner(e) ?? pid == pid else { return true }
        let two = e.getIntegerValueField(.mouseEventClickState) >= 2
        let what = Screen.button(pid, at: e.location)
        let name = what?.1 ?? ""
        let picker = (two || name.contains("OKButton")) && Screen.choosingFile(pid)
        let sends = [kAXButtonRole, ""].contains(what?.0 ?? "") && Screen.matches(Screen.send, name)
        let attaches = [kAXButtonRole, kAXMenuItemRole].contains(what?.0 ?? "") && Screen.matches(Screen.attach, name)
        guard what == nil || picker || sends || attaches else { return true }
        swallowUp = true
        if busy { if reviewing { controller.show() }; return false }
        hold(e, pid) {
            if picker || (attaches && !sends) {
                self.outsideCode(pid) { self.strike(kVK_Escape); self.chooseFiles(pid) }
            } else if sends {
                self.checkText(pid, clicked: true)
            } else {  // the app was too slow to say what was clicked: ask once more, without hurry
                let again = Screen.button(pid, at: e.location)
                let known = again.map { Screen.matches(Screen.send, $0.1) }
                if known == false { self.letGo() } else { self.checkText(pid, clicked: true) }
            }
        }
        return false
    }

    func windowOwner(_ e: CGEvent) -> pid_t? {
        let id = CGWindowID(truncatingIfNeeded: e.getIntegerValueField(.mouseEventWindowUnderMousePointer))
        guard id != 0, let list = CGWindowListCopyWindowInfo([.optionIncludingWindow], id) as? [[String: Any]] else { return nil }
        return list.first?[kCGWindowOwnerPID as String] as? pid_t
    }

    // MARK: holding a press

    func hold(_ e: CGEvent, _ pid: pid_t, _ check: @escaping () -> Void) {
        busy = true
        held = [e.copy()].compactMap { $0 }
        typed = []
        openFor = pid
        work.async(execute: check)
    }

    /// The press goes through as the user made it, and the keys pressed in the meantime follow.
    func letGo() {
        DispatchQueue.main.async {
            for e in self.held {
                self.send(e)
                if e.type == .leftMouseDown, let up = e.copy() { up.type = .leftMouseUp; self.send(up) }
                if e.type == .keyDown, let up = e.copy() { up.type = .keyUp; self.send(up) }
            }
            for e in self.typed { self.send(e) }
            self.drop()
        }
    }

    func drop() {
        held = []
        typed = []
        busy = false
        reviewing = false
    }

    func stop(_ why: String) {
        DispatchQueue.main.async {
            self.drop()
            self.controller.refuse(why)
        }
    }

    func send(_ e: CGEvent) {
        e.setIntegerValueField(.eventSourceUserData, value: Gate.mark)
        post(e)
    }

    func strike(_ code: Int, _ flags: CGEventFlags = []) {
        let s = CGEventSource(stateID: .privateState)
        for down in [true, false] {
            guard let e = CGEvent(keyboardEventSource: s, virtualKey: CGKeyCode(code), keyDown: down) else { continue }
            e.flags = flags
            send(e)
        }
    }

    // MARK: text

    func inCode(_ pid: pid_t, _ e: AXUIElement? = nil) -> Bool {
        Screen.page(pid, around: e).map { Screen.matches(Screen.codeTab, $0) } ?? false
    }

    func outsideCode(_ pid: pid_t, _ go: @escaping () -> Void) {
        if inCode(pid) { letGo() } else { DispatchQueue.main.async(execute: go) }
    }

    func checkText(_ pid: pid_t, clicked: Bool) {
        var f = clicked ? Screen.composer(pid) : Screen.focus(pid)
        for _ in 0..<5 {
            guard case .unknown = f else { break }
            Screen.wake(pid)
            Thread.sleep(forTimeInterval: 0.2)
            f = clicked ? Screen.composer(pid) : Screen.focus(pid)
        }
        if !clicked, case .unknown = f {
            if Screen.choosingFile(pid) { outsideCode(pid) { self.strike(kVK_Escape); self.chooseFiles(pid) }; return }
            f = Screen.composer(pid)  // nothing has the focus: check the message box all the same
        }
        switch f {
        case .elsewhere: letGo()
        case .unknown:
            if inCode(pid) { letGo() } else { stop("maskguard can't find the message box in this app, so nothing was sent.") }
        case .box(let box, let text):
            let page = Screen.page(pid, around: box)
            if let p = page, Screen.matches(Screen.codeTab, p) || Screen.matches(Screen.account, p) { letGo(); return }
            if bare(text).isEmpty { letGo(); return }
            let r = Engine.ask("preview", text)
            guard r.ok, let masked = r.text else {
                stop("The message couldn't be checked (\(r.error ?? "no answer")), so nothing was sent.")
                return
            }
            if masked == text { letGo(); return }
            DispatchQueue.main.async {
                self.reviewing = true
                self.controller.review(text, for: NSRunningApplication(processIdentifier: pid)) { ok in
                    if let ok { self.replace(box, with: ok, was: text, pid) } else { self.drop() }
                }
            }
        }
    }

    /// Put the masked text in the box, read the box, and only then let the press through.
    func replace(_ box: AXUIElement, with masked: String, was: String, _ pid: pid_t) {
        guard let app = NSRunningApplication(processIdentifier: pid), !app.isTerminated else { drop(); return }
        let pb = NSPasteboard.general, before = ClipboardGuard.snapshot(pb)
        typed = []
        reviewing = false
        controller.put(masked)
        let ours = pb.changeCount
        app.activate()
        work.async {
            let deadline = Date().addingTimeInterval(3)
            while Date() < deadline, self.front()?.processIdentifier != pid || Gate.modifiersDown() { Thread.sleep(forTimeInterval: 0.05) }
            AXUIElementSetAttributeValue(box, kAXFocusedAttribute as CFString, kCFBooleanTrue)
            Thread.sleep(forTimeInterval: 0.1)
            guard self.front()?.processIdentifier == pid, let now = Screen.value(box), bare(now) == bare(was) else {
                self.stop("The text in the app changed, so nothing was sent. The masked text is copied.")
                return
            }
            DispatchQueue.main.async { self.strike(kVK_ANSI_A, .maskCommand); self.strike(kVK_ANSI_V, .maskCommand) }
            let wanted = Set(Gate.placeholders(masked))
            var fine = false
            for _ in 0..<30 where !fine {
                Thread.sleep(forTimeInterval: 0.1)
                guard let now = Screen.value(box), bare(now) != bare(was), wanted.isSubset(of: Gate.placeholders(now)) else { continue }
                let r = Engine.ask("preview", now)
                fine = r.ok && r.text == now && (bare(now) == bare(masked) || bare(now).count >= bare(masked).count * 8 / 10)
            }
            guard fine else {
                self.stop("maskguard couldn't confirm that the box holds only the masked text, so nothing was sent. "
                          + "The masked text is copied: select everything in the box and press ⌘V.")
                return
            }
            Thread.sleep(forTimeInterval: 0.15)
            self.letGo()
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { Gate.giveBack(before, if: ours) }
        }
    }

    static func placeholders(_ s: String) -> [String] {
        placeholder.matches(in: s, range: NSRange(s.startIndex..., in: s)).compactMap { Range($0.range, in: s).map { String(s[$0]) } }
    }

    static func modifiersDown() -> Bool {
        !CGEventSource.flagsState(.combinedSessionState).intersection([.maskCommand, .maskShift, .maskAlternate, .maskControl]).isEmpty
    }

    static func giveBack(_ items: [NSPasteboardItem], if ours: Int) {
        let pb = NSPasteboard.general
        if pb.changeCount == ours { pb.clearContents(); pb.writeObjects(items) }
    }

    // MARK: pasting

    func checkPaste(_ pid: pid_t) {
        if inCode(pid) { letGo(); return }
        DispatchQueue.main.async {
            let pb = NSPasteboard.general
            let files = pb.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL] ?? []
            if !files.isEmpty { self.attach(files, pid); return }
            guard let text = pb.string(forType: .string), !text.isEmpty else {
                if pb.types?.contains(where: { [.png, .tiff, .pdf].contains($0) }) == true { self.picture() } else { self.letGo() }
                return
            }
            let html = pb.string(forType: .html) ?? ""
            self.work.async {
                let r = Engine.ask("mask", text)
                let rich = html.isEmpty ? r : Engine.ask("preview", html)
                guard r.ok, rich.ok, let masked = r.text else {
                    self.stop("The copied text couldn't be checked, so it wasn't pasted.")
                    return
                }
                if masked == text, html.isEmpty || rich.text == html { self.letGo(); return }
                DispatchQueue.main.async {
                    let before = ClipboardGuard.snapshot(pb)
                    self.controller.put(masked)
                    let ours = pb.changeCount
                    self.letGo()
                    if masked != text { self.told("\(privateValues(max(1, r.count ?? 0))) hidden in what you pasted.") }
                    DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { Gate.giveBack(before, if: ours) }
                }
            }
        }
    }

    func picture() {
        let yes = ask("maskguard can't check pictures", "Names, faces and numbers in the picture would reach the AI as they are.",
                      ["Don't paste", "Paste it anyway"]) == 1
        guard yes else { drop(); return }
        back(to: openFor) { self.letGo() }
    }

    // MARK: files

    func chooseFiles(_ pid: pid_t) {
        NSApp.activate(ignoringOtherApps: true)
        let p = NSOpenPanel()
        p.allowsMultipleSelection = true
        p.canChooseDirectories = false
        p.message = "Choose files for the AI. maskguard attaches masked copies; your files don't change."
        p.prompt = "Mask"
        p.collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary]
        if p.runModal() == .OK { attach(p.urls, pid) } else { drop(); back(to: pid) {} }
    }

    /// Make masked copies, show what was hidden, and paste them into the app.
    func attach(_ files: [URL], _ pid: pid_t) {
        busy = true
        told("Checking \(files.count == 1 ? "a file" : "\(files.count) files")…")
        work.async {
            let r = Engine.files(files.map { $0.path })
            DispatchQueue.main.async {
                guard r.ok, let all = r.files, all.count == files.count else {
                    _ = self.ask("Not attached", "The files couldn't be checked: \(r.error ?? "no answer").", ["OK"], warning: true)
                    self.drop()
                    return
                }
                let good = all.filter { $0.path != nil }, bad = zip(all, files).filter { $0.0.path == nil }
                var lines = good.map { "✓ \($0.name): \(privateValues($0.count ?? 0)) hidden" + ($0.notes ?? []).map { "\n    \($0)" }.joined() }
                lines += bad.map { "✗ \($0.0.name): \($0.0.error ?? "it can't be checked")" }
                if !good.isEmpty { lines += ["", "Names in ordinary text are easily missed. Look the copy over if it matters."] }
                var buttons = good.isEmpty ? ["Don't attach"] : [good.count == 1 ? "Attach the masked copy" : "Attach the masked copies", "Cancel"]
                if !good.isEmpty { buttons.append("Look at \(good.count == 1 ? "it" : "them") first") }
                if !bad.isEmpty { buttons.append("Attach ✗ unmasked") }
                let title = good.isEmpty ? "This can't be masked" : "Masked \(good.count == 1 ? "copy" : "copies") ready"
                var paths = good.compactMap { $0.path }.map { URL(fileURLWithPath: $0) }
                let pressed = buttons[self.ask(title, lines.joined(separator: "\n"), buttons, warning: !bad.isEmpty)]
                if pressed.hasPrefix("Look") {
                    NSWorkspace.shared.activateFileViewerSelecting(paths)
                    self.drop()
                    return
                }
                if pressed == "Attach ✗ unmasked" { paths += bad.map { $0.1 } }
                if pressed == "Cancel" || pressed == "Don't attach" { self.drop(); self.back(to: pid) {}; return }
                self.paste(paths, pid)
            }
        }
    }

    func paste(_ files: [URL], _ pid: pid_t) {
        let pb = NSPasteboard.general, before = ClipboardGuard.snapshot(pb)
        back(to: pid) {
            self.work.async {
                if case .box(let box, _) = Screen.composer(pid) {
                    AXUIElementSetAttributeValue(box, kAXFocusedAttribute as CFString, kCFBooleanTrue)
                    Thread.sleep(forTimeInterval: 0.1)
                }
                DispatchQueue.main.async {
                    pb.clearContents()
                    pb.writeObjects(files as [NSURL])
                    let ours = pb.changeCount
                    self.controller.ownChange = ours
                    self.drop()
                    self.strike(kVK_ANSI_V, .maskCommand)
                    self.told("Attached. If you don't see the file, press ⌘V.")
                    DispatchQueue.main.asyncAfter(deadline: .now() + 12) { Gate.giveBack(before, if: ours) }
                }
            }
        }
    }

    func back(to pid: pid_t, tries: Int = 30, _ then: @escaping () -> Void) {
        guard let app = NSRunningApplication(processIdentifier: pid), !app.isTerminated else { drop(); return }
        if tries == 30 { app.activate() }
        if front()?.processIdentifier == pid, !Gate.modifiersDown() { then(); return }
        if tries == 0 { stop("maskguard couldn't get back to the app, so nothing was sent."); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { self.back(to: pid, tries: tries - 1, then) }
    }

    var dialog: (String, String, [String], Bool) -> Int = { title, text, buttons, warning in
        NSApp.activate(ignoringOtherApps: true)
        let a = NSAlert()
        a.messageText = title
        a.informativeText = text
        if warning { a.alertStyle = .critical }
        for b in buttons { a.addButton(withTitle: b) }
        a.window.level = .floating
        a.window.collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary]
        return a.runModal().rawValue - NSApplication.ModalResponse.alertFirstButtonReturn.rawValue
    }
    func ask(_ t: String, _ i: String, _ b: [String], warning: Bool = false) -> Int { dialog(t, i, b, warning) }

    // MARK: dropping files

    func drag(_ e: CGEvent) -> Bool {
        guard dragState == 0, !busy else { return true }
        let pb = NSPasteboard(name: .drag)
        guard pb.changeCount != dragCount, let pid = windowOwner(e), guarded(pid) else { return true }
        let files = pb.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL] ?? []
        if files.isEmpty { dragState = 3; return true }
        dragState = 1
        dropped = nil
        work.async {
            let code = self.inCode(pid)
            DispatchQueue.main.async {
                self.dragState = code ? 3 : 2
                if !code { self.strike(kVK_Escape) }  // the files fly back to where they came from
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) {
                    if let up = self.dropped { self.dropped = nil; self.send(up) }
                    if !code { self.attach(files, pid) }
                }
            }
        }
        return true
    }

    // MARK: for finding faults

    /// What maskguard can recognise in the app: kinds and names of controls, never any text the user wrote.
    func report(_ app: NSRunningApplication) -> String {
        let pid = app.processIdentifier
        var lines = ["maskguard check of \(app.localizedName ?? "?")", "allowed: \(AXIsProcessTrusted())  checking: \(active)"]
        switch Screen.composer(pid) {
        case .box(let e, let s): lines.append("message box: found (\(Screen.string(e, kAXRoleAttribute)), \(s.count) characters)")
        default: lines.append("message box: NOT found")
        }
        lines.append("page: \(Screen.page(pid).map { String($0.split(separator: "/").first ?? "/") } ?? "unknown")  code tab: \(inCode(pid))")
        var sends = 0, attaches = 0, buttons = 0
        _ = Screen.search(pid) { e, role in
            guard [kAXButtonRole, kAXPopUpButtonRole, kAXMenuButtonRole].contains(role) else { return false }
            buttons += 1
            let name = [kAXDescriptionAttribute, kAXTitleAttribute, kAXIdentifierAttribute, "AXDOMIdentifier"].map { Screen.string(e, $0) }.joined(separator: " ")
            if Screen.matches(Screen.send, name) { sends += 1 } else if Screen.matches(Screen.attach, name) { attaches += 1 }
            return false
        }
        lines.append("buttons: \(buttons)  Send recognised: \(sends)  Attach recognised: \(attaches)")
        return lines.joined(separator: "\n")
    }
}
