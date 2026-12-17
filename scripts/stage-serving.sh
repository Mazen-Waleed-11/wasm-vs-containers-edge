#!/bin/bash
# Run ONCE on the edge node (as root) BEFORE creating the CloudFormation stack.
# Copies what the Auto Scaling instances need into s3://$WVC_BUCKET/serving/ :
#   the Wasmtime runtime, the 7 portable .wasm modules, the input dataset and the HTTP server.
# The instances AOT-compile the .wasm into .cwasm on their own CPU at boot (so the AOT code always matches the host).
#   sudo bash /opt/wvc/scripts/stage-serving.sh
set -euo pipefail
source /etc/wvc.env
S=s3://$WVC_BUCKET/serving
aws s3 cp   /usr/local/bin/wasmtime                $S/wasmtime
aws s3 sync /opt/wvc/artifacts/wasm                $S/wasm/   --exclude "*" --include "*.wasm"
aws s3 sync /data                                  $S/inputs/
aws s3 cp   /opt/wvc/serving/wvc_server.py         $S/wvc_server.py
aws s3 ls   $S/ --recursive
echo "STAGE-DONE $(date -Is)"
