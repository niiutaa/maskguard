// Shows the real values over the placeholders in an AI app's replies, for the user's eyes only.
//
// The values are drawn in a window of maskguard's own, above the AI app.  The app's text isn't touched: it, and the AI, still
// have only the placeholders, also when a reply is copied.  The window lets clicks through, is hidden from screen readers and
// other apps' view of the screen as far as macOS allows, and is there only while the AI app is in front.
//
// maskguard reads the text on the visible page to find placeholders.  It keeps nothing but the placeholders' values, in memory.

import AppKit

struct Spot: Equatable {
    var rect: CGRect       // on the screen, from the top left, as the accessibility interface counts
    var name: String       // the placeholder
    var rest: CGRect?      // its second part, when it is broken over two lines
}

// MARK: - finding placeholders on the screen

final class Finder {
    var counts = (texts: 0, places: 0, hidden: 0, way: "-")  // for the check report
    private var boxes: [CGRect] = [], boxesAt = Date.distantPast
    private var page: String?, area: AXUIElement?, pageAt = Date.distantPast
    private var slow: [AXUIElement] = [], slowAt = Date.distantPast

    static func ask(_ e: AXUIElement, _ name: String, _ p: CFTypeRef) -> (AXError, AnyObject?) {
        var v: CFTypeRef?
        let r = AXUIElementCopyParameterizedAttributeValue(e, name as CFString, p, &v)
        return (r, v)
    }

    static func frame(_ e: AXUIElement) -> CGRect? {
        guard let p = Screen.get(e, kAXPositionAttribute), let s = Screen.get(e, kAXSizeAttribute) else { return nil }
        var at = CGPoint.zero, size = CGSize.zero
        AXValueGetValue(p as! AXValue, .cgPoint, &at)
        AXValueGetValue(s as! AXValue, .cgSize, &size)
        return CGRect(origin: at, size: size)
    }

    private func search(_ area: AXUIElement, _ key: String, text: String? = nil, limit: Int) -> [AXUIElement]? {
        var q: [String: Any] = ["AXSearchKey": key, "AXResultsLimit": limit, "AXVisibleOnly": true, "AXDirection": "AXDirectionNext", "AXImmediateDescendantsOnly": false]
        if let t = text { q["AXSearchText"] = t }
        let (r, v) = Finder.ask(area, "AXUIElementsForSearchPredicate", q as CFDictionary)
        return r == .success ? v as? [AXUIElement] ?? [] : nil
    }

    func forget() { area = nil; pageAt = .distantPast; boxesAt = .distantPast; slowAt = .distantPast; slow = [] }

    /// Every placeholder that can be seen in the app's front window, except in the box where the user writes.
    func find(_ pid: pid_t) -> [Spot] {
        let now = Date()
        page = area.flatMap(Screen.path)
        if page == nil, now.timeIntervalSince(pageAt) > 2 {
            pageAt = now
            area = Screen.search(pid, first: true) { $1 == "AXWebArea" && Screen.path(of: $0) != nil }.first
            page = area.flatMap(Screen.path)
        }
        if let p = page, Screen.matches(Screen.codeTab, p) { return [] }  // the plugin shows the values there
        guard let window = Screen.element(Screen.app(pid), kAXFocusedWindowAttribute), let inside = Finder.frame(window) else { return [] }

        var texts: [AXUIElement] = []
        counts.way = "-"
        if let a = area, var found = search(a, "AXStaticTextSearchKey", text: "<<", limit: 60) {
            for card in search(a, "AXFrameSearchKey", limit: 8) ?? [] {  // a page inside the page, such as a draft e-mail
                for e in search(card, "AXStaticTextSearchKey", text: "<<", limit: 30) ?? [] where !found.contains(where: { CFEqual($0, e) }) { found.append(e) }
            }
            texts = found
            counts.way = "search"
            if found.isEmpty, now.timeIntervalSince(slowAt) > 1 {
                slowAt = now
                slow = (search(a, "AXStaticTextSearchKey", limit: 400) ?? []).filter { hasPlaceholder(Screen.value($0) ?? "") }
            }
            if found.isEmpty { texts = slow }
        } else {
            if now.timeIntervalSince(slowAt) > 1.5 {
                slowAt = now
                slow = Screen.search(pid) { e, role in
                    [kAXStaticTextRole, kAXTextAreaRole].contains(role) && hasPlaceholder(Screen.value(e) ?? "")
                }
            }
            texts = slow
            counts.way = "walk"
        }
        if now.timeIntervalSince(boxesAt) > 1 { boxesAt = now; boxes = writing(pid) }
        counts.texts = texts.count
        var out: [Spot] = [], hidden = 0
        for e in texts.prefix(80) {
            guard let s = Screen.value(e), let f = Finder.frame(e), f.intersects(inside) else { continue }
            let mine = out.count
            for m in placeholder.matches(in: s, range: NSRange(s.startIndex..., in: s)) {
                guard let r = Range(m.range, in: s), let (rect, rest) = Finder.place(e, s, m.range, f) else { continue }
                let middle = CGPoint(x: rect.midX, y: rect.midY)
                if !inside.contains(middle) || boxes.contains(where: { $0.contains(middle) }) { continue }
                out.append(Spot(rect: rect, name: String(s[r]), rest: rest))
            }
            // a menu or a dialog may lie over the text
            if out.count > mine, covered(pid, e, out[mine].rect) { hidden += out.count - mine; out.removeSubrange(mine...) }
        }
        counts.places = out.count
        counts.hidden = hidden
        return out
    }

    /// What the app answers about the first placeholder text: numbers only, for the check report.
    func probe(_ pid: pid_t) -> String {
        var lines: [String] = []
        if let a = area ?? Screen.search(pid, first: true, { $1 == "AXWebArea" && Screen.path(of: $0) != nil }).first {
            for (what, key, text) in [("<<", "AXStaticTextSearchKey", "<<"), ("text", "AXStaticTextSearchKey", nil), ("pages", "AXFrameSearchKey", nil), ("boxes", "AXTextFieldSearchKey", nil)] as [(String, String, String?)] {
                lines.append("\(what): \(search(a, key, text: text, limit: 400).map { String($0.count) } ?? "no answer")")
            }
        } else { lines.append("no web page") }
        let all = Screen.search(pid) { e, r in (Screen.value(e) ?? "").contains("<<") || (Screen.get(e, kAXTitleAttribute) as? String ?? "").contains("<<") }
        lines.append("by walking: \(all.count)")
        for e in all.prefix(4) {
            let s = Screen.value(e) ?? "", f = Finder.frame(e) ?? .zero
            let m = placeholder.firstMatch(in: s, range: NSRange(s.startIndex..., in: s))
            let b = m.flatMap { Finder.bounds(e, $0.range, f) }
            lines.append("\(Screen.string(e, kAXRoleAttribute)) whole: \(m != nil) frame: \(f.integral) letters: \(b.map { "\($0.integral)" } ?? "no answer")")
        }
        return lines.joined(separator: "  ")
    }

    /// The boxes the user writes in: there, the placeholders themselves must stay visible.
    private func writing(_ pid: pid_t) -> [CGRect] {
        var all = area.flatMap { search($0, "AXTextFieldSearchKey", limit: 12) } ?? []
        if area == nil { all = Screen.search(pid) { $1 == kAXTextAreaRole } }
        var rects = [all.compactMap(Finder.frame).max { $0.maxY < $1.maxY }].compactMap { $0 }  // the message box is the lowest one
        if case .box(let e, _) = Screen.focus(pid), let f = Finder.frame(e) { rects.append(f) }
        return rects
    }

    /// Where some letters of a text are.  nil: the app doesn't say.
    static func bounds(_ e: AXUIElement, _ r: NSRange, _ frame: CGRect) -> CGRect? {
        var range = CFRange(location: r.location, length: r.length)
        guard let p = AXValueCreate(.cfRange, &range) else { return nil }
        guard let v = ask(e, kAXBoundsForRangeParameterizedAttribute, p).1, CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
        var b = CGRect.zero
        guard AXValueGetValue(v as! AXValue, .cgRect, &b), b.width > 2, b.height > 4 else { return nil }
        let room = frame.insetBy(dx: -6, dy: -6)
        if room.contains(CGPoint(x: b.midX, y: b.midY)) { return b }
        // some apps count from the bottom of the screen
        let up = CGRect(x: b.minX, y: (NSScreen.screens.first?.frame.height ?? 0) - b.maxY, width: b.width, height: b.height)
        return room.contains(CGPoint(x: up.midX, y: up.midY)) ? up : nil
    }

    static func place(_ e: AXUIElement, _ s: String, _ r: NSRange, _ frame: CGRect) -> (CGRect, CGRect?)? {
        guard let all = bounds(e, r, frame) else { return guess(s, r, frame).map { ($0, nil) } }
        guard let first = bounds(e, NSRange(location: r.location, length: 1), frame), all.height > first.height * 1.6 else { return (all, nil) }
        var low = 1, high = r.length - 1  // how many letters are on the first line
        while low < high {
            let mid = (low + high + 1) / 2
            guard let b = bounds(e, NSRange(location: r.location + mid - 1, length: 1), frame) else { return nil }
            if abs(b.midY - first.midY) < first.height / 2 { low = mid } else { high = mid - 1 }
        }
        guard let a = bounds(e, NSRange(location: r.location, length: low), frame),
              let b = bounds(e, NSRange(location: r.location + low, length: r.length - low), frame) else { return nil }
        return a.width >= b.width ? (a, b) : (b, a)
    }

    /// For one line of text whose app doesn't tell where the letters are.
    static func guess(_ s: String, _ r: NSRange, _ f: CGRect) -> CGRect? {
        guard f.height < 34, !s.contains("\n") else { return nil }
        let font = NSFont.systemFont(ofSize: 14), n = s as NSString
        func width(_ t: String) -> CGFloat { (t as NSString).size(withAttributes: [.font: font]).width }
        let all = width(s)
        if all <= 0 { return nil }
        let x = width(n.substring(to: r.location)) / all, w = width(n.substring(with: r)) / all
        return CGRect(x: f.minX + x * f.width, y: f.minY, width: w * f.width, height: f.height)
    }

    private func covered(_ pid: pid_t, _ e: AXUIElement, _ r: CGRect) -> Bool {
        var hit: AXUIElement?
        guard AXUIElementCopyElementAtPosition(Screen.app(pid, wait: 0.25), Float(r.midX), Float(r.midY), &hit) == .success, let h = hit else { return false }
        func family(_ a: AXUIElement, has b: AXUIElement) -> Bool {
            var at: AXUIElement? = a
            for _ in 0..<8 { guard let x = at else { return false }; if CFEqual(x, b) { return true }; at = Screen.element(x, kAXParentAttribute) }
            return false
        }
        return !family(e, has: h) && !family(h, has: e)
    }
}

// MARK: - drawing the values

final class Chips: NSView {
    var items: [(Spot, String)] = [] { didSet { needsDisplay = true } }
    var screenTop: CGFloat = 0
    var pointer = CGPoint.zero { didSet { if over(oldValue) != over(pointer) { needsDisplay = true } } }
    override var isFlipped: Bool { true }

    func over(_ p: CGPoint) -> Int? { items.firstIndex { $0.0.rect.contains(p) } }

    override func draw(_ dirty: NSRect) {
        guard let origin = window?.frame else { return }
        func here(_ r: CGRect) -> CGRect { r.offsetBy(dx: -origin.minX, dy: -(screenTop - origin.maxY)) }
        let dark = effectiveAppearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        let paper = dark ? NSColor(red: 0.13, green: 0.23, blue: 0.16, alpha: 1) : NSColor(red: 0.89, green: 0.96, blue: 0.90, alpha: 1)
        let ink = dark ? NSColor.white : NSColor.black, top = over(pointer)
        for i in items.indices.filter({ $0 != top }) + (top.map { [$0] } ?? []) {  // the one under the pointer is drawn last, in full
            let (spot, value) = items[i]
            var r = here(spot.rect).insetBy(dx: -1, dy: 0)
            let text = value.replacingOccurrences(of: "\n", with: " ")
            func look(_ size: CGFloat) -> [NSAttributedString.Key: Any] {
                let p = NSMutableParagraphStyle()
                p.lineBreakMode = .byTruncatingTail
                return [.font: NSFont.systemFont(ofSize: size), .foregroundColor: ink, .underlineStyle: NSUnderlineStyle.single.rawValue, .paragraphStyle: p]
            }
            var size = min(max(r.height * 0.74, 9), 40)
            var need = (text as NSString).size(withAttributes: look(size))
            if i == top { r.size.width = min(max(r.width, need.width + 6), max(60, bounds.maxX - r.minX - 4)) }
            let smallest = size * 0.78
            while need.width > r.width - 4, size > smallest { size -= 0.5; need = (text as NSString).size(withAttributes: look(size)) }
            paper.setFill()
            if let more = spot.rest { NSBezierPath(roundedRect: here(more).insetBy(dx: -1, dy: 0), xRadius: 3, yRadius: 3).fill() }
            NSBezierPath(roundedRect: r, xRadius: 3, yRadius: 3).fill()
            (text as NSString).draw(with: CGRect(x: r.minX + 2, y: r.midY - need.height / 2, width: r.width - 3, height: need.height),
                                    options: [.usesLineFragmentOrigin, .truncatesLastVisibleLine], attributes: look(size))
        }
    }
}

final class Reveal {
    let finder = Finder(), chips = Chips()
    let work = DispatchQueue(label: "maskguard.reveal")
    let window = NSPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    var timer: Timer?, looking = false, watch: [Any] = [], quietUntil = Date.distantPast
    var known: [String: String] = [:], unknown: [String: Date] = [:]
    // replaced in the tests
    var front: () -> NSRunningApplication? = { NSWorkspace.shared.frontmostApplication }
    var guarded: (NSRunningApplication?) -> Bool = { ClipboardGuard.isAI($0) }
    lazy var find: (pid_t) -> [Spot] = { [finder] in finder.find($0) }

    init() {
        window.contentView = chips
        window.isOpaque = false
        window.backgroundColor = .clear
        window.hasShadow = false
        window.ignoresMouseEvents = true
        window.hidesOnDeactivate = false
        window.level = .floating
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        window.sharingType = .none  // not in screenshots and shared screens, where macOS still respects this
        window.setAccessibilityElement(false)
        window.setAccessibilityHidden(true)
        chips.setAccessibilityElement(false)
    }

    var on: Bool {
        get { UserDefaults.standard.bool(forKey: "reveal") }
        set { UserDefaults.standard.set(newValue, forKey: "reveal"); start() }
    }

    func start() {
        timer?.invalidate()
        timer = nil
        watch.forEach(NSEvent.removeMonitor)
        watch = []
        guard on else { hide(); known = [:]; unknown = [:]; return }
        timer = Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { [weak self] _ in self?.look() }
        // while the page moves the values would lag behind it: show them again when it rests
        if let m = NSEvent.addGlobalMonitorForEvents(matching: [.scrollWheel], handler: { [weak self] _ in self?.rest() }) { watch.append(m) }
    }

    func rest() {
        quietUntil = Date().addingTimeInterval(0.2)
        window.orderOut(nil)
    }

    func hide() {
        chips.items = []
        window.orderOut(nil)
    }

    func look() {
        guard AXIsProcessTrusted() || timer == nil, let app = front(), guarded(app) else {
            if !chips.items.isEmpty || window.isVisible { hide(); finder.forget() }
            return
        }
        chips.pointer = NSEvent.mouseLocation.flippedOnScreen
        if looking || Date() < quietUntil { return }
        looking = true
        let pid = app.processIdentifier, began = Date()
        work.async {
            let spots = self.find(pid)
            let new = Set(spots.map { $0.name })
            let ask = DispatchQueue.main.sync {
                new.filter { self.known[$0] == nil && (self.unknown[$0] ?? .distantPast) < Date().addingTimeInterval(-10) }
            }
            if !ask.isEmpty {
                let got = Engine.ask("values", ask.sorted().joined(separator: " ")).values ?? [:]
                DispatchQueue.main.sync {
                    self.known.merge(got) { $1 }
                    for n in ask where got[n] == nil { self.unknown[n] = Date() }
                }
            }
            DispatchQueue.main.async {
                self.looking = false
                // the page moved, or the user left the app, while this was being found out
                guard self.quietUntil < began, self.front()?.processIdentifier == pid else { return }
                self.show(spots.compactMap { s in self.known[s.name].map { (s, $0) } })
            }
        }
    }

    func show(_ items: [(Spot, String)]) {
        guard !items.isEmpty, let main = NSScreen.screens.first else { hide(); return }
        let top = main.frame.height
        let all = items.map { $0.0.rect }.reduce(CGRect.null) { $0.union($1) }
        let screen = NSScreen.screens.first { $0.frame.contains(CGPoint(x: all.midX, y: top - all.midY)) } ?? main
        if window.frame != screen.frame { window.setFrame(screen.frame, display: false) }
        chips.screenTop = top
        if chips.items.map({ $0.0 }) != items.map({ $0.0 }) || chips.items.map({ $0.1 }) != items.map({ $0.1 }) { chips.items = items }
        if !window.isVisible { window.orderFrontRegardless() }
    }

    var report: String {
        let c = finder.counts
        return "real values: \(on ? "on" : "off")  found by: \(c.way)  texts: \(c.texts)  places: \(c.places)  covered: \(c.hidden)  shown: \(chips.items.count)  known: \(known.count)  unknown: \(unknown.count)"
    }
}

extension NSPoint {
    /// From the top left of the first screen, as the accessibility interface counts.
    var flippedOnScreen: CGPoint { CGPoint(x: x, y: (NSScreen.screens.first?.frame.height ?? 0) - y) }
}
