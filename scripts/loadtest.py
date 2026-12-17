#!/usr/bin/env python3
"""
Load test for the serving tier (ALB -> Auto Scaling group). Run it on the edge node:

  sudo python3 /opt/wvc/scripts/loadtest.py --url http://<AlbDnsName> --fn matmul \
       --concurrency 24 --minutes 12 --asg wvc-serving-asg --upload

Every 30 s it prints requests/s, p50/p95 latency, errors, how many DIFFERENT instances answered,
their Availability Zones, and the Auto Scaling group's InService count (needs the AWS CLI + the node role).
Per-request rows go to /opt/wvc/results/loadtest_<ts>.csv; --upload copies them to s3://$WVC_BUCKET/loadtest/
(not raw/, so the benchmark Lambda is not triggered). Standard library only.
"""
import argparse, csv, json, os, statistics, subprocess, threading, time, urllib.request
from datetime import datetime, timezone


def asg_status(name, region):
    if not name:
        return "-"
    try:
        out = subprocess.run(["aws", "autoscaling", "describe-auto-scaling-groups", "--region", region,
                              "--auto-scaling-group-names", name, "--output", "json"],
                             capture_output=True, text=True, timeout=15).stdout
        g = json.loads(out)["AutoScalingGroups"][0]
        ins = [i for i in g["Instances"] if i["LifecycleState"] == "InService"]
        return f"desired={g['DesiredCapacity']} inService={len(ins)}"
    except Exception as e:
        return f"n/a ({type(e).__name__})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--fn", default="matmul")
    ap.add_argument("--concurrency", type=int, default=24)
    ap.add_argument("--minutes", type=float, default=12)
    ap.add_argument("--asg", default="wvc-serving-asg")
    ap.add_argument("--region", default="eu-north-1")
    ap.add_argument("--upload", action="store_true")
    a = ap.parse_args()

    url = a.url.rstrip("/") + f"/fn/{a.fn}"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    os.makedirs("/opt/wvc/results", exist_ok=True)
    path = f"/opt/wvc/results/loadtest_{a.fn}_{stamp}.csv"
    rows, lock, stop = [], threading.Lock(), threading.Event()

    def worker():
        while not stop.is_set():
            t0 = time.time()
            rec = {"t": round(t0, 3), "latency_ms": "", "status": "", "instance_id": "", "az": "", "exec_ms": ""}
            try:
                with urllib.request.urlopen(url, timeout=30) as r:
                    j = json.loads(r.read())
                    rec.update(status=r.status, instance_id=j.get("instance_id"), az=j.get("az"), exec_ms=j.get("exec_ms"))
            except Exception as e:
                rec["status"] = getattr(e, "code", "ERR")
            rec["latency_ms"] = round((time.time() - t0) * 1000, 2)
            with lock:
                rows.append(rec)

    print(f"Load test {url}  concurrency={a.concurrency}  duration={a.minutes} min")
    print(f"{'time':>6} {'req/s':>7} {'p50 ms':>8} {'p95 ms':>8} {'err':>4} {'instances':>9}  AZs / Auto Scaling group")
    ts = [threading.Thread(target=worker, daemon=True) for _ in range(a.concurrency)]
    for t in ts:
        t.start()
    start, last = time.time(), 0
    try:
        while time.time() - start < a.minutes * 60:
            time.sleep(30)
            with lock:
                win = rows[last:]; last = len(rows)
            ok = [r for r in win if r["status"] == 200]
            lat = sorted(r["latency_ms"] for r in ok) or [0]
            p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
            inst = {r["instance_id"] for r in ok}
            azs = sorted({r["az"] for r in ok})
            print(f"{int(time.time()-start):>5}s {len(win)/30:>7.1f} {statistics.median(lat):>8.0f} {p95:>8.0f} "
                  f"{len(win)-len(ok):>4} {len(inst):>9}  {','.join(azs)} | {asg_status(a.asg, a.region)}", flush=True)
    finally:
        stop.set()
        for t in ts:
            t.join(timeout=35)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print(f"{len(rows)} requests written to {path}")
    if a.upload:
        bucket = os.environ.get("WVC_BUCKET") or open("/etc/wvc.env").read().split("WVC_BUCKET=")[1].split()[0]
        subprocess.run(["aws", "s3", "cp", path, f"s3://{bucket}/loadtest/"], check=False)


if __name__ == "__main__":
    main()
