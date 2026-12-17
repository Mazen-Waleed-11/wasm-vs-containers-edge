#!/usr/bin/env python3
"""
WVC serving tier: one HTTP endpoint per function, served by the Auto Scaling group behind the ALB.

Every request starts a BRAND-NEW Wasmtime sandbox from the AOT-compiled .cwasm (the "proposed" mode of the study),
so each request gets per-request isolation, which our cold-start results show is cheap with Wasm (≈6 ms).

  GET /              small HTML page: which instance and Availability Zone answered (shows load balancing)
  GET /health        ALB health check
  GET /fn/<name>     run one function -> JSON {fn, runtime, instance_id, az, e2e_ms, exec_ms, startup_ms, checksum}
Standard library only. Port 8080 (reachable only from the load balancer's security group).
"""
import json, os, socket, subprocess, time, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

ROOT = "/opt/wvc"
WASMTIME = "/usr/local/bin/wasmtime"
FNS = ["float_operation", "matmul", "json_serdes", "dynamic_html", "thumbnailer", "compression", "pagerank"]


def imds(path):
    try:
        tok = urllib.request.urlopen(urllib.request.Request(
            "http://169.254.169.254/latest/api/token", method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "300"}), timeout=2).read().decode()
        return urllib.request.urlopen(urllib.request.Request(
            f"http://169.254.169.254/latest/meta-data/{path}",
            headers={"X-aws-ec2-metadata-token": tok}), timeout=2).read().decode()
    except Exception:
        return "unknown"


IID, AZ, ITYPE = imds("instance-id"), imds("placement/availability-zone"), imds("instance-type")


def run_fn(fn):
    t0 = time.perf_counter_ns()
    p = subprocess.run([WASMTIME, "run", "--allow-precompiled", "--dir", "/data", f"{ROOT}/cwasm/{fn}.cwasm"],
                       capture_output=True, timeout=60)
    e2e = (time.perf_counter_ns() - t0) / 1e6
    out = p.stdout.decode(errors="replace").strip().splitlines()
    line = next((l for l in reversed(out) if l.startswith("{")), None)
    r = {"fn": fn, "runtime": "wasmtime-aot", "instance_id": IID, "az": AZ, "instance_type": ITYPE,
         "e2e_ms": round(e2e, 3), "exit_code": p.returncode}
    if line:
        j = json.loads(line)
        r.update(exec_ms=j["exec_ms"], startup_ms=round(e2e - j["exec_ms"], 3), checksum=j["checksum"])
    else:
        r["error"] = p.stderr.decode(errors="replace")[:300]
    return r


PAGE = """<!doctype html><meta charset=utf-8><title>WVC serving tier</title>
<style>body{{font:16px system-ui;background:#F6F5F1;color:#232F3E;margin:40px}}h1{{margin:0 0 4px}}
.k{{display:inline-block;background:#232F3E;color:#fff;padding:14px 18px;border-radius:8px;margin:8px 8px 8px 0;border-top:4px solid #FF9900}}
.k b{{display:block;font-size:22px}}a{{color:#0972D3}}</style>
<h1>WVC serving tier</h1><p>Wasmtime AOT functions behind an Application Load Balancer and an Auto Scaling group.</p>
<div class=k>instance<b>{iid}</b></div><div class=k>Availability Zone<b>{az}</b></div><div class=k>type<b>{it}</b></div>
<p>Refresh to see the load balancer pick an instance. Run a function:</p><ul>{links}</ul>"""


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("X-WVC-Instance", IID)
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            return self._send(200, "ok", "text/plain")
        if path.startswith("/fn/"):
            fn = path[4:]
            if fn not in FNS:
                return self._send(404, json.dumps({"error": "unknown function", "functions": FNS}), "application/json")
            r = run_fn(fn)
            return self._send(200 if r["exit_code"] == 0 else 500, json.dumps(r), "application/json")
        if path == "/":
            links = "".join(f'<li><a href="/fn/{f}">/fn/{f}</a></li>' for f in FNS)
            return self._send(200, PAGE.format(iid=IID, az=AZ, it=ITYPE, links=links), "text/html")
        self._send(404, "not found", "text/plain")

    def log_message(self, fmt, *args):  # one line per request -> journald
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    print(f"WVC serving tier on :8080  instance={IID} az={AZ} host={socket.gethostname()}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
