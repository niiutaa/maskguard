"""End-to-end check of the connector edition with the real Claude Code CLI, entirely on this computer.

Claude Code is pointed at a fake Anthropic API on 127.0.0.1 that plays a scripted "model" and records
every request it receives, so we can prove what the model would have seen. Nothing leaves the machine,
and no Claude login is used (a throwaway config folder and a dummy API key).

    .venv/bin/python tests/e2e_connector.py [path/to/claude]

The script reads notes.txt (fake personal data), writes a file using a placeholder, tries to call the
helper's own tool, and answers with a placeholder. It then checks:
  * no request to the "model" contains the fake email or card number;
  * the file Claude wrote contains the real email (placeholder restored before the tool ran);
  * Claude's own call to the helper tool was refused;
  * a prompt containing private data never reaches the "model";
  * with the helper stopped, nothing reaches the "model" (fails closed).
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EMAIL, CARD = "jane.doe@example.com", "4111 1111 1111 1111"
SELF_TOOL = "mcp__plugin_maskguard_helper__reveal_reply"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeAPI(BaseHTTPRequestHandler):
    log: list = []
    work: Path = Path(".")

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._json({"data": [], "has_more": False})

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("content-length") or 0)).decode("utf-8", "replace")
        FakeAPI.log.append({"path": self.path, "body": raw})
        if "count_tokens" in self.path:
            return self._json({"input_tokens": 10})
        try:
            body = json.loads(raw)
        except ValueError:
            return self._json({"type": "error", "error": {"type": "invalid_request_error", "message": "bad"}}, 400)
        blocks = self.plan(body)
        if body.get("stream"):
            self.stream(body, blocks)
        else:
            self._json(self.message(body, blocks))

    def plan(self, body):
        tool_names = {t.get("name") for t in body.get("tools") or []}
        if "Read" not in tool_names:  # a side request (title, summary…)
            return [{"type": "text", "text": "ok"}]
        results = [b for m in body["messages"] if m["role"] == "user" and isinstance(m["content"], list)
                   for b in m["content"] if b.get("type") == "tool_result"]
        step = len(results)
        if "PDFTEST" in json.dumps(body["messages"]):
            return ([{"type": "tool_use", "id": "toolu_pdf", "name": "Read",
                      "input": {"file_path": str(self.work / "invoice.pdf")}}] if step == 0
                    else [{"type": "text", "text": "Read it."}])
        if step == 0:
            return [{"type": "tool_use", "id": "toolu_1", "name": "Read",
                     "input": {"file_path": str(self.work / "notes.txt")}}]
        if step == 1:
            return [{"type": "tool_use", "id": "toolu_2", "name": "Write",
                     "input": {"file_path": str(self.work / "out.txt"), "content": "contact: <<EMAIL_1>>\n"}}]
        if step == 2 and SELF_TOOL not in tool_names:  # MCP tools are deferred: load it like Claude would
            return [{"type": "tool_use", "id": "toolu_3", "name": "ToolSearch",
                     "input": {"query": f"select:{SELF_TOOL}"}}]
        if step in (2, 3) and not any(r.get("tool_use_id") == "toolu_4" for r in results):
            return [{"type": "tool_use", "id": "toolu_4", "name": SELF_TOOL,
                     "input": {"session_id": "x", "delta": "<<EMAIL_1>> <<CREDIT_CARD_1>>"}}]
        return [{"type": "text", "text": "Done. I wrote to <<EMAIL_1>>."}]

    @staticmethod
    def message(body, blocks):
        stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
        return {"id": "msg_fake", "type": "message", "role": "assistant", "model": body.get("model", "x"),
                "content": blocks, "stop_reason": stop, "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 10}}

    def stream(self, body, blocks):
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()

        def ev(name, data):
            self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())

        msg = self.message(body, [])
        ev("message_start", {"type": "message_start", "message": {**msg, "stop_reason": None}})
        for i, b in enumerate(blocks):
            if b["type"] == "text":
                ev("content_block_start", {"type": "content_block_start", "index": i,
                                           "content_block": {"type": "text", "text": ""}})
                ev("content_block_delta", {"type": "content_block_delta", "index": i,
                                           "delta": {"type": "text_delta", "text": b["text"]}})
            else:
                ev("content_block_start", {"type": "content_block_start", "index": i,
                                           "content_block": {**b, "input": {}}})
                ev("content_block_delta", {"type": "content_block_delta", "index": i,
                                           "delta": {"type": "input_json_delta",
                                                     "partial_json": json.dumps(b["input"])}})
            ev("content_block_stop", {"type": "content_block_stop", "index": i})
        stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
        ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                             "usage": {"output_tokens": 10}})
        ev("message_stop", {"type": "message_stop"})
        self.wfile.flush()


def main() -> int:
    claude = sys.argv[1] if len(sys.argv) > 1 else shutil.which("claude") or str(Path("~/.local/bin/claude").expanduser())
    tmp = Path(tempfile.mkdtemp(prefix="mg-e2e-"))
    home, work, cfg, plug = tmp / "mg", tmp / "work", tmp / "claude-config", tmp / "plugin"
    for d in (home, work, cfg):
        d.mkdir()
    (home / "config.toml").write_text("copy_masked_prompt = false\n[vault]\nkeychain = false\n")
    (work / "notes.txt").write_text(f"Customer email {EMAIL}, card {CARD}\n")

    # the helper
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
    env.update(MASKGUARD_HOME=str(home), PYTHONPATH=str(REPO / "src"))
    hport = free_port()
    subprocess.run([sys.executable, "-m", "maskguard.helper", "setup", "--no-login-item", "--no-menu", "--port", str(hport)],
                   env=env, check=True, capture_output=True)
    key = json.loads((home / "helper.json").read_text())["key"]
    helper = subprocess.Popen([sys.executable, "-m", "maskguard.helper", "serve"], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # the plugin, with the two options filled in (what the user types into the plugin's options)
    subprocess.run([sys.executable, str(REPO / "tools/build_connector_edition.py")], check=True, capture_output=True)
    shutil.copytree(REPO / "connector-edition", plug)
    mf = plug / ".claude-plugin/plugin.json"
    text = mf.read_text().replace("${user_config.helper_url}", f"http://127.0.0.1:{hport}/mcp") \
                         .replace("${user_config.helper_key}", key)
    m = json.loads(text)
    m.pop("userConfig")
    mf.write_text(json.dumps(m, indent=2))

    # the fake model
    FakeAPI.work = work
    aport = free_port()
    api = ThreadingHTTPServer(("127.0.0.1", aport), FakeAPI)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    time.sleep(0.5)

    cenv = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE"))}
    cenv.update(CLAUDE_CONFIG_DIR=str(cfg), ANTHROPIC_BASE_URL=f"http://127.0.0.1:{aport}",
                ANTHROPIC_API_KEY="sk-ant-fake-local-test", DISABLE_TELEMETRY="1",
                CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")

    def run(prompt):
        r = subprocess.run([claude, "-p", "--plugin-dir", str(plug), "--model", "claude-sonnet-5-5",
                            "--output-format", "stream-json", "--verbose",
                            "--allowedTools", f"Read,Write,ToolSearch,{SELF_TOOL}", "--", prompt],
                           cwd=work, env=cenv, capture_output=True, text=True, timeout=300)
        return r.stdout + r.stderr

    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))

    try:
        out1 = run("Please follow the plan: read notes, write the file.")
        (tmp / "run1.log").write_text(out1)
        main_reqs = [x for x in FakeAPI.log if '"Read"' in x["body"]]
        everything = "\n".join(x["body"] for x in FakeAPI.log)
        check("the model was asked at least 3 times (Read, Write, self-call)", len(main_reqs) >= 3, str(len(main_reqs)))
        check("no request to the model contains the email", EMAIL not in everything)
        check("no request to the model contains the card number",
              CARD not in everything and CARD.replace(" ", "") not in everything)
        check("the model saw placeholders", "<<EMAIL_1>>" in everything and "<<CREDIT_CARD_1>>" in everything)
        out_txt = (work / "out.txt").read_text() if (work / "out.txt").exists() else ""
        check("the written file has the real email", EMAIL in out_txt, repr(out_txt))
        last = main_reqs[-1]["body"] if main_reqs else ""
        self_result = [x for x in FakeAPI.log if '"toolu_4"' in x["body"] and '"tool_result"' in x["body"]]
        check("Claude's own call to the helper tool was made and refused",
              bool(self_result) and "only for its hooks" in self_result[-1]["body"], "no refusal found")

        n_before = len(FakeAPI.log)
        out2 = run(f"Say hi to {EMAIL}")
        (tmp / "run2.log").write_text(out2)
        later = "\n".join(x["body"] for x in FakeAPI.log[n_before:])
        check("a prompt with private data never reaches the model", EMAIL not in later)
        check("…and the user is shown the masked copy", "<<EMAIL_1>>" in out2)

        n_before = len(FakeAPI.log)
        out = run("Summarise @notes.txt please")
        later = "\n".join(x["body"] for x in FakeAPI.log[n_before:])
        check("a file attached with @ is stopped before its content is sent",
              EMAIL not in later and "Summarise notes.txt please" in out)

        if sys.platform == "darwin":
            (work / "invoice.pdf").write_bytes(
                subprocess.run(["cupsfilter", str(work / "notes.txt")], capture_output=True).stdout)
            n_before = len(FakeAPI.log)
            out = run("PDFTEST: read the invoice")
            (tmp / "run-pdf.log").write_text(out)
            later = "\n".join(x["body"] for x in FakeAPI.log[n_before:])
            check("a PDF reaches the model as masked text",
                  EMAIL not in later and "4111" not in later and "JVBERi" not in later
                  and "maskguard: the text of invoice.pdf" in later and "<<EMAIL_1>>" in later)

        helper.terminate()
        helper.wait(10)
        n_before = len(FakeAPI.log)
        out3 = run("What is a closure?")
        (tmp / "run3.log").write_text(out3)
        check("with the helper stopped, even a clean prompt is blocked",
              not any('"Read"' in x["body"] for x in FakeAPI.log[n_before:]) and "onFailure" in out3)
    finally:
        helper.terminate()
        api.shutdown()
        sys.path.insert(0, str(REPO / "src"))
        from maskguard import inapp
        import signal
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
                c.settimeout(2)
                c.connect(str(inapp.socket_path(home)))
                c.sendall(b'{"op":"ping"}\n')
                os.kill(json.loads(c.recv(4096))["pid"], signal.SIGTERM)
        except (OSError, ValueError, KeyError):
            pass
    print(f"\nlogs: {tmp}")
    print("ALL PASSED" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
