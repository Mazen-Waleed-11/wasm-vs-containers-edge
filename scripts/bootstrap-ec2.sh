#!/bin/bash
# =====================================================================
#  EC2 USER DATA  —  paste this whole file into "Advanced details →
#  User data" when launching each instance (Amazon Linux 2023).
#  Edit the 3 variables below first. Progress log: /var/log/wvc-bootstrap.log
# =====================================================================
WVC_NODE="CHANGE-ME"          # edge-x86-t3.small   or   cloud-x86-c7i-flex.large  (keep exactly these names)
WVC_BUCKET="CHANGE-ME"        # e.g. wvc-data-244737
REPO_URL="CHANGE-ME"          # e.g. https://github.com/<user>/wasm-vs-containers-edge.git
# ---------------------------------------------------------------------
exec > >(tee -a /var/log/wvc-bootstrap.log) 2>&1
set -x
export HOME=/root
echo "WVC_NODE=$WVC_NODE"     >  /etc/wvc.env
echo "WVC_BUCKET=$WVC_BUCKET" >> /etc/wvc.env

# 2 GB swap so Rust compilation never runs out of memory on a 2 GB instance
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile swap swap defaults 0 0' >> /etc/fstab

dnf install -y time tmux docker git gcc tar gzip xz python3 python3-pip
systemctl enable --now docker

# Rust + WebAssembly target
curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
source /root/.cargo/env
rustup target add wasm32-wasip1

# WebAssembly runtimes
curl -sSf https://wasmtime.dev/install.sh | bash
curl -sSf https://raw.githubusercontent.com/WasmEdge/WasmEdge/master/utils/install_v2.sh | bash
ln -sf /root/.wasmtime/bin/wasmtime /usr/local/bin/wasmtime

# Python libs for analysis (only needed on one node, harmless on both)
pip3 install matplotlib boto3 >/dev/null 2>&1 || true

# Project code + dataset directory (same path /data in every sandbox)
git clone "$REPO_URL" /opt/wvc
mkdir -p /data
echo "BOOTSTRAP-DONE $(date -Is)"
