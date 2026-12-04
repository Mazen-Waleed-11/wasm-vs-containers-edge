#!/bin/bash
# Builds EVERY artifact for this node:  native, Docker (slim + scratch), Wasm, Wasmtime AOT, WasmEdge AOT
# and generates the input dataset in /data.   Run:  sudo bash /opt/wvc/scripts/build-all.sh
set -euo pipefail
export HOME=/root; source /root/.cargo/env
cd /opt/wvc
FNS="float_operation matmul json_serdes dynamic_html thumbnailer compression pagerank"
A=/opt/wvc/artifacts; mkdir -p $A/native $A/wasm $A/cwasm $A/wasmedge-aot
WASMEDGE=/root/.wasmedge/bin/wasmedge; export LD_LIBRARY_PATH=/root/.wasmedge/lib

echo "== 1/5 native build";            (cd functions && cargo build --release)
echo "== 2/5 wasm32-wasip1 build";     (cd functions && cargo build --release --target wasm32-wasip1)
for f in $FNS; do
  cp functions/target/release/$f                      $A/native/$f
  cp functions/target/wasm32-wasip1/release/$f.wasm   $A/wasm/$f.wasm
done
echo "== 3/5 AOT compilation (Wasmtime .cwasm, WasmEdge universal wasm)"
for f in $FNS; do
  wasmtime compile $A/wasm/$f.wasm -o $A/cwasm/$f.cwasm
  $WASMEDGE compile $A/wasm/$f.wasm $A/wasmedge-aot/$f.wasm
done
echo "== 4/5 Docker images (slim + scratch)"
for f in $FNS; do
  docker build -q -f docker/Dockerfile.slim    --build-arg FN=$f -t wvc/$f:slim    .
  docker build -q -f docker/Dockerfile.scratch --build-arg FN=$f -t wvc/$f:scratch .
done
echo "== 5/5 dataset -> /data";  $A/native/gen_inputs /data 2>/dev/null || functions/target/release/gen_inputs /data
ls -la $A/* /data; docker images | grep wvc
echo "BUILD-DONE $(date -Is)"
