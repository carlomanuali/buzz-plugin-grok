"""One host invocation, one read. No proxy, redirects, model-supplied URL, or credential arguments."""
import http.client
import json
import os
import stat
import sys
from pathlib import Path

CONFIG = Path.home() / ".config/buzz/gbrain-grok.json"
TOOLS = {"gbrain_search": "search", "gbrain_get_page": "get_page"}
LIMIT = 1000000


def private_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                or stat.S_IMODE(st.st_mode) != 0o600 or st.st_size > 8192):
            raise ValueError()
        data = stream.read(8193)
    if len(data) > 8192:
        raise ValueError()
    return data


def credential(path):
    value = private_file(path).strip()
    if not value or len(value) > 8192 or not all(33 <= c <= 126 for c in value):
        raise ValueError()
    return value.decode("ascii")


def call(request):
    config = json.loads(private_file(CONFIG))
    identity = request["identity"]
    if (identity != {"pubkey": config["pubkey"], "relay": config["relay"]}
            or not identity["pubkey"] or not identity["relay"]):
        raise ValueError()
    port = config["port"]
    path = Path(config["token_file"])
    if type(port) is not int or not 1 <= port <= 65535 or not path.is_absolute():
        raise ValueError()
    if set(request) == {"identity"}:
        credential(path)
        return "true"
    if set(request) != {"identity", "name", "arguments"}:
        raise ValueError()
    name = TOOLS[request["name"]]
    args = request["arguments"]
    if not isinstance(args, dict):
        raise ValueError()
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": args}}, allow_nan=False)
    token = credential(path)
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3.5)
    try:
        connection.request("POST", "/mcp", body, {
            "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
            "Authorization": "Bearer " + token})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError()
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError()
        if response.getheader("Content-Type", "").startswith("text/event-stream"):
            lines = [line[5:].strip() for line in raw.splitlines() if line.startswith(b"data:")]
            if len(lines) != 1:
                raise ValueError()
            raw = lines[0]
        reply = json.loads(raw)
        if reply.get("jsonrpc") != "2.0" or reply.get("id") != 1 or "error" in reply:
            raise ValueError()
        result = reply["result"]
        if not isinstance(result.get("content"), list):
            raise ValueError()
        output = json.dumps({"content": result["content"], "isError": bool(result.get("isError"))},
                            ensure_ascii=False, allow_nan=False)
        if token in output or token in str(result["content"]) or len(output.encode()) > LIMIT:
            raise ValueError()
        return output
    finally:
        connection.close()


if __name__ == "__main__":
    try:
        print(call(json.loads(sys.stdin.buffer.read(65537))))
    except Exception:
        print("null")
