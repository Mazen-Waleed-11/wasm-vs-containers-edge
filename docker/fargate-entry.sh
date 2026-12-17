#!/bin/bash
# Runs inside the Fargate task: generate the seeded inputs, then run every function REPS times.
# Each line "WVC-FARGATE {...}" goes to CloudWatch Logs (/wvc/fargate) via the awslogs driver.
set -u
/opt/fns/gen_inputs /data >/dev/null
echo "WVC-FARGATE-START $(date -Is) reps=$REPS"
for fn in float_operation matmul json_serdes dynamic_html thumbnailer compression pagerank; do
  for rep in $(seq 1 "$REPS"); do
    t0=$(date +%s%N); out=$(/opt/fns/$fn | tail -n 1); t1=$(date +%s%N)
    e2e=$(awk -v a="$t0" -v b="$t1" 'BEGIN{printf "%.3f", (b-a)/1e6}')
    echo "WVC-FARGATE {\"platform\":\"ecs-fargate\",\"fn\":\"$fn\",\"rep\":$rep,\"e2e_ms\":$e2e,\"result\":$out}"
  done
done
echo "WVC-FARGATE-DONE $(date -Is)"
