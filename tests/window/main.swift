// Plays an AI app for gate.swift: a message box, a Send button, pasting.  Run by tests/test_window.py with made-up data.
import AppKit
import Carbon.HIToolbox
setvbuf(stdout, nil, _IONBF, 0)

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
app.finishLaunching()
func spin(_ s: Double) { RunLoop.main.run(until: Date().addingTimeInterval(s)) }
var bad = 0
func check(_ name: String, _ ok: Bool) { if !ok { bad += 1 }; print(ok ? "ok  " : "FAIL", name) }

let me = ProcessInfo.processInfo.processIdentifier
let mail = "anna.k@" + "firm-example.com"
let pb = NSPasteboard.general
let saved = ClipboardGuard.snapshot(pb)

let win = NSWindow(contentRect: NSRect(x: 80, y: 80, width: 400, height: 200), styleMask: [.titled], backing: .buffered, defer: false)
let box = NSTextView(frame: NSRect(x: 0, y: 60, width: 400, height: 140))
box.isRichText = false
final class Actions: NSObject { @objc func none() {} }
let actions = Actions()
let sendButton = NSButton(title: "Send message", target: actions, action: #selector(Actions.none))
sendButton.frame = NSRect(x: 280, y: 10, width: 110, height: 30)
let other = NSButton(title: "Settings", target: actions, action: #selector(Actions.none))
other.frame = NSRect(x: 10, y: 10, width: 110, height: 30)
for v in [box, sendButton, other] as [NSView] { win.contentView!.addSubview(v) }

let c = Controller(), g = Gate(c)
var sent: [String] = [], pasted: [[URL]] = [], escapes = 0, pasteWorks = true, pasteAdds = ""
g.front = { NSRunningApplication.current }
g.guarded = { $0 == me }
g.ownWindow = { c.panel.isKeyWindow }
g.told = { _ in }
func deliver(_ e: CGEvent) {
    let code = Int(e.getIntegerValueField(.keyboardEventKeycode)), cmd = e.flags.contains(.maskCommand)
    if e.type == .leftMouseDown { sent.append(box.string); box.string = ""; return }
    guard e.type == .keyDown else { return }
    if cmd, code == kVK_ANSI_A { box.selectAll(nil) }
    else if cmd, code == kVK_ANSI_V {
        let files = pb.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL] ?? []
        if !files.isEmpty { pasted.append(files) } else if pasteWorks { box.insertText((pb.string(forType: .string) ?? "") + pasteAdds, replacementRange: box.selectedRange()) }
    } else if code == kVK_Escape { escapes += 1 }
    else if code == kVK_Return { sent.append(box.string); box.string = "" }
    else if let s = NSEvent(cgEvent: e)?.characters { box.insertText(s, replacementRange: box.selectedRange()) }
}
g.post = deliver
func press(_ code: Int, _ f: CGEventFlags = []) {
    let e = CGEvent(keyboardEventSource: nil, virtualKey: CGKeyCode(code), keyDown: true)!
    e.flags = f
    if g.saw(.keyDown, e) { deliver(e) }
}
func reset(_ s: String) {
    c.panel.orderOut(nil); spin(0.1); g.drop(); c.draft = ""; c.mode.selectedSegment = 0; c.layoutMode(); win.makeKeyAndOrderFront(nil); win.makeFirstResponder(box)
    box.string = s; box.setSelectedRange(NSRange(location: (s as NSString).length, length: 0)); sent = []; pasted = []; escapes = 0; spin(0.2)
}

reset("hello there")
if case .box(_, "hello there") = Screen.focus(me) {} else { print("SKIP: this process can't read its own window"); exit(3) }
press(kVK_Return); check("Enter waits for the check", sent.isEmpty); spin(1); check("ordinary message goes through", sent == ["hello there"] && !c.panel.isVisible)

reset("write to \(mail)"); press(kVK_Return); spin(1.2)
check("private: held, the window opens with it", sent.isEmpty && c.panel.isVisible && c.top.string.contains(mail))
check("the window shows the masked text", c.bottom.string.contains("EMAIL_") && !c.bottom.string.contains(mail))
pb.clearContents(); pb.setString("my own clipboard", forType: .string)
c.send(); spin(2.5)
check("after the OK only the masked text is sent", sent.count == 1 && sent[0].contains("EMAIL_") && !sent[0].contains(mail))
check("the clipboard comes back", pb.string(forType: .string) == "my own clipboard")
check("the window is closed and empty", !c.panel.isVisible && c.draft.isEmpty)

reset("write to \(mail)"); press(kVK_Return); spin(1.2); c.panel.cancelOperation(nil); spin(0.5)
check("Esc sends nothing and keeps the text", sent.isEmpty && box.string.contains(mail) && !g.busy)

reset("write to \(mail)"); press(kVK_Return); spin(1.2)
g.ownWindow = { false }; press(kVK_Return); spin(0.5); g.ownWindow = { c.panel.isKeyWindow }
check("pressing Enter again doesn't get past it", sent.isEmpty)

pasteWorks = false; reset("write to \(mail)"); press(kVK_Return); spin(1.2); c.send(); spin(5)
check("an app that ignores the paste: nothing sent, and it says so", sent.isEmpty && c.status.stringValue.contains("nothing was sent")); pasteWorks = true

pasteAdds = " bob@" + "firm-example.com"; reset("write to \(mail)"); press(kVK_Return); spin(1.2); c.send(); spin(5)
check("private text left in the box: nothing sent", sent.isEmpty); pasteAdds = ""

reset("write to \(mail)"); press(kVK_Return); spin(1.2); box.string = "changed \(mail)"; c.send(); spin(1.5)
check("the text changed meanwhile: nothing sent", sent.isEmpty)

reset("line"); press(kVK_Return, .maskShift); check("Shift+Enter isn't held", sent.count == 1)

reset("hello"); press(kVK_Return); press(kVK_ANSI_X); spin(1)
check("keys pressed during the check follow it", sent == ["hello"] && box.string.count == 1)  // x, or the same key of another alphabet

func click(_ b: NSView) {
    let r = win.convertToScreen(b.convert(b.bounds, to: nil)), h = NSScreen.screens[0].frame.height
    let e = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: CGPoint(x: r.midX, y: h - r.midY), mouseButton: .left)!
    if g.saw(.leftMouseDown, e) { if b === sendButton { deliver(e) } else { escapes = -1 } }
    _ = g.saw(.leftMouseUp, e)
}
reset("write to \(mail)"); click(sendButton); spin(2); check("a click on Send is held", sent.isEmpty && c.panel.isVisible)
c.send(); spin(2.5); check("and sends the masked text", sent.count == 1 && sent[0].contains("EMAIL_") && !sent[0].contains(mail))
reset("write to \(mail)"); click(other); check("other buttons work at once", escapes == -1 && !g.busy)

reset("write "); pb.clearContents(); pb.setString("to \(mail)", forType: .string); press(kVK_ANSI_V, .maskCommand); spin(1)
check("pasted text is masked", box.string.contains("EMAIL_") && !box.string.contains(mail)); spin(1.5)
check("and the copied text comes back", pb.string(forType: .string) == "to \(mail)")
reset(""); pb.clearContents(); let i = NSPasteboardItem(); i.setString("our page", forType: .string); i.setString("<a href='mailto:\(mail)'>our page</a>", forType: .html); pb.writeObjects([i])
var rich: String? = "?"; g.post = { e in if e.type == .keyDown { rich = pb.string(forType: .html) }; deliver(e) }
press(kVK_ANSI_V, .maskCommand); spin(1.2); check("an address hidden in a copied link isn't pasted", box.string == "our page" && rich == nil); g.post = deliver

let folder = FileManager.default.temporaryDirectory.appendingPathComponent("mg-\(me)")
try! FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
let file = folder.appendingPathComponent("list.txt"), pic = folder.appendingPathComponent("photo.png")
try! "Mail: \(mail)\n".write(to: file, atomically: true, encoding: .utf8); try! Data([0x89, 0x50]).write(to: pic)
var shown = "", answer = 0
g.dialog = { t, i, b, _ in shown = t + "|" + i + "|" + b.joined(separator: ";"); return answer }
func pasteFiles(_ f: [URL]) { reset(""); pb.clearContents(); pb.writeObjects(f as [NSURL]); press(kVK_ANSI_V, .maskCommand); spin(2.5) }
pasteFiles([file]); let got = pasted.first?.first
check("a pasted file becomes a masked copy", got != nil && got != file && (try? String(contentsOf: got!, encoding: .utf8))?.contains(mail) == false)
check("the original didn't change", try! String(contentsOf: file, encoding: .utf8).contains(mail))
check("it says what was hidden", shown.contains("list.txt: 1 private value hidden"))
answer = 1; pasteFiles([file]); check("Cancel attaches nothing", pasted.isEmpty && !g.busy)
answer = 0; pasteFiles([pic]); check("a picture isn't attached by itself", pasted.isEmpty && shown.contains("pictures can't be checked"))
answer = 1; pasteFiles([pic]); check("unless the user says so", pasted == [[pic]])
answer = 0; pasteFiles([file, pic]); check("of two files only the masked one goes", pasted.first?.count == 1 && pasted[0][0].lastPathComponent.contains("masked"))

let conf = Engine.home.appendingPathComponent("window.json"), good = try! Data(contentsOf: conf)
try! Data("{}".utf8).write(to: conf)
reset("hello"); press(kVK_Return); spin(1); check("maskguard broken: even an ordinary message waits", sent.isEmpty && c.status.stringValue.contains("nothing was sent"))
reset(""); pb.clearContents(); pb.setString("to \(mail)", forType: .string); press(kVK_ANSI_V, .maskCommand); spin(1); check("and nothing is pasted", box.string.isEmpty)
pasteFiles([file]); check("and no file is attached", pasted.isEmpty)
try! good.write(to: conf)
reset("hello"); win.orderOut(nil); spin(0.2); press(kVK_Return); spin(6); check("no message box to be found: nothing sent", sent.isEmpty)

for (s, code) in [("/epitaxy/x", true), ("/code", true), ("/chat/1", false), ("/new", false), ("/codebase", false), ("/cowork/1", false)] {
    check("page \(s)", Screen.matches(Screen.codeTab, s) == code)
}
for s in ["Send message", "Отправить сообщение", "send-button"] { check("Send: \(s)", Screen.matches(Screen.send, s)) }
for s in ["Stop response", "Resend code settings", "Share", "Sender list"] { check("not Send: \(s)", !Screen.matches(Screen.send, s)) }
for s in ["Add files or photos", "Attach", "Upload a file", "Добавить файлы или фото", "Прикрепить"] { check("Attach: \(s)", Screen.matches(Screen.attach, s)) }
for s in ["Add to project", "New chat", "Добавить в проект"] { check("not Attach: \(s)", !Screen.matches(Screen.attach, s)) }

testReveal()
testFiles(file, pic)

try? FileManager.default.removeItem(at: folder)
pb.clearContents(); pb.writeObjects(saved)
print("failed:", bad)
exit(bad == 0 ? 0 : 1)
