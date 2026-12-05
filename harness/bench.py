#!/usr/bin/env python3
"""
WVC benchmark harness — WebAssembly vs Containers for serverless functions at the edge.

Every invocation = a brand-new sandbox (scale-from-zero, the worst case at the edge):
  native          the bare binary (reference, no isolation)
  docker-slim     BASELINE   Debian-slim container        (docker run --rm)
  docker-scratch  BASELINE+  static binary in scratch     (docker run --rm)
  wasmtime-jit    PROPOSED   Wasmtime, compiled at start-up (cache disabled)
  wasmtime-aot    PROPOSED   Wasmtime, ahead-of-time .cwasm
  wasmedge-aot    PROPOSED   WasmEdge, ahead-of-time universal wasm (--run-mode=aot: required since WasmEdge 0.17)
  wasmedge-interp (optional) WasmEdge interpreter

Experiments:
  smoke       1 run of every (mode, fn); checks the checksums agree across modes
  coldstart   REPS invocations per (mode, fn), order shuffled with a fixed seed
  throughput  N invocations at concurrency 1,2,4,8 -> invocations/second
  isolation   coldstart again while a "noisy neighbour" (matmul loop) runs in another sandbox
  size        artifact size (binary / image / .wasm / .cwasm)
  sysinfo     versions of kernel, Docker, Wasmtime, WasmEdge, rustc (for the report)

Output: ONE CSV per run in /opt/wvc/results/raw/, schema = FIELDS below.
--upload copies it to s3://$WVC_BUCKET/raw/<node>/ which triggers the Lambda processor.

Usage examples (run on the EC2 node via Session Manager, as root):
  sudo python3 /opt/wvc/harness/bench.py --owner yahia --modes native,docker-slim,docker-scratch --experiments smoke
  sudo python3 /opt/wvc/harness/bench.py --owner yahia --modes native,docker-slim,docker-scratch --experiments coldstart,throughput,isolation,size --upload
  sudo python3 /opt/wvc/harness/bench.py --owner saif  --modes wasmtime-jit,wasmtime-aot,wasmedge-aot --experiments coldstart,throughput,isolation,size --upload
Only the Python standard library is used.
"""
import argparse, csv, json, os, platform, random, shutil, subprocess, sys, threading, time, uuid
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = os.environ.get("WVC_ROOT", "/opt/wvc")
ART = os.path.join(ROOT, "artifacts")
DATA = "/data"
WASMTIME = shutil.which("wasmtime") or "/root/.wasmtime/bin/wasmtime"
WASMEDGE = "/root/.wasmedge/bin/wasmedge" if os.path.exists("/root/.wasmedge/bin/wasmedge") else (shutil.which("wasmedge") or "wasmedge")
GNU_TIME = "/usr/bin/time"  # dnf install -y time
WASMEDGE_ENV = {"LD_LIBRARY_PATH": "/root/.wasmedge/lib"}

FNS = ["float_operation", "matmul", "json_serdes", "dynamic_html", "thumbnailer", "compression", "pagerank"]
FN_CLASS = {  # workload category (used by the decision guide)
    "float_operation": "cpu-light", "dynamic_html": "web", "json_serdes": "io-parse",
    "thumbnailer": "multimedia", "compression": "io-cpu", "matmul": "cpu-heavy", "pagerank": "memory",
}
TECH = {"native": "native", "docker-slim": "container", "docker-scratch": "container",
        "wasmtime-jit": "wasm", "wasmtime-aot": "wasm", "wasmedge-aot": "wasm", "wasmedge-interp": "wasm"}
ALL_MODES = list(TECH.keys())

FIELDS = ["run_id", "timestamp", "node", "arch", "instance_type", "owner", "experiment", "mode", "tech",
          "fn", "fn_class", "rep", "concurrency", "noisy", "e2e_ms", "exec_ms", "startup_ms", "rss_kb",
          "cgroup_peak_kb", "footprint_kb", "throughput_rps", "wall_ms", "size_bytes", "exit_code",
          "checksum", "note"]


def cmd_for(mode, fn):
    """Command line that starts ONE fresh sandbox and runs function `fn`."""
    d = ["docker", "run", "--rm", "--network", "none", "-e", "WVC_CGROUP=1", "-v", f"{DATA}:{DATA}:ro"]
    return {
        "native":          [f"{ART}/native/{fn}"],
        "docker-slim":     d + [f"wvc/{fn}:slim"],
        "docker-scratch":  d + [f"wvc/{fn}:scratch"],
        "wasmtime-jit":    [WASMTIME, "run", "-C", "cache=n", "--dir", DATA, f"{ART}/wasm/{fn}.wasm"],
        "wasmtime-aot":    [WASMTIME, "run", "--allow-precompiled", "--dir", DATA, f"{ART}/cwasm/{fn}.cwasm"],
        "wasmedge-aot":    [WASMEDGE, "--run-mode=aot", "--dir", f"{DATA}:{DATA}", f"{ART}/wasmedge-aot/{fn}.wasm"],
        "wasmedge-interp": [WASMEDGE, "--run-mode=interpreter", "--dir", f"{DATA}:{DATA}", f"{ART}/wasm/{fn}.wasm"],
    }[mode]


def invoke(mode, fn):
    """Run one invocation in a fresh sandbox; returns e2e/exec/startup/memory.
    GNU time (/usr/bin/time -f %M) gives the max RSS of the launched process; it is used
    instead of wait4() because a child forked from Python inherits Python's RSS high-water mark."""
    env = dict(os.environ)
    if mode.startswith("wasmedge"):
        env.update(WASMEDGE_ENV)
    t0 = time.perf_counter_ns()
    p = subprocess.run([GNU_TIME, "-f", "WVC_MAXRSS_KB=%M"] + cmd_for(mode, fn), capture_output=True, env=env)
    t1 = time.perf_counter_ns()
    out, err = p.stdout.decode(errors="replace"), p.stderr.decode(errors="replace")
    rss = ""
    for l in err.splitlines():
        if l.startswith("WVC_MAXRSS_KB="):
            rss = int(l.split("=", 1)[1])
    err = "\n".join(l for l in err.splitlines() if not l.startswith("WVC_MAXRSS_KB=") and "exited with non-zero" not in l)
    r = {"e2e_ms": (t1 - t0) / 1e6, "exit_code": p.returncode, "rss_kb": rss,
         "exec_ms": "", "startup_ms": "", "cgroup_peak_kb": "", "footprint_kb": "", "checksum": "", "note": ""}
    line = next((l for l in reversed(out.strip().splitlines()) if l.startswith("{")), None)
    if p.returncode != 0 or line is None:
        r["note"] = (err.strip().replace("\n", " | ") or "no output")[:300]
        return r
    j = json.loads(line)
    r["exec_ms"] = j["exec_ms"]
    r["startup_ms"] = r["e2e_ms"] - j["exec_ms"]
    r["checksum"] = j["checksum"]
    if TECH[mode] == "container":
        # the docker CLI's RSS is meaningless -> use the container cgroup peak (whole sandbox)
        r["rss_kb"] = ""
        r["cgroup_peak_kb"] = j.get("cgroup_peak_kb") or ""
        r["footprint_kb"] = r["cgroup_peak_kb"]
    else:
        r["footprint_kb"] = r["rss_kb"]  # whole process incl. Wasm runtime
    return r


# ----------------------------------------------------------------------------- metadata
def imds(path):
    try:
        tok = urllib.request.urlopen(urllib.request.Request(
            "http://169.254.169.254/latest/api/token", method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"}), timeout=1).read().decode()
        return urllib.request.urlopen(urllib.request.Request(
            f"http://169.254.169.254/latest/meta-data/{path}",
            headers={"X-aws-ec2-metadata-token": tok}), timeout=1).read().decode()
    except Exception:
        return "unknown"


def sh(cmd, env=None):
    try:
        e = dict(os.environ); e.update(env or {})
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20, env=e).stdout.strip().splitlines()[0]
    except Exception:
        return "n/a"


class Writer:
    def __init__(self, a):
        self.a = a
        self.meta = {"run_id": uuid.uuid4().hex[:8], "node": a.node, "arch": platform.machine(),
                     "instance_type": imds("instance-type"), "owner": a.owner}
        os.makedirs(a.outdir, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.path = os.path.join(a.outdir, f"{a.node}_{a.owner}_{stamp}_{self.meta['run_id']}.csv")
        self.f = open(self.path, "w", newline="")
        self.w = csv.DictWriter(self.f, fieldnames=FIELDS)
        self.w.writeheader()
        self.lock = threading.Lock()

    def row(self, **kw):
        base = {k: "" for k in FIELDS}
        base.update(self.meta)
        base["timestamp"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        base.update(kw)
        if base.get("mode"):
            base["tech"] = TECH[base["mode"]]
        if base.get("fn"):
            base["fn_class"] = FN_CLASS.get(base["fn"], "")
        for k in ("e2e_ms", "exec_ms", "startup_ms", "throughput_rps", "wall_ms"):
            if isinstance(base[k], float):
                base[k] = f"{base[k]:.4f}"
        with self.lock:
            self.w.writerow(base); self.f.flush()


def reps_for(mode, reps):
    return min(reps, 5) if mode == "wasmedge-interp" else reps  # interpreter is very slow


# ----------------------------------------------------------------------------- experiments
def exp_smoke(a, W):
    print("SMOKE: one invocation of every (mode, fn)")
    seen = {}
    ok = True
    for fn in a.fns:
        for m in a.modes:
            r = invoke(m, fn)
            W.row(experiment="smoke", mode=m, fn=fn, rep=0, concurrency=1, noisy=0, **r)
            status = "OK " if r["exit_code"] == 0 and r["checksum"] else "ERR"
            ok &= status == "OK "
            print(f"  {status} {m:16s} {fn:16s} e2e={r['e2e_ms']:8.1f} ms  exec={r['exec_ms']}  "
                  f"mem_kb={r['footprint_kb']}  checksum={r['checksum']} {r['note']}")
            seen.setdefault(fn, set()).add(r["checksum"])
    for fn, cs in seen.items():
        if len(cs) > 1:
            print(f"  NOTE: {fn} checksums differ across modes {cs} "
                  f"(acceptable only for float_operation: libm rounding differs between native and WASI)")
    print("SMOKE RESULT:", "ALL OK" if ok else "SOME FAILURES - read the notes above")


def exp_coldstart(a, W, noisy=False):
    rng = random.Random(a.seed)
    label = "isolation" if noisy else "coldstart"
    stop = threading.Event()
    stressors = []
    if noisy:  # noisy neighbour: matmul invoked in a loop in a separate sandbox of the same mode
        def stress(mode):
            while not stop.is_set():
                invoke(mode, "matmul")
    total = sum(reps_for(m, a.reps) for m in a.modes) * len(a.fns)
    done = 0
    for m in a.modes:
        if noisy:
            stop.clear()
            t = threading.Thread(target=stress, args=(m,), daemon=True); t.start(); stressors.append(t)
            time.sleep(1.0)
        pairs = [(m, fn, rep) for rep in range(reps_for(m, a.reps)) for fn in a.fns]
        # shuffle within each rep "round" so no function is always measured first/last
        rounds = {}
        for p in pairs:
            rounds.setdefault(p[2], []).append(p)
        for rep in sorted(rounds):
            rng.shuffle(rounds[rep])
            for (mm, fn, rp) in rounds[rep]:
                r = invoke(mm, fn)
                W.row(experiment=label, mode=mm, fn=fn, rep=rp, concurrency=1, noisy=int(noisy), **r)
                done += 1
                if done % 25 == 0 or done == total:
                    print(f"  {label}: {done}/{total}  last={mm}/{fn} e2e={r['e2e_ms']:.1f} ms")
                time.sleep(a.gap)
        if noisy:
            stop.set(); time.sleep(0.5)


def exp_throughput(a, W):
    fns = [f for f in a.tp_fns if f in a.fns] or a.fns[:1]
    for m in a.modes:
        for fn in fns:
            for c in a.concurrency:
                n = a.tp_invocations if m != "wasmedge-interp" else min(a.tp_invocations, 10)
                t0 = time.perf_counter()
                with ThreadPoolExecutor(max_workers=c) as ex:
                    results = list(ex.map(lambda _: invoke(m, fn), range(n)))
                wall = time.perf_counter() - t0
                okr = [r for r in results if r["exit_code"] == 0]
                e2e = sorted(r["e2e_ms"] for r in okr) or [0.0]
                W.row(experiment="throughput", mode=m, fn=fn, rep=0, concurrency=c, noisy=0,
                      e2e_ms=e2e[len(e2e) // 2], wall_ms=wall * 1000, throughput_rps=len(okr) / wall,
                      exit_code=0 if len(okr) == n else 1, note=f"{len(okr)}/{n} ok")
                print(f"  throughput {m:16s} {fn:16s} c={c}: {len(okr)/wall:7.2f} inv/s  (median e2e {e2e[len(e2e)//2]:.1f} ms)")


def exp_size(a, W):
    for m in a.modes:
        for fn in a.fns:
            size = ""
            if m == "native":
                p = f"{ART}/native/{fn}"
            elif m.startswith("docker"):
                tag = "slim" if m == "docker-slim" else "scratch"
                size = sh(f"docker image inspect -f '{{{{.Size}}}}' wvc/{fn}:{tag}"); p = None
            elif m == "wasmtime-aot":
                p = f"{ART}/cwasm/{fn}.cwasm"
            elif m == "wasmedge-aot":
                p = f"{ART}/wasmedge-aot/{fn}.wasm"
            else:
                p = f"{ART}/wasm/{fn}.wasm"
            if p:
                size = os.path.getsize(p) if os.path.exists(p) else ""
            W.row(experiment="size", mode=m, fn=fn, size_bytes=size)
            print(f"  size {m:16s} {fn:16s} {size} bytes")


def exp_sysinfo(a, W):
    info = {
        "kernel": platform.release(), "python": platform.python_version(),
        "docker": sh("docker --version"), "wasmtime": sh(f"{WASMTIME} --version"),
        "wasmedge": sh(f"{WASMEDGE} --version", WASMEDGE_ENV), "rustc": sh("bash -lc 'source /root/.cargo/env; rustc --version'"),
        "cpu": sh("grep -m1 -E 'model name|^CPU part' /proc/cpuinfo || lscpu | grep 'Model name'"),
        "vcpus": os.cpu_count(), "mem_total": sh("grep MemTotal /proc/meminfo"),
        "region": imds("placement/region"), "az": imds("placement/availability-zone"),
    }
    for k, v in info.items():
        W.row(experiment="sysinfo", note=f"{k}={v}")
        print(f"  {k:10s} {v}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    env_node = "local"
    if os.path.exists("/etc/wvc.env"):
        for l in open("/etc/wvc.env"):
            k, _, v = l.strip().partition("=")
            os.environ.setdefault(k, v)
    env_node = os.environ.get("WVC_NODE", env_node)
    ap.add_argument("--node", default=env_node)
    ap.add_argument("--owner", default="team")
    ap.add_argument("--modes", default="native,docker-slim,docker-scratch,wasmtime-jit,wasmtime-aot,wasmedge-aot")
    ap.add_argument("--fns", default=",".join(FNS))
    ap.add_argument("--experiments", default="smoke")
    ap.add_argument("--reps", type=int, default=30)
    ap.add_argument("--gap", type=float, default=0.1, help="pause between invocations (s)")
    ap.add_argument("--concurrency", default="1,2,4,8")
    ap.add_argument("--tp-invocations", type=int, default=40)
    ap.add_argument("--tp-fns", default="dynamic_html,thumbnailer,matmul")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--outdir", default=os.path.join(ROOT, "results", "raw"))
    ap.add_argument("--upload", action="store_true", help="upload CSV to s3://$WVC_BUCKET/raw/<node>/")
    a = ap.parse_args()
    a.modes = [m for m in a.modes.split(",") if m]
    bad = [m for m in a.modes if m not in TECH]
    if bad:
        sys.exit(f"unknown mode(s) {bad}; choose from {ALL_MODES}")
    a.fns = [f for f in a.fns.split(",") if f]
    a.concurrency = [int(c) for c in a.concurrency.split(",")]
    a.tp_fns = a.tp_fns.split(",")
    exps = a.experiments.split(",")

    W = Writer(a)
    print(f"node={a.node} arch={W.meta['arch']} instance={W.meta['instance_type']} run_id={W.meta['run_id']}")
    print(f"modes={a.modes}\nfns={a.fns}\nexperiments={exps}\nCSV -> {W.path}")
    t0 = time.time()
    for e in exps:
        print(f"== {e}")
        {"smoke": exp_smoke, "coldstart": exp_coldstart, "throughput": exp_throughput,
         "isolation": lambda a, W: exp_coldstart(a, W, noisy=True), "size": exp_size,
         "sysinfo": exp_sysinfo}[e](a, W)
    W.f.close()
    print(f"finished in {time.time()-t0:.0f}s -> {W.path}")
    if a.upload:
        b = os.environ.get("WVC_BUCKET")
        if not b:
            sys.exit("WVC_BUCKET not set (see /etc/wvc.env)")
        dest = f"s3://{b}/raw/{a.node}/{os.path.basename(W.path)}"
        rc = subprocess.run(["aws", "s3", "cp", W.path, dest]).returncode
        print("uploaded ->", dest if rc == 0 else "UPLOAD FAILED (check the instance IAM role)")


if __name__ == "__main__":
    main()
