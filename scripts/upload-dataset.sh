#!/bin/bash
# Uploads the input dataset + built artifacts of THIS node to S3.
#   sudo bash /opt/wvc/scripts/upload-dataset.sh
set -euo pipefail
source /etc/wvc.env
aws s3 sync /data                       s3://$WVC_BUCKET/dataset/inputs/
aws s3 sync /opt/wvc/artifacts          s3://$WVC_BUCKET/artifacts/$WVC_NODE/
python3 /opt/wvc/harness/bench.py --experiments sysinfo --upload
echo "Uploaded. Check: aws s3 ls s3://$WVC_BUCKET/ --recursive | head"
