// The second part of main.swift: the real values over the placeholders (src/maskguard/reveal.swift).
import AppKit

func testReveal() {
    let masked = Engine.ask("mask", "Name: Margaret Holloway\nAddress: 48 Maple Street, Springfield, IL 62704\nmail: \(mail)").text!
    let ph = Gate.placeholders(masked)
    guard ph.count == 3 else { check("three values to show", false); return }
    let w = NSWindow(contentRect: NSRect(x: 120, y: 260, width: 620, height: 340), styleMask: [.titled], backing: .buffered, defer: false)
    func area(_ s: String, _ r: NSRect) -> NSTextView {
        let t = NSTextView(frame: r)
        t.font = .systemFont(ofSize: 15); t.string = s; t.isRichText = false
        w.contentView!.addSubview(t)
        return t
    }
    let reply = area("Dear \(ph[0]),\n\nYour parcel goes to \(ph[1]) on Monday. We will write to \(ph[2]) when it has left.\n\nNot ours: <<" + "EMAIL_7777>>", NSRect(x: 10, y: 110, width: 600, height: 220))
    let narrow = area("Broken here: \(ph[2]) and on.", NSRect(x: 10, y: 24, width: 90, height: 84))
    let message = area("My draft with \(ph[0])", NSRect(x: 170, y: 10, width: 430, height: 30))
    w.makeKeyAndOrderFront(nil); w.makeFirstResponder(message); spin(0.5)

    let v = Reveal()
    v.front = { NSRunningApplication.current }
    v.guarded = { _ in front }
    var front: Bool { get { shownApp } set { shownApp = newValue } }
    v.look(); spin(2)
    let shown = Dictionary(v.chips.items.map { ($0.0.name, $0.1) }, uniquingKeysWith: { a, _ in a })
    check("the values of the reply are shown", shown[ph[0]] == "Margaret Holloway" && shown[ph[2]] == mail && shown.count == 3)
    check("not over the box where the user writes", v.chips.items.filter { $0.0.name == ph[0] }.count == 1)
    check("an unknown placeholder stays", !v.chips.items.contains { $0.0.name.contains("7777") })
    check("a broken placeholder is covered in both lines", v.chips.items.contains { $0.0.rest != nil })
    let h = NSScreen.screens[0].frame.height
    let text = w.convertToScreen(reply.convert(reply.bounds, to: nil)), n = w.convertToScreen(narrow.convert(narrow.bounds, to: nil))
    check("they lie on the text", v.chips.items.allSatisfy { i in
        let p = CGPoint(x: i.0.rect.midX, y: h - i.0.rect.midY)
        return text.contains(p) || n.contains(p)
    })
    check("the app's own text is unchanged", reply.string.contains(ph[0]) && !reply.string.contains("Margaret"))
    check("clicks go through, and it never takes the keyboard", v.window.ignoresMouseEvents && !v.window.canBecomeKey && v.window.sharingType == .none)
    if let out = ProcessInfo.processInfo.environment["MASKGUARD_PICTURES"] { picture(w, v, out + "/reveal.png") }
    if let i = v.chips.items.firstIndex(where: { $0.0.name == ph[1] }) {
        v.chips.pointer = CGPoint(x: v.chips.items[i].0.rect.midX, y: v.chips.items[i].0.rect.midY)
        if let out = ProcessInfo.processInfo.environment["MASKGUARD_PICTURES"] { picture(w, v, out + "/reveal-hover.png") }
    }
    v.rest(); check("hidden while the page moves", !v.window.isVisible)
    spin(0.3); v.look(); spin(1); check("and back when it rests", v.window.isVisible)
    reply.string = "Nothing here"; narrow.string = ""; spin(1.6); v.look(); spin(1); check("gone with the text", v.chips.items.isEmpty && !v.window.isVisible)
    reply.string = "Dear \(ph[0])"; spin(1.6); v.look(); spin(1); check("new text", v.chips.items.count == 1)
    shownApp = false; v.look(); check("gone when another app is in front", v.chips.items.isEmpty && !v.window.isVisible)
    v.start(); check("switched off, the values are forgotten", v.known.isEmpty)
    w.orderOut(nil)
}
var shownApp = true

func picture(_ w: NSWindow, _ v: Reveal, _ path: String) {
    let c = w.contentView!, r = c.bitmapImageRepForCachingDisplay(in: c.bounds)!
    c.cacheDisplay(in: c.bounds, to: r)
    let o = v.chips.bitmapImageRepForCachingDisplay(in: v.chips.bounds)!
    v.chips.cacheDisplay(in: v.chips.bounds, to: o)
    let img = NSImage(size: c.bounds.size)
    img.lockFocus()
    r.draw(in: c.bounds)
    let at = w.convertToScreen(c.frame)
    let from = NSRect(x: at.minX - v.window.frame.minX, y: at.minY - v.window.frame.minY, width: at.width, height: at.height)
    o.draw(in: c.bounds, from: from, operation: .sourceOver, fraction: 1, respectFlipped: false, hints: nil)
    img.unlockFocus()
    try? NSBitmapImageRep(data: img.tiffRepresentation!)!.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: path))
}
