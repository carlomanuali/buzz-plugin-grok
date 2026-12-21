"""Run the manifest command with a disposable HOME and a synthetic loopback server."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

root = Path(__file__).resolve().parents[1]
manifest = json.loads((root / "plugin/manifest.json").read_text())
cmd = manifest["host"]["commands"][1]
assert cmd["id"] == "gbrain-read" and cmd["args"][:3] == ["-I", "-S", "-c"]
source = "".join(cmd["args"][4:])
assert source == (root / "src/gbrain_bridge.py").read_text()
assert len(cmd["args"]) <= 16 and max(map(len,cmd["args"])) <= 1024
agent = "grok" if manifest["id"].endswith("grok") else "gemini"
seen = []
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_POST(self):
        assert self.path == "/mcp" and self.headers["Authorization"] == "Bearer fixture-only"
        rpc = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append(rpc)
        mode = rpc["params"]["arguments"].get("query")
        self.send_response(302 if mode == "redirect" else 200)
        self.send_header("Content-Type","text/event-stream" if mode == "stream" else "application/json")
        self.end_headers()
        text = "fixture-only" if mode == "echo" else "ok"
        body = json.dumps({"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text","text":text}]}})
        self.wfile.write((("data: "+body+"\n\n") if mode == "stream" else body).encode())

with tempfile.TemporaryDirectory() as home, HTTPServer(("127.0.0.1",0),Fake) as server:
    token = Path(home)/"test"/"key"
    token.parent.mkdir(parents=True)
    token.touch(mode=0o600)
    token.write_text("fixture-only")
    threading.Thread(target=server.serve_forever,daemon=True).start()
    identity = {"pubkey":"a"*64, "relay":"wss://example.test"}
    config = Path(home)/".config/buzz"/f"gbrain-{agent}.json"
    config.parent.mkdir(parents=True)
    def run(name=None,args=None,**extra):
        request = {"identity":identity}
        if name:
            request.update(name=name,arguments=args)
        request.update(extra)
        r = subprocess.run([cmd["program"], *cmd["args"]],
            env={"HOME":home,"PATH":os.environ["PATH"]},capture_output=True,timeout=5,
            input=json.dumps(request).encode())
        assert not r.stderr and not r.returncode and b"fixture-only" not in r.stdout
        return json.loads(r.stdout)
    assert run() is None
    config.touch(mode=0o600)
    settings = dict(identity, token_file=str(token), port=server.server_port)
    config.write_text(json.dumps(settings))
    assert run() is True
    for field in identity:
        wrong = dict(identity)
        wrong[field] = "other"
        assert run(identity=wrong) is None
        assert run("gbrain_search",{},identity=wrong) is None
    config.chmod(0o644)
    assert run() is None
    config.chmod(0o600)
    assert not seen
    for name in ("search","get_page"):
        args = {"source_id":"example-private", **({"query":"stream"} if name=="search" else {"slug":"test"})}
        assert run("gbrain_"+name,args)["content"][0]["text"] == "ok"
        assert seen.pop() == {"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}}
    for name in ("gbrain_put_page","gbrain_query","gbrain_search2","other_search","search"):
        assert run(name,{}) is None
    assert run("gbrain_search",{},url="other") is None
    assert not seen
    for mode in ("redirect","echo"):
        assert run("gbrain_search",{"query":mode}) is None
    assert len(seen) == 2
    token.chmod(0o644)
    assert run("gbrain_search",{}) is None and len(seen)==2
    token.chmod(0o600)
    server.shutdown()
    server.server_close()
    assert run("gbrain_search",{}) is None
print("GBrain bridge checks passed")
