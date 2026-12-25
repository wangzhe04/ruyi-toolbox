import json, subprocess, sys, time, threading, queue
class Client:
    def __init__(self, cmd, env=None):
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env); self.n = 0; self.got = {}; threading.Thread(target=self.listen, daemon=True).start()
        self.req("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
    def listen(self):
        for l in self.p.stdout: m = json.loads(l); self.got[m.get("id")] = m
    def req(self, method, params, t=60):
        self.n += 1; k = self.n; self.p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": k, "method": method, "params": params}) + "\n").encode()); self.p.stdin.flush(); e = time.time() + t
        while k not in self.got and time.time() < e: time.sleep(.01)
        return self.got[k]
    def tool(self, name, **a): return json.loads(self.req("tools/call", {"name": name, "arguments": a})["result"]["content"][0]["text"])
if __name__ == "__main__":
    c = Client([sys.executable, "-m", "ruyi_audio_notes"]); t = time.time(); r = c.tool("notes_transcribe", path=sys.argv[1]); print(round(time.time() - t, 2), r)
    while r.get("state") in ("queued", "running"):
        time.sleep(1); r = c.tool("notes_status", id=r["id"]); print(round(time.time() - t, 1), {k: v for k, v in r.items() if k not in ("rlink", "files", "hint")})
    print(json.dumps(r, ensure_ascii=False)[:2500]); print(c.tool("notes_read", id=r["id"]))
