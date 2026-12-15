"""maskguard's right-click actions on macOS (standard library only; Python 3.9+).

Four Quick Actions in ~/Library/Services, made by `maskguard-helper install-menu`:

  selected text, any app:  "Mask with maskguard"              replaces the selection and copies the result
                           "Show real values with maskguard"  shows Claude's reply with the real values
  files, Finder:           "Mask file with maskguard"         makes a masked copy next to the file
                           "Restore file with maskguard"      puts real values back into a file from Claude

Apps built with web technology, the Claude app among them, don't show Services in their right-click menu, so
the two text actions also have shortcuts (⌘⇧H hides, ⌘⇧U shows), and `maskguard.app` in ~/Applications
works on the clipboard: copy, open it, paste.

Each runs `python -m maskguard.menu <action>` on this computer. Text arrives on stdin, never on a command
line. If masking fails, an alert says so and no text is returned, so unmasked text never looks masked.
"""
from __future__ import annotations

import importlib.util
import json
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from . import filemask as fm

ROOT = Path(__file__).resolve().parents[2]
SERVICES = Path(os.environ.get("MASKGUARD_SERVICES_DIR", "~/Library/Services")).expanduser()
APPS = Path(os.environ.get("MASKGUARD_APPS_DIR", "~/Applications")).expanduser()
QUIET = "MASKGUARD_NO_UI"  # tests: no dialogs, no clipboard

ACTIONS = {  # action -> (menu name, "text" | "file", gives text back)
    "mask-text": ("Mask with maskguard", "text", True),
    "reveal-text": ("Show real values with maskguard", "text", False),
    "mask-file": ("Mask file with maskguard", "file", False),
    "restore-file": ("Restore file with maskguard", "file", False),
}
SHORTCUTS = {"mask-text": "H", "reveal-text": "U"}  # a capital letter means Command+Shift

DIALOG_JS = r"""
ObjC.import('AppKit');
function run() {
  const raw = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
  const m = JSON.parse(ObjC.unwrap($.NSString.alloc.initWithDataEncoding(raw, $.NSUTF8StringEncoding)));
  const app = Application.currentApplication();
  app.includeStandardAdditions = true;
  app.activate();
  const opts = {withTitle: 'maskguard', buttons: m.copy ? (m.other ? [m.other] : []).concat(['Copy', 'Close']) : ['OK'],
                defaultButton: m.copy ? 'Close' : 'OK'};
  if (m.caution) opts.withIcon = 'caution';
  const r = app.displayDialog(m.text, opts);
  if (m.copy && r.buttonReturned === 'Copy') {
    const pb = $.NSPasteboard.generalPasteboard;
    pb.clearContents;
    pb.setStringForType($(m.copy), $.NSPasteboardTypeString);
  }
  return r.buttonReturned;
}
"""


def _js(script: str, stdin: str = "", *args: str) -> str:
    if os.environ.get(QUIET):
        return ""
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", script, *args], input=stdin.encode(),
                       capture_output=True)
    return r.stdout.decode("utf-8", "replace").strip()


def dialog(text: str, copy: str | None = None, caution: bool = False, other: str | None = None) -> str:
    """Returns the pressed button's name."""
    return _js(DIALOG_JS, json.dumps({"text": text, "copy": copy, "caution": caution, "other": other}))


def notify(text: str) -> None:  # counts only, never values
    _js("function run(a){const p=Application.currentApplication();p.includeStandardAdditions=true;"
        "p.displayNotification(a[0],{withTitle:'maskguard'})}", "", text)


def guard():
    spec = importlib.util.spec_from_file_location("maskguard_guard", ROOT / "hooks" / "guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _why(e: Exception) -> str:
    return str(e) if isinstance(e, fm.FileMaskError) else "the local maskguard process didn't answer"


def mask_text() -> int:
    text = sys.stdin.buffer.read().decode("utf-8", "strict")
    g = guard()
    masked, _ = fm.mask_text(text, g.call)
    new = set(fm.PH_RE.findall(masked)) - set(fm.PH_RE.findall(text))
    copied = False if os.environ.get(QUIET) else g.copy_to_clipboard(masked)
    sys.stdout.buffer.write(masked.encode("utf-8"))
    sys.stdout.buffer.flush()
    tail = " Also copied: ⌘V pastes it." if copied else ""
    notify(f"{len(new)} private value{'s' if len(new) != 1 else ''} hidden.{tail}" if new
           else f"Nothing private found. Check it yourself before you send it.{tail}")
    return 0


def clipboard() -> int:
    """maskguard.app: copied text without placeholders is masked in place; a reply with them is shown."""
    if os.environ.get(QUIET):
        text = sys.stdin.buffer.read().decode("utf-8")
    else:
        text = subprocess.run(["pbpaste"], capture_output=True, env={**os.environ, "LC_ALL": "en_US.UTF-8"}
                              ).stdout.decode("utf-8", "strict")
    if not text.strip():
        dialog("There's no text on the clipboard. Select some text, press ⌘C, then open maskguard.")
        return 0
    g = guard()
    masked, _ = fm.mask_text(text, g.call)
    old = set(fm.PH_RE.findall(text))
    new = set(fm.PH_RE.findall(masked)) - old
    if old and reveal(text, "Mask instead" if new else None) != "Mask instead":
        return 0
    if not new:
        dialog("Nothing private was found in the copied text. Check it yourself before you send it.")
        return 0
    if os.environ.get(QUIET):
        sys.stdout.buffer.write(masked.encode("utf-8"))
    elif not g.copy_to_clipboard(masked):
        raise fm.FileMaskError("the masked text couldn't be put on the clipboard")
    short = masked if len(masked) <= 1500 else masked[:1500] + "…"
    dialog(f"{len(new)} private value{'s' if len(new) != 1 else ''} hidden. Press ⌘V to paste this:\n\n{short}")
    return 0


def reveal_text() -> int:
    reveal(sys.stdin.buffer.read().decode("utf-8", "strict"))
    return 0


def reveal(text: str, other: str | None = None) -> str:
    phs = sorted(set(fm.PH_RE.findall(text)))
    if not phs:
        return dialog("There are no placeholders such as <<EMAIL_1001>> in the selected text.")
    g = guard()
    values = {}
    for session in (fm.CHAT_SESSION, fm.FILES_SESSION):
        left = [p for p in phs if p not in values]
        got = g.call({"op": "unmask_obj", "session": session, "obj": left})["obj"] if left else []
        values.update({p: v for p, v in zip(left, got) if v != p})
    real, unknown = fm.PH_RE.sub(lambda m: values.get(m.group(), m.group()), text), [p for p in phs if p not in values]
    note = (f"\n\n{len(unknown)} placeholder(s) are unknown here: made by the mask pad or a Code session, "
            "or deleted." if unknown else "")
    short = real if len(real) <= 1500 else real[:1500] + "…\n\n(Press Copy for the full text.)"
    if os.environ.get(QUIET):
        sys.stdout.buffer.write(real.encode("utf-8"))
    return dialog(short + note, copy=real, other=other)


def files(action: str, paths: list) -> int:
    g, lines, made, failed = guard(), [], [], False
    for p in paths:
        name = Path(p).name
        try:
            if action == "mask-file":
                r = fm.mask_file(p, g.call)
                lines.append(f"✓ {r['path'].name}: {r['count']} private value(s) hidden")
            else:
                r = fm.restore_file(p, g.call)
                lines.append(f"✓ {r['path'].name}: {r['count']} real value(s) put back"
                             + (f", {r['unknown']} unknown left as they were" if r["unknown"] else ""))
            lines += [f"   Note: {n}" for n in r["notes"]]
            made.append(r["path"])
        except Exception as e:
            failed = True
            lines.append(f"✗ {name}: {_why(e)}. No copy was made.")
    if made and not os.environ.get(QUIET):
        subprocess.run(["open", "-R", str(made[-1])], capture_output=True)
    if action == "mask-file" and made:
        lines += ["", "Look it over before you attach it: names in free text are easy to miss."]
    if os.environ.get(QUIET):
        print("\n".join(lines))
    dialog("\n".join(lines), caution=failed)
    return 1 if failed else 0


# ---------------------------------------------------------------------------
# installing
# ---------------------------------------------------------------------------
def command(action: str, root: Path, home: Path) -> str:
    q = shlex.quote
    files = ACTIONS.get(action, ("", "", False))[1] == "file"
    return (f"export LC_ALL=en_US.UTF-8 PYTHONPATH={q(str(root / 'src'))} MASKGUARD_HOME={q(str(home))}\n"
            f"exec {q(sys.executable)} -m maskguard.menu {action}" + (' "$@"' if files else ""))


def workflow(action: str, root: Path, home: Path) -> tuple[dict, dict]:
    name, kind, returns = ACTIONS[action]
    # icon and background colour: what Automator writes for a Quick Action
    service = {"NSMenuItem": {"default": name}, "NSMessage": "runWorkflowAsService",
               "NSIconName": "NSActionTemplate", "NSBackgroundColorName": "background"}
    if action in SHORTCUTS:
        service["NSKeyEquivalent"] = {"default": SHORTCUTS[action]}
    if kind == "text":
        service["NSSendTypes"] = ["public.utf8-plain-text"]
        if returns:
            service["NSReturnTypes"] = ["public.utf8-plain-text"]
    else:
        service["NSSendFileTypes"] = ["public.item"]
        service["NSRequiredContext"] = {"NSApplicationIdentifier": "com.apple.finder"}
    in_type = "com.apple.Automator." + ("text" if kind == "text" else "fileSystemObject")
    out_type = "com.apple.Automator." + ("text" if returns else "nothing")
    types = {"Container": "List", "Types": ["com.apple.cocoa.string"]}
    act = {
        "AMAccepts": {**types, "Optional": True}, "AMProvides": types,
        "AMActionVersion": "2.0.3", "AMApplication": ["Automator"],
        "AMParameterProperties": {k: {} for k in
                                  ("COMMAND_STRING", "CheckedForUserDefaultShell", "inputMethod", "shell", "source")},
        "ActionBundlePath": "/System/Library/Automator/Run Shell Script.action",
        "ActionName": "Run Shell Script",
        "ActionParameters": {"COMMAND_STRING": command(action, root, home), "CheckedForUserDefaultShell": True,
                             "inputMethod": 0 if kind == "text" else 1, "shell": "/bin/sh", "source": ""},
        "BundleIdentifier": "com.apple.RunShellScript", "CFBundleVersion": "2.0.3",
        "CanShowSelectedItemsWhenRun": False, "CanShowWhenRun": True, "Category": ["AMCategoryUtilities"],
        "Class Name": "RunShellScriptAction", "InputUUID": str(uuid.uuid4()).upper(),
        "OutputUUID": str(uuid.uuid4()).upper(), "UUID": str(uuid.uuid4()).upper(),
        "UnlocalizedApplications": ["Automator"], "isViewVisible": 1,
    }
    doc = {
        "AMApplicationBuild": "534", "AMApplicationVersion": "2.10", "AMDocumentVersion": "2",
        "actions": [{"action": act, "isViewVisible": 1}], "connectors": {},
        "workflowMetaData": {
            "inputTypeIdentifier": in_type, "outputTypeIdentifier": out_type, "presentationMode": 11,
            "processesInput": False, "serviceInputTypeIdentifier": in_type,
            "serviceOutputTypeIdentifier": out_type, "serviceProcessesInput": False,
            "useAutomaticInputType": False, "systemImageName": "NSActionTemplate", "workflowTypeIdentifier": "com.apple.Automator.servicesMenu",
            **({"serviceApplicationBundleID": "com.apple.finder"} if kind == "file" else {}),
        },
    }
    return {"NSServices": [service]}, doc


def install(root: Path, home: Path) -> list:
    SERVICES.mkdir(parents=True, exist_ok=True)
    made = []
    for action, (name, _, _) in ACTIONS.items():
        bundle = SERVICES / f"{name}.workflow"
        (bundle / "Contents").mkdir(parents=True, exist_ok=True)
        info, doc = workflow(action, root, home)
        (bundle / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        (bundle / "Contents/document.wflow").write_bytes(plistlib.dumps(doc))
        made.append(bundle)
    install_clipboard_app(root, home)
    if not os.environ.get(QUIET):
        subprocess.run(["/System/Library/CoreServices/pbs", "-update"], capture_output=True, timeout=30)
    return made


def install_clipboard_app(root: Path, home: Path) -> Path:
    APPS.mkdir(parents=True, exist_ok=True)
    app = APPS / "maskguard.app"
    shutil.rmtree(app, ignore_errors=True)
    # An AppleScript string needs only \\ and " escaped
    cmd = command("clipboard", root, home).replace("\\", "\\\\").replace('"', '\\"')
    r = subprocess.run(["osacompile", "-o", str(app), "-e", f'do shell script "{cmd}"'], capture_output=True)
    if r.returncode:
        raise OSError(1, "couldn't make maskguard.app")
    return app


def uninstall() -> None:
    shutil.rmtree(APPS / "maskguard.app", ignore_errors=True)
    for name, _, _ in ACTIONS.values():
        shutil.rmtree(SERVICES / f"{name}.workflow", ignore_errors=True)


def main(argv: list) -> int:
    action = argv[0] if argv else ""
    if action not in ACTIONS and action != "clipboard":
        print("usage: python -m maskguard.menu " + " | ".join([*ACTIONS, "clipboard"]), file=sys.stderr)
        return 2
    try:
        if action == "mask-text":
            return mask_text()
        if action == "clipboard":
            return clipboard()
        if action == "reveal-text":
            return reveal_text()
        return files(action, argv[1:])
    except Exception as e:
        dialog(("NOT masked: nothing was changed. " if action in ("mask-text", "clipboard") else "That didn't work: ")
               + _why(e) + ".", caution=True)
        print(f"maskguard: {type(e).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
