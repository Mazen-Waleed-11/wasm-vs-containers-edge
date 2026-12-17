# WebAssembly vs. Containers for Serverless Functions at the Edge — CS489 Phase 2

MSA University · Faculty of Computer Science · Supervised by Dr. Rabab Nabawy
Team: Mazen Waleed (244737) · Omar Ahmed Madani (238639) · Yahia Hamed (247993) · Saifaldin Kamel (256947)

We run the **same seven serverless functions** (ported from SeBS and FunctionBench) as
**native binaries**, **Docker containers** (baseline) and **WebAssembly modules** on Wasmtime and
WasmEdge (proposed), on two AWS EC2 nodes — a constrained "edge" node (t3.small, 2 GiB) and a larger "cloud" node (c7i-flex.large) —
and measure **cold start, memory, throughput, isolation overhead and artifact size**. Results flow
EC2 → S3 → Lambda → a live dashboard, and a break-even model turns them into a decision guide.

## Architecture (region eu-north-1 Stockholm) — diagram: `docs/architecture.drawio` / `docs/architecture_aws.png`

* **Benchmark tier** (default VPC, eu-north-1b + 1c): EC2 `t3.small` (edge) and `c7i-flex.large` (cloud), Amazon Linux 2023,
  20 GiB gp3 EBS, security group with **no inbound rules**, access through **Systems Manager Session Manager** (no SSH, no key pair).
* **Results pipeline**: `bench.py` → S3 `raw/` → S3 event → **Lambda** `wvc-processor` → `processed/` + dashboard bucket
  (S3 static website). Logs in CloudWatch.
* **Main stack (CloudFormation `cloud/cfn/wvc-stack.yaml`)**: custom VPC 10.20.0.0/16 with public + private subnets in 2 AZs,
  internet gateway, **S3 gateway endpoint** (no NAT); **Application Load Balancer** → **Auto Scaling group** (t3.micro, min 1 / max 4,
  CPU target 50 %) serving the seven functions as Wasmtime-AOT sandboxes per request; **ECR + ECS/Fargate** running the
  container baseline; least-privilege IAM roles; CloudWatch dashboard `WVC-Phase2`, 3 alarms, SNS e-mail.
  Step-by-step deployment: **`docs/DEPLOY.md`**.
* Cost control: AWS Budgets zero-spend alert; everything is covered by credits.

## Repository layout

| Path | What it is | Owner |
|---|---|---|
| `functions/` | Rust crate: 7 functions + `gen_inputs` (dataset generator). Same source → native, Docker, Wasm | Omar |
| `docker/` | `Dockerfile.slim` (baseline) and `Dockerfile.scratch` (optimised container) | Omar / Yahia |
| `scripts/bootstrap-ec2.sh` | EC2 user data: installs Docker, Rust, Wasmtime, WasmEdge, clones this repo | Mazen |
| `scripts/build-all.sh` | Builds every artifact + generates `/data` | Omar |
| `scripts/upload-dataset.sh` | Uploads inputs, artifacts and system info to S3 | Omar |
| `harness/bench.py` | Benchmark harness (stdlib only) → raw CSV → S3 | Yahia (containers) / Saif (Wasm) |
| `cloud/lambda/` | S3-triggered Lambda processor + shared statistics module | Mazen |
| `cloud/iam/` | IAM policies | Mazen |
| `analysis/analyze.py` | Figures (AWS style), Table III, decision guide | Saif |
| `dashboard/` | Live results page (S3 static website) | Mazen |
| `cloud/cfn/wvc-stack.yaml` | CloudFormation main stack (VPC, ALB, Auto Scaling, ECR/ECS, IAM, CloudWatch) | Mazen |
| `serving/wvc_server.py` | HTTP serving tier run by the Auto Scaling instances (fresh Wasmtime sandbox per request) | Mazen |
| `scripts/stage-serving.sh`, `scripts/loadtest.py` | stage serving artifacts to S3 · load test that shows scaling | Mazen |
| `docker/Dockerfile.fargate` | container baseline image for ECS/Fargate | Mazen |
| `docs/` | architecture diagram (draw.io + PNG), `DEPLOY.md` | Mazen |

## The functions

| Function | Origin | Category | Input |
|---|---|---|---|
| `dynamic_html` | SeBS 110.dynamic-html | web | generated (10,000 numbers) |
| `float_operation` | FunctionBench float_operation | CPU light | 2,000,000 iterations |
| `pagerank` | SeBS 501.graph-pagerank | memory | 20,000 nodes / 100,000 edges |
| `matmul` | FunctionBench matmul | CPU heavy | 384×384 f64 |
| `thumbnailer` | SeBS 210.thumbnailer | multimedia | `/data/image.jpg` 1280×720 |
| `json_serdes` | FunctionBench json_dumps_loads | parsing | `/data/sample.json` ~1.5 MB |
| `compression` | SeBS 311.compression | I/O + CPU | `/data/text.txt` 4 MB |

Each prints one JSON line `{"fn","exec_ms","checksum","cgroup_peak_kb"}`; `exec_ms` is timed inside the sandbox,
so the harness computes **start-up = end-to-end − exec**. Inputs are generated with a fixed seed, so every node
gets byte-identical data, and the checksum proves every technology did the same work.

## Execution modes

| Mode | Role | Command (per invocation, fresh sandbox) |
|---|---|---|
| `native` | reference (no isolation) | `artifacts/native/<fn>` |
| `docker-slim` | **baseline** | `docker run --rm --network none -v /data:/data:ro wvc/<fn>:slim` |
| `docker-scratch` | optimised container | same, `wvc/<fn>:scratch` |
| `wasmtime-jit` | Wasm, compile at start | `wasmtime run -C cache=n --dir /data <fn>.wasm` |
| `wasmtime-aot` | **proposed** | `wasmtime run --allow-precompiled --dir /data <fn>.cwasm` |
| `wasmedge-aot` | Wasm, second runtime | `wasmedge --run-mode=aot --dir /data:/data wasmedge-aot/<fn>.wasm` (since 0.17 AOT needs `--run-mode=aot`) |
| `wasmedge-interp` | optional | `wasmedge --run-mode=interpreter …` (max 5 reps — very slow) |

## Run it (on a node, via Session Manager)

```bash
sudo -i                                   # everything runs as root
tail -f /var/log/wvc-bootstrap.log        # wait for BOOTSTRAP-DONE (≈10 min after launch)
cd /opt/wvc && git pull
bash scripts/build-all.sh                 # ≈15–25 min on a 2-vCPU node (BUILD-DONE at the end)
bash scripts/upload-dataset.sh
python3 harness/bench.py --owner omar --experiments smoke          # every mode must print OK

# Baseline (Yahia)
python3 harness/bench.py --owner yahia --modes native,docker-slim,docker-scratch \
        --experiments coldstart,throughput,size --upload
python3 harness/bench.py --owner yahia --modes native,docker-slim,docker-scratch \
        --experiments isolation --reps 10 --upload
# Proposed (Saif)
python3 harness/bench.py --owner saif --modes wasmtime-jit,wasmtime-aot,wasmedge-aot \
        --experiments coldstart,throughput,size --upload
python3 harness/bench.py --owner saif --modes wasmtime-jit,wasmtime-aot,wasmedge-aot \
        --experiments isolation --reps 10 --upload
```
Long runs: start them inside `tmux` (`dnf install -y tmux; tmux new -s bench`) so a closed browser tab does not
kill them. Reattach with `tmux attach -t bench`.

## Analysis

```bash
pip3 install matplotlib
python3 analysis/analyze.py --s3 s3://<data-bucket>/raw/      # or --raw results/raw
ls analysis/out/      # fig2…fig7 PNGs, table3_baseline_vs_proposed.md, decision_guide.md
```

## CSV schema (the integration contract — do not change column names)

`run_id, timestamp, node, arch, instance_type, owner, experiment, mode, tech, fn, fn_class, rep, concurrency,
noisy, e2e_ms, exec_ms, startup_ms, rss_kb, cgroup_peak_kb, footprint_kb, throughput_rps, wall_ms, size_bytes,
exit_code, checksum, note`

* `footprint_kb` = memory of the whole sandbox for one invocation: max RSS of the process (native, Wasm runtimes —
  measured with GNU time) or the container cgroup `memory.peak` (Docker).
* Throughput rows: `rep=0`, `throughput_rps`, `wall_ms`, `e2e_ms` = median of the batch.

## Reproducibility

Seeds: workload generator 2026 / per-function fixed seeds; harness shuffle seed 2026 (`--seed`).
30 repetitions per (mode, function) for cold start (first one reported separately as `first_cold`),
10 for isolation, 40 invocations per concurrency level for throughput. Node names (must match exactly): `edge-x86-t3.small` and `cloud-x86-c7i-flex.large`.
Tool versions are recorded by
`bench.py --experiments sysinfo` and uploaded with the dataset.
