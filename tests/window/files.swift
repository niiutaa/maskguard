// The third part of main.swift: every way a file gets into the AI app.
import AppKit
import Carbon.HIToolbox

func testFiles(_ file: URL, _ pic: URL) {
    var asked: [String] = [], answers: [Int] = []
    g.dialog = { t, i, b, _ in asked.append(t + "|" + i); return answers.isEmpty ? 0 : answers.removeFirst() }
    func again() { reset(""); asked = []; answers = []; g.known = [] }

    // the app opens the system's "choose a file" window, by whatever button
    again()
    var chosen = 0
    g.choose = { chosen += 1; return [file] }
    g.watching = { true }
    let panel = NSOpenPanel()
    g.post = { e in if e.type == .keyDown, e.getIntegerValueField(.keyboardEventKeycode) == kVK_Escape { panel.cancel(nil) }; deliver(e) }
    panel.begin { _ in }
    spin(1)
    g.lookForPicker(); spin(5)
    check("the app's file window is closed and maskguard asks instead", !panel.isVisible && chosen == 1)
    check("and a masked copy is attached", pasted.first?.first?.lastPathComponent.contains("(masked") == true)

    again(); chosen = 0
    let save = NSSavePanel(); save.begin { _ in }; spin(1); g.lookForPicker(); spin(1)
    check("a window for saving stays", save.isVisible && chosen == 0); save.cancel(nil); spin(0.3)

    again(); g.choose = { [file.deletingLastPathComponent()] }; answers = [1]
    g.chooseFiles(me); spin(1)
    check("a folder: the user decides", asked.first?.contains("Folders") == true && pasted.isEmpty && g.freePass > Date())
    let own = NSOpenPanel(); own.begin { _ in }; spin(1); g.lookForPicker(); spin(1)
    check("then the app's own window may stay once", own.isVisible); own.cancel(nil); spin(0.5); g.lookForPicker(); spin(0.5)
    check("and only once", g.freePass < Date() && !g.passing)
    g.watching = { false }; g.post = deliver

    // dropping
    again()
    let h = NSScreen.screens[0].frame.height, spot = CGPoint(x: win.frame.midX, y: h - win.frame.midY), start = CGPoint(x: 5, y: h - 5)
    func mouse(_ t: CGEventType, _ p: CGPoint) -> CGEvent { CGEvent(mouseEventSource: nil, mouseType: t, mouseCursorPosition: p, mouseButton: .left)! }
    func drag(_ urls: [URL], moves: Bool) -> CGPoint? {
        win.orderFrontRegardless(); spin(0.2)
        _ = g.saw(.leftMouseDown, mouse(.leftMouseDown, start))
        let pb = NSPasteboard(name: .drag); pb.clearContents(); pb.writeObjects(urls as [NSURL])
        var landed: CGPoint?
        g.post = { e in if e.type == .leftMouseUp { landed = e.location }; deliver(e) }
        if moves { _ = g.saw(.leftMouseDragged, mouse(.leftMouseDragged, spot)); spin(1) }
        let up = mouse(.leftMouseUp, spot)
        if g.saw(.leftMouseUp, up) { landed = up.location }
        spin(4)
        g.post = deliver
        return landed
    }
    for moves in [true, false] {
        again()
        let landed = drag([file], moves: moves)
        check("a dropped file doesn't land on the app (\(moves ? "slow" : "fast"))", landed != nil && landed != spot)
        check("a masked copy goes instead (\(moves ? "slow" : "fast"))", pasted.count == 1 && pasted[0][0].lastPathComponent.contains("(masked"))
    }

    // a file that got in some other way
    let w = NSWindow(contentRect: NSRect(x: 100, y: 100, width: 500, height: 500), styleMask: [.titled], backing: .buffered, defer: false)
    let group = NSBox(frame: NSRect(x: 20, y: 20, width: 460, height: 150)); group.title = ""
    let message = NSTextView(frame: NSRect(x: 10, y: 10, width: 420, height: 60)); message.isRichText = false
    let chip = NSTextField(labelWithString: ""); chip.frame = NSRect(x: 10, y: 90, width: 250, height: 20)
    let x = NSButton(title: "Remove", target: nil, action: nil); x.frame = NSRect(x: 280, y: 86, width: 90, height: 26)
    for v in [message, chip, x] as [NSView] { group.contentView!.addSubview(v) }
    w.contentView!.addSubview(group)
    func send(_ name: String, _ text: String, button: Bool = true) -> Bool {
        sent = []; asked = []; g.drop(); chip.stringValue = name; x.isHidden = !button; message.string = text
        w.makeKeyAndOrderFront(nil); w.makeFirstResponder(message); spin(0.4)
        var gone = false
        g.post = { e in if e.type == .keyDown, e.getIntegerValueField(.keyboardEventKeycode) == kVK_Return { gone = true } }
        press(kVK_Return); spin(2)
        g.post = deliver
        return gone
    }
    answers = []
    check("an unchecked file holds the message", !send("customers.docx", "Please sum this up") && asked.first?.contains("customers.docx") == true)
    check("also without any text", !send("customers.docx", ""))
    check("also when only its Remove button is known", !send("customers", "Please sum this up") && asked.count == 1)
    answers = [1]; check("the user can still send it", send("customers.docx", "Please sum this up"))
    spin(2.2); check("but is asked again next time", !send("customers.docx", "And this"))
    check("a masked copy goes through", send("customers (masked).docx", "Please sum this up") && asked.isEmpty)
    check("no file: goes through", send("", "Look at report.docx on my desk", button: false) && asked.isEmpty)
    w.orderOut(nil)
}
