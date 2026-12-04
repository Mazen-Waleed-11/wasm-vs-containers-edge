"""
wvc_stats — preprocessing + aggregation shared by the AWS Lambda processor and analysis/analyze.py.

Preprocessing steps (documented in report Section III-B):
  1. drop failed invocations (exit_code != 0 or missing exec time)           -> counted as `failed`
  2. separate the first invocation of each (node, mode, fn) run ("first_cold":
     caches empty) from the steady-state cold starts                         -> reported separately
  3. remove outliers per group with the 1.5 x IQR rule on end-to-end latency  -> counted as `outliers`
  4. aggregate per group: n, median, mean, std, p95, 95% CI of the mean
  5. derive comparisons against the BASELINE (docker-slim) and the reference (native)
Only the Python standard library is used (runs in Lambda without layers).
"""
import csv, io, math, statistics as st
from collections import defaultdict

BASELINE = "docker-slim"
PROPOSED = "wasmtime-aot"
MODE_ORDER = ["native", "docker-slim", "docker-scratch", "wasmtime-jit", "wasmtime-aot", "wasmedge-aot", "wasmedge-interp"]
NUM = ["e2e_ms", "exec_ms", "startup_ms", "rss_kb", "cgroup_peak_kb", "footprint_kb", "throughput_rps", "wall_ms", "size_bytes"]


def load_rows(csv_texts):
    rows = []
    for text in csv_texts:
        for r in csv.DictReader(io.StringIO(text)):
            for k in NUM:
                v = r.get(k, "")
                r[k] = float(v) if v not in ("", None) else None
            for k in ("rep", "concurrency", "noisy", "exit_code"):
                v = r.get(k, "")
                r[k] = int(float(v)) if v not in ("", None) else None
            rows.append(r)
    return rows


def _q(sorted_vals, q):
    if not sorted_vals:
        return None
    i = (len(sorted_vals) - 1) * q
    lo, hi = math.floor(i), math.ceil(i)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (i - lo)


def describe(vals):
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return None
    n = len(vals)
    mean = st.fmean(vals)
    sd = st.stdev(vals) if n > 1 else 0.0
    return {"n": n, "median": _q(vals, 0.5), "mean": mean, "std": sd, "p95": _q(vals, 0.95),
            "min": vals[0], "max": vals[-1], "ci95": 1.96 * sd / math.sqrt(n) if n > 1 else 0.0}


def iqr_filter(rows, key="e2e_ms"):
    vals = sorted(r[key] for r in rows)
    if len(vals) < 8:
        return rows, 0
    q1, q3 = _q(vals, 0.25), _q(vals, 0.75)
    lo, hi = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
    kept = [r for r in rows if lo <= r[key] <= hi]
    return kept, len(rows) - len(kept)


def _g(d, *path):
    for p in path:
        if d is None:
            return None
        d = d.get(p)
    return d


def summarize(rows):
    out = {"latency": [], "throughput": [], "size": [], "sysinfo": defaultdict(dict), "derived": [],
           "headline": {}, "decision_guide": [], "preprocessing": {"rows_in": len(rows)}}
    failed = 0
    groups, tp, demo = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in rows:
        e = r.get("experiment")
        if r.get("owner") == "demo":  # live-demo runs are shown on the dashboard but never mixed into the dataset
            if r["exit_code"] == 0 and r["e2e_ms"] is not None and e in ("coldstart", "smoke"):
                demo[(r["run_id"], r["node"], r["mode"], r["fn"])].append(r)
            continue
        if e == "sysinfo":
            k, _, v = (r.get("note") or "").partition("=")
            out["sysinfo"][r["node"]][k] = v
            continue
        if e == "size":
            if r["size_bytes"]:
                out["size"].append({"node": r["node"], "mode": r["mode"], "fn": r["fn"], "bytes": r["size_bytes"]})
            continue
        if e == "throughput":
            if r["throughput_rps"]:
                tp[(r["node"], r["mode"], r["fn"], r["concurrency"])].append(r)
            continue
        if e not in ("coldstart", "isolation"):
            continue
        if r["exit_code"] != 0 or r["exec_ms"] is None:
            failed += 1
            continue
        key = (r["node"], e, r["mode"], r["fn"], r["fn_class"], r["noisy"] or 0)
        groups[key].append(r)

    outliers = 0
    lat_index = {}
    for key, rs in sorted(groups.items()):
        node, e, mode, fn, fcls, noisy = key
        rs.sort(key=lambda r: (r["run_id"], r["rep"]))
        firsts = [r for r in rs if r["rep"] == 0]
        steady = [r for r in rs if r["rep"] != 0] or rs
        steady, removed = iqr_filter(steady)
        outliers += removed
        entry = {"node": node, "experiment": e, "mode": mode, "fn": fn, "fn_class": fcls, "noisy": noisy,
                 "n": len(steady), "outliers_removed": removed,
                 "first_cold_e2e_ms": st.fmean([r["e2e_ms"] for r in firsts]) if firsts else None}
        for m in ("e2e_ms", "exec_ms", "startup_ms", "footprint_kb"):
            entry[m] = describe([r[m] for r in steady])
        out["latency"].append(entry)
        lat_index[(node, e, mode, fn)] = entry

    for (node, mode, fn, c), rs in sorted(tp.items()):
        out["throughput"].append({"node": node, "mode": mode, "fn": fn, "concurrency": c,
                                  "rps": st.fmean(r["throughput_rps"] for r in rs),
                                  "median_e2e_ms": st.fmean(r["e2e_ms"] for r in rs), "runs": len(rs)})
    out["preprocessing"].update({"failed_invocations": failed, "outliers_removed": outliers})

    # ---------------------------------------------------------------- derived comparisons
    nodes = sorted({k[0] for k in lat_index})
    fns = sorted({k[3] for k in lat_index})
    size_idx = {(s["node"], s["mode"], s["fn"]): s["bytes"] for s in out["size"]}
    tp_idx = {(t["node"], t["mode"], t["fn"], t["concurrency"]): t["rps"] for t in out["throughput"]}
    for node in nodes:
        for fn in fns:
            base = lat_index.get((node, "coldstart", BASELINE, fn))
            nat = lat_index.get((node, "coldstart", "native", fn))
            for mode in MODE_ORDER:
                cur = lat_index.get((node, "coldstart", mode, fn))
                if not cur:
                    continue
                noisy = lat_index.get((node, "isolation", mode, fn))
                d = {"node": node, "fn": fn, "mode": mode,
                     "startup_ms": _g(cur, "startup_ms", "median"), "exec_ms": _g(cur, "exec_ms", "median"),
                     "e2e_ms": _g(cur, "e2e_ms", "median"), "p95_e2e_ms": _g(cur, "e2e_ms", "p95"),
                     "footprint_mb": (_g(cur, "footprint_kb", "median") or 0) / 1024 or None,
                     "size_mb": (size_idx.get((node, mode, fn)) or 0) / 1e6 or None}
                if base and mode != BASELINE:
                    bs, cs = _g(base, "startup_ms", "median"), d["startup_ms"]
                    d["startup_speedup_vs_baseline"] = bs / cs if bs and cs and cs > 0 else None
                    bm, cm = _g(base, "footprint_kb", "median"), _g(cur, "footprint_kb", "median")
                    d["memory_reduction_pct_vs_baseline"] = (1 - cm / bm) * 100 if bm and cm else None
                if nat and mode != "native":
                    ne, ce = _g(nat, "exec_ms", "median"), d["exec_ms"]
                    d["sandbox_exec_overhead_pct"] = (ce / ne - 1) * 100 if ne and ce else None
                if noisy:
                    qe, ne2 = d["exec_ms"], _g(noisy, "exec_ms", "median")
                    d["noisy_neighbour_slowdown_pct"] = (ne2 / qe - 1) * 100 if qe and ne2 else None
                for c in (1, 8):
                    if (node, mode, fn, c) in tp_idx:
                        d[f"rps_c{c}"] = tp_idx[(node, mode, fn, c)]
                out["derived"].append(d)

    # ---------------------------------------------------------------- headline + decision guide
    for node in nodes:
        h = {}
        for mode in MODE_ORDER:
            sp = [d["startup_speedup_vs_baseline"] for d in out["derived"]
                  if d["node"] == node and d["mode"] == mode and d.get("startup_speedup_vs_baseline")]
            mr = [d["memory_reduction_pct_vs_baseline"] for d in out["derived"]
                  if d["node"] == node and d["mode"] == mode and d.get("memory_reduction_pct_vs_baseline") is not None]
            ov = [d["sandbox_exec_overhead_pct"] for d in out["derived"]
                  if d["node"] == node and d["mode"] == mode and d.get("sandbox_exec_overhead_pct") is not None]
            if sp or mr or ov:
                h[mode] = {"startup_speedup_geomean": math.exp(st.fmean(math.log(x) for x in sp)) if sp else None,
                           "memory_reduction_pct_mean": st.fmean(mr) if mr else None,
                           "exec_overhead_pct_median": st.median(ov) if ov else None}
        out["headline"][node] = h
        out["decision_guide"] += decision_guide(node, lat_index, fns)
    out["sysinfo"] = dict(out["sysinfo"])
    if demo:
        last = max(r["timestamp"] for rs in demo.values() for r in rs)
        last_run = next(k[0] for k, rs in demo.items() if any(r["timestamp"] == last for r in rs))
        out["live_demo"] = {"run_id": last_run, "finished": last, "rows": [
            {"node": k[1], "mode": k[2], "fn": k[3], "n": len(rs),
             "e2e_ms": st.median(r["e2e_ms"] for r in rs),
             "startup_ms": st.median(r["startup_ms"] for r in rs if r["startup_ms"] is not None)}
            for k, rs in sorted(demo.items()) if k[0] == last_run]}
    return out


def decision_guide(node, lat_index, fns, wasm_modes=("wasmtime-aot", "wasmedge-aot", "wasmtime-jit")):
    """Break-even analysis.  For a function whose container execution time is t:
         T_container(t) = S_c + t           T_wasm(t) = S_w + t * r        (r = exec_wasm / exec_container)
       Wasm is faster while t < t* = (S_c - S_w) / (r - 1)   (if r <= 1 Wasm is always faster)."""
    rows = []
    for fn in fns:
        c = lat_index.get((node, "coldstart", BASELINE, fn))
        if not c:
            continue
        best = None
        for wm in wasm_modes:
            w = lat_index.get((node, "coldstart", wm, fn))
            if not w:
                continue
            e2e = _g(w, "e2e_ms", "median")
            if best is None or e2e < best[1]:
                best = (wm, e2e, w)
        if not best:
            continue
        wm, _, w = best
        sc, sw = _g(c, "startup_ms", "median"), _g(w, "startup_ms", "median")
        ec, ew = _g(c, "exec_ms", "median"), _g(w, "exec_ms", "median")
        mc, mw = _g(c, "footprint_kb", "median"), _g(w, "footprint_kb", "median")
        r = ew / ec if ec else None
        if r is None:
            continue
        if r <= 1:
            t_star, verdict = float("inf"), f"{wm} (faster at every duration)"
        else:
            t_star = (sc - sw) / (r - 1)
            verdict = f"{wm} if the function runs < {t_star:,.0f} ms, otherwise container"
        rows.append({"node": node, "fn": fn, "best_wasm": wm, "container_startup_ms": sc, "wasm_startup_ms": sw,
                     "exec_ratio_wasm_over_container": r, "break_even_exec_ms": None if t_star == float("inf") else t_star,
                     "container_mem_mb": (mc or 0) / 1024, "wasm_mem_mb": (mw or 0) / 1024,
                     "today_winner": wm if (sw + ew) < (sc + ec) else BASELINE, "recommendation": verdict})
    return rows


def to_flat_csv(summary):
    """Flat CSV of the per-(node, fn, mode) derived table (for Excel / report tables)."""
    rows = summary["derived"]
    keys = sorted({k for r in rows for k in r}, key=lambda k: (k not in ("node", "fn", "mode"), k))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=keys)
    w.writeheader()
    for r in rows:
        w.writerow({k: (f"{v:.4f}" if isinstance(v, float) else v) for k, v in r.items()})
    return buf.getvalue()
