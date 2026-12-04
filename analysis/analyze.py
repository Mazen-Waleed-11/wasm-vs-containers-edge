#!/usr/bin/env python3
"""
Analysis — turns raw benchmark CSVs into the report's figures and tables (AWS visual identity).

  python3 analysis/analyze.py --raw results/raw            # local folder of raw CSVs
  python3 analysis/analyze.py --s3 s3://<bucket>/raw/      # or download straight from S3 first

Outputs (analysis/out/):
  fig2_startup.png  fig3_memory.png  fig4_throughput.png  fig5_isolation.png
  fig6_size.png     fig7_breakeven.png
  table3_baseline_vs_proposed.md / .csv     derived.csv     decision_guide.md     summary.json
Uses the SAME preprocessing code as the Lambda processor (cloud/lambda/wvc_stats.py).
"""
import argparse, glob, json, math, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cloud", "lambda"))
import wvc_stats as W  # noqa: E402
import matplotlib
matplotlib.use("Agg")
import logging; logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
import matplotlib.pyplot as plt  # noqa: E402

# ---------------------------------------------------------------- AWS visual identity
SQUID, ORANGE, INK2, GRID = "#232F3E", "#FF9900", "#545B64", "#E9EBED"
COLORS = {  # validated categorical order (blue, orange, aqua, yellow, magenta, green) + neutral reference
    "native": "#8A929C", "docker-slim": "#257DE0", "wasmtime-aot": "#F47230", "docker-scratch": "#00B894",
    "wasmtime-jit": "#F2A600", "wasmedge-aot": "#EE7FAC", "wasmedge-interp": "#008A17"}
LABEL = {"native": "Native (reference)", "docker-slim": "Docker slim (baseline)", "docker-scratch": "Docker scratch",
         "wasmtime-jit": "Wasmtime JIT", "wasmtime-aot": "Wasmtime AOT (proposed)", "wasmedge-aot": "WasmEdge AOT",
         "wasmedge-interp": "WasmEdge interpreter"}
HATCH = {"docker-slim": "", "docker-scratch": "//", "native": "..", "wasmtime-jit": "\\\\", "wasmtime-aot": "",
         "wasmedge-aot": "xx", "wasmedge-interp": "--"}
# On-demand Linux prices (USD/hour). VERIFY for your region on https://aws.amazon.com/ec2/pricing/on-demand/
PRICE_PER_HOUR = {"t3.small": 0.0216, "c7i-flex.large": 0.0907}  # eu-north-1, Linux on-demand

plt.rcParams.update({
    "font.family": ["Amazon Ember", "Inter", "Arial", "DejaVu Sans"], "font.size": 9,
    "axes.edgecolor": INK2, "axes.labelcolor": SQUID, "axes.titleweight": "bold", "axes.titlecolor": SQUID,
    "axes.titlesize": 10, "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.8, "axes.axisbelow": True, "axes.spines.top": False, "axes.spines.right": False,
    "legend.frameon": False, "legend.fontsize": 8, "figure.dpi": 110, "savefig.dpi": 300,
    "savefig.bbox": "tight"})


def brand(fig, title):
    fig._wvc_title = title


def save(fig, path, legend_ax=None, ncol=4):
    """AWS look: squid-ink title, orange rule under it, legend in one row block at the bottom."""
    bottom = 0.0
    if legend_ax is not None:
        h, l = legend_ax.get_legend_handles_labels()
        if legend_ax.get_legend():
            legend_ax.get_legend().remove()
        rows = math.ceil(len(l) / ncol)
        bottom = 0.035 + 0.03 * rows * (3.2 / fig.get_figheight())
        fig.legend(h, l, loc="lower center", ncol=ncol, bbox_to_anchor=(0.5, 0.0))
    top = 1 - 0.42 / fig.get_figheight()
    fig.tight_layout(rect=[0, bottom, 1, top])
    fig.text(0.01, 1 - 0.12 / fig.get_figheight(), getattr(fig, "_wvc_title", ""), ha="left", va="top",
             fontsize=11.5, fontweight="bold", color=SQUID)
    y = 1 - 0.36 / fig.get_figheight()
    fig.add_artist(matplotlib.lines.Line2D([0.01, 0.99], [y, y], color=ORANGE, lw=2.5, transform=fig.transFigure))
    fig.savefig(path)
    plt.close(fig)


def modes_present(rows, key="mode"):
    present = {r[key] for r in rows}
    return [m for m in W.MODE_ORDER if m in present]


def grouped_bars(ax, fns, modes, value, log=False, ylabel=""):
    width = 0.8 / max(len(modes), 1)
    for i, m in enumerate(modes):
        xs, ys = [], []
        for j, fn in enumerate(fns):
            v = value(m, fn)
            if v is not None and v > 0:
                xs.append(j - 0.4 + width * (i + 0.5)); ys.append(v)
        ax.bar(xs, ys, width * 0.92, color=COLORS[m], hatch=HATCH[m], edgecolor="white", linewidth=0.6,
               label=LABEL[m])
    ax.set_xticks(range(len(fns)))
    ax.set_xticklabels([f.replace("_", "\n") for f in fns], fontsize=8)
    if log:
        ax.set_yscale("log")
    ax.set_ylabel(ylabel)


def per_node_fig(nodes, title, height=3.2):
    fig, axes = plt.subplots(len(nodes), 1, figsize=(7.2, height * len(nodes)), squeeze=False)
    brand(fig, title)
    return fig, [a[0] for a in axes]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=os.path.join(HERE, "..", "results", "raw"))
    ap.add_argument("--s3", help="s3://bucket/raw/ to download first (needs AWS CLI)")
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--throughput-fn", default="thumbnailer")
    a = ap.parse_args()
    if a.s3:
        a.raw = tempfile.mkdtemp()
        subprocess.run(["aws", "s3", "sync", a.s3, a.raw], check=True)
    files = glob.glob(os.path.join(a.raw, "**", "*.csv"), recursive=True)
    if not files:
        sys.exit(f"no CSV files in {a.raw}")
    os.makedirs(a.out, exist_ok=True)
    S = W.summarize(W.load_rows(open(f).read() for f in files))
    json.dump(S, open(os.path.join(a.out, "summary.json"), "w"), indent=1, default=lambda o: None)
    open(os.path.join(a.out, "derived.csv"), "w").write(W.to_flat_csv(S))
    print(f"{len(files)} files, preprocessing: {S['preprocessing']}")

    D = S["derived"]
    nodes = sorted({d["node"] for d in D})
    fns = [f for f in ["dynamic_html", "float_operation", "pagerank", "matmul", "thumbnailer", "json_serdes", "compression"]
           if f in {d["fn"] for d in D}]
    idx = {(d["node"], d["mode"], d["fn"]): d for d in D}
    get = lambda node, key: (lambda m, fn: (idx.get((node, m, fn)) or {}).get(key))  # noqa: E731
    sandbox_modes = [m for m in modes_present(D) if m != "native"]

    # Fig 2 start-up latency
    fig, axes = per_node_fig(nodes, "Cold-start overhead per invocation (median, log scale)")
    for ax, node in zip(axes, nodes):
        grouped_bars(ax, fns, sandbox_modes, get(node, "startup_ms"), log=True, ylabel="start-up (ms)")
        ax.set_title(node, loc="left")
    save(fig, os.path.join(a.out, "fig2_startup.png"), axes[0], ncol=3)

    # Fig 3 memory footprint
    fig, axes = per_node_fig(nodes, "Memory footprint of one invocation (median peak, MB)")
    for ax, node in zip(axes, nodes):
        grouped_bars(ax, fns, modes_present(D), get(node, "footprint_mb"), ylabel="peak memory (MB)")
        ax.set_title(node, loc="left")
    save(fig, os.path.join(a.out, "fig3_memory.png"), axes[0], ncol=4)

    # Fig 4 throughput vs concurrency
    T = [t for t in S["throughput"] if t["fn"] == a.throughput_fn] or S["throughput"]
    if T:
        fn_tp = T[0]["fn"]
        T = [t for t in T if t["fn"] == fn_tp]
        fig, axes = plt.subplots(1, len(nodes), figsize=(3.6 * len(nodes), 3.2), squeeze=False)
        brand(fig, f"Throughput vs. concurrency — {fn_tp}")
        for ax, node in zip(axes[0], nodes):
            for m in modes_present(T):
                pts = sorted((t["concurrency"], t["rps"]) for t in T if t["node"] == node and t["mode"] == m)
                if pts:
                    ax.plot(*zip(*pts), marker="o", ms=4, lw=2, color=COLORS[m], label=LABEL[m])
            cs = sorted({t["concurrency"] for t in T}); ax.set_xscale("log", base=2); ax.set_xticks(cs); ax.set_xticklabels([str(c) for c in cs]); ax.minorticks_off(); ax.set_xlabel("concurrent invocations"); ax.set_ylabel("invocations / s")
            ax.set_title(node, loc="left")
        axes[0][0].legend()
        save(fig, os.path.join(a.out, "fig4_throughput.png"), axes[0][0], ncol=4)

    # Fig 5 isolation overhead
    fig, axes = plt.subplots(len(nodes), 2, figsize=(7.2, 3.2 * len(nodes)), squeeze=False)
    brand(fig, "Isolation overhead — vs. native (left) and under a noisy neighbour (right)")
    for row, node in zip(axes, nodes):
        grouped_bars(row[0], fns, sandbox_modes, lambda m, fn: max((get(node, "sandbox_exec_overhead_pct")(m, fn) or 0), 0.1),
                     log=True, ylabel="% slower than native (log)")
        grouped_bars(row[1], fns, modes_present(D), get(node, "noisy_neighbour_slowdown_pct"), ylabel="% slowdown")
        for ax in row:
            ax.set_xticklabels([f.replace("_operation", "").replace("_serdes", "").replace("dynamic_", "")
                                for f in fns], rotation=35, ha="right", fontsize=7.5)
        row[0].set_title(node, loc="left")
    axes[0][1].legend()
    save(fig, os.path.join(a.out, "fig5_isolation.png"), axes[0][1], ncol=4)

    # Fig 6 artifact size
    fig, axes = per_node_fig(nodes, "Deployment artifact size (log scale)", height=2.8)
    for ax, node in zip(axes, nodes):
        grouped_bars(ax, fns, modes_present(D), get(node, "size_mb"), log=True, ylabel="size (MB)")
        ax.set_title(node, loc="left")
    save(fig, os.path.join(a.out, "fig6_size.png"), axes[0], ncol=4)

    # Fig 7 break-even model (measured parameters, median over functions)
    G = S["decision_guide"]
    if G:
        fig, axes = plt.subplots(1, len(nodes), figsize=(3.6 * len(nodes), 3.0), squeeze=False)
        brand(fig, "When does Wasm stop winning? Latency vs. function duration")
        for ax, node in zip(axes[0], nodes):
            g = [x for x in G if x["node"] == node]
            if not g:
                continue
            sc = sorted(x["container_startup_ms"] for x in g)[len(g) // 2]
            sw = sorted(x["wasm_startup_ms"] for x in g)[len(g) // 2]
            r = sorted(x["exec_ratio_wasm_over_container"] for x in g)[len(g) // 2]
            tmax = max(2000, (sc - sw) / (r - 1) * 2) if r > 1 else 2000
            ts = [tmax * i / 100 for i in range(101)]
            ax.plot(ts, [sc + t for t in ts], color=COLORS["docker-slim"], lw=2, label="Container (baseline)")
            ax.plot(ts, [sw + t * r for t in ts], color=COLORS["wasmtime-aot"], lw=2, label="Best Wasm runtime")
            if r > 1:
                ts_ = (sc - sw) / (r - 1)
                ax.axvline(ts_, color=INK2, lw=1, ls="--")
                ax.annotate(f"break-even ≈ {ts_:,.0f} ms", (ts_, sc + ts_), xytext=(8, -18),
                            textcoords="offset points", fontsize=8, color=SQUID)
            ax.set_xlabel("execution time in a container (ms)"); ax.set_ylabel("end-to-end latency (ms)")
            ax.set_title(node, loc="left")
        axes[0][0].legend()
        save(fig, os.path.join(a.out, "fig7_breakeven.png"), axes[0][0], ncol=2)

    # Table III — baseline vs proposed (per node, averaged over functions)
    lines = ["| Node | Approach | Cold start (ms) | p95 e2e (ms) | Memory (MB) | Throughput c=8 (inv/s) | Exec overhead vs native (%) | Artifact (MB) | Est. cost / 1M inv. ($) |",
             "|---|---|---|---|---|---|---|---|---|"]
    csv_rows = ["node,approach,startup_ms,p95_e2e_ms,memory_mb,rps_c8,exec_overhead_pct,artifact_mb,cost_per_million_usd"]

    def avg(node, mode, key, geo=False):
        v = [d.get(key) for d in D if d["node"] == node and d["mode"] == mode and d.get(key) is not None]
        if not v:
            return None
        if geo:
            v = [x for x in v if x > 0]
            return math.exp(sum(math.log(x) for x in v) / len(v)) if v else None
        return sum(v) / len(v)

    fmt = lambda v, p=1: "–" if v is None else f"{v:,.{p}f}"  # noqa: E731
    for node in nodes:
        vals = {}
        for mode, name in ((W.BASELINE, "Baseline: Docker slim"), (W.PROPOSED, "Proposed: Wasmtime AOT")):
            itype = next((r for r in PRICE_PER_HOUR if r in node), None)
            rps = avg(node, mode, "rps_c8")
            cost = (1e6 / rps) / 3600 * PRICE_PER_HOUR[itype] if rps and itype else None
            v = [avg(node, mode, "startup_ms", True), avg(node, mode, "p95_e2e_ms", True), avg(node, mode, "footprint_mb"),
                 rps, avg(node, mode, "sandbox_exec_overhead_pct"), avg(node, mode, "size_mb", True), cost]
            vals[mode] = v
            lines.append(f"| {node} | {name} | " + " | ".join(fmt(x, 3 if i == 6 else 1) for i, x in enumerate(v)) + " |")
            csv_rows.append(",".join([node, mode] + ["" if x is None else f"{x:.4f}" for x in v]))
        b, p = vals[W.BASELINE], vals[W.PROPOSED]
        imp = []
        for i, (x, y) in enumerate(zip(b, p)):
            if x is None or y is None or x == 0:
                imp.append("–")
            elif i == 4:
                imp.append(f"{y - x:+.1f} pp")
            else:
                imp.append(f"{(y / x - 1) * 100:+.0f} %")
        lines.append(f"| {node} | **Change** | " + " | ".join(imp) + " |")
    note = ("\nCold start, p95 and artifact size are geometric means over functions; memory, throughput and overhead are "
            "arithmetic means. Cost = (10^6 / throughput at concurrency 8) × on-demand hourly price ÷ 3600 — an estimate, "
            "the experiments themselves ran at $0 on the AWS Free plan.\n")
    open(os.path.join(a.out, "table3_baseline_vs_proposed.md"), "w").write("\n".join(lines) + "\n" + note)
    open(os.path.join(a.out, "table3_baseline_vs_proposed.csv"), "w").write("\n".join(csv_rows) + "\n")

    # Decision guide
    gl = ["| Node | Function | Best Wasm | Container start-up (ms) | Wasm start-up (ms) | Exec ratio Wasm/Container | Break-even (ms) | Winner today | Recommendation |",
          "|---|---|---|---|---|---|---|---|---|"]
    for g in G:
        gl.append(f"| {g['node']} | {g['fn']} | {g['best_wasm']} | {fmt(g['container_startup_ms'])} | {fmt(g['wasm_startup_ms'])} | "
                  f"{g['exec_ratio_wasm_over_container']:.2f} | {fmt(g['break_even_exec_ms'], 0) if g['break_even_exec_ms'] else '∞'} | "
                  f"{g['today_winner']} | {g['recommendation']} |")
    open(os.path.join(a.out, "decision_guide.md"), "w").write("\n".join(gl) + "\n")
    print("\n".join(lines)); print(note); print("\n".join(gl))
    print(f"\nFigures and tables written to {os.path.abspath(a.out)}")


if __name__ == "__main__":
    main()
