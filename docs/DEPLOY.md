# Deploying the WVC main stack (CloudFormation) — step by step

Region **eu-north-1 (Stockholm)**. Everything stays inside the account's credits; $0 is billed.
Never paste passwords or access keys anywhere: the nodes and services use IAM roles only.

## 0. What the stack `wvc-main` creates (`cloud/cfn/wvc-stack.yaml`)

| Area | Resources |
|---|---|
| Network | `wvc-vpc` 10.20.0.0/16 · 2 public + 2 private subnets in eu-north-1b / 1c · internet gateway · public and private route tables · **S3 gateway endpoint** (private subnets have no internet route and no NAT) |
| Security groups | `wvc-alb-sg` (80 from internet, out only to 8080 in the VPC) · `wvc-app-sg` (8080 only from the ALB SG) · `wvc-fargate-sg` (no inbound) |
| Compute / scaling | launch template `wvc-serving-lt` (AL2023, t3.micro, encrypted gp3, IMDSv2, detailed monitoring) · Auto Scaling group `wvc-serving-asg` (min 1, max 4, private subnets in 2 AZs, CPU target tracking 50 %) · Application Load Balancer `wvc-alb` + target group (health check `/health`) |
| Containers (bonus) | ECR `wvc-functions` · ECS cluster `wvc-cluster` (Fargate) · task definition `wvc-fargate-bench` · log group `/wvc/fargate` |
| IAM | `wvc-serving-role` (read `serving/` only) · `wvc-processor-role` (dedicated Lambda role) · `wvc-fargate-exec-role` · extra policy on the existing `wvc-ec2-role` (push to ECR, run the task, read its logs) |
| Monitoring | CloudWatch dashboard `WVC-Phase2` · alarms `wvc-serving-high-cpu`, `wvc-no-healthy-targets`, `wvc-processor-errors` · SNS topic `wvc-alarms` (e-mail) |
| Optional | `DeployBenchmarkNodes=true` re-creates the edge + cloud benchmark nodes from scratch (reproducibility); keep `false` |

## 1. Stage the serving artifacts (edge node, once)

EC2 → start `wvc-edge-x86` → Connect → Session Manager:
```bash
sudo -i
cd /opt/wvc && git pull
bash scripts/stage-serving.sh          # ends with STAGE-DONE
```

## 2. Create the stack

CloudFormation → **Create stack → With new resources** → Upload `cloud/cfn/wvc-stack.yaml` → name **`wvc-main`**
→ keep the defaults, put your e-mail in `AlertEmail` → Next → Next → tick
*"I acknowledge that AWS CloudFormation might create IAM resources with custom names"* → **Submit**.
Wait for `CREATE_COMPLETE` (≈ 5–8 min). Confirm the SNS e-mail. Open the **Outputs** tab: it holds every URL and command below.

Check: open `ServingUrl` → the page shows the instance ID and Availability Zone. `/fn/thumbnailer` returns JSON.

## 3. Container baseline on ECS / Fargate (bonus C1)

On the edge node (as root):
```bash
cd /opt/wvc
ACC=$(aws sts get-caller-identity --query Account --output text)
REG=$ACC.dkr.ecr.eu-north-1.amazonaws.com
docker build -f docker/Dockerfile.fargate -t $REG/wvc-functions:latest .
aws ecr get-login-password --region eu-north-1 | docker login --username AWS --password-stdin $REG
docker push $REG/wvc-functions:latest
# then paste the RunFargateTaskCommand from the stack Outputs
```
ECS → Clusters → `wvc-cluster` → Tasks (Stopped, exit code 0) · CloudWatch → Log groups → `/wvc/fargate` (`WVC-FARGATE` lines).

## 4. Scaling under load (B6)

```bash
tmux new -s load
# paste the LoadTestCommand from the stack Outputs (12 minutes, concurrency 24, function matmul)
```
Within a few minutes CPU passes 50 %, the target-tracking alarm fires and the group grows from 1 instance to 2–4
in both AZs (the printout shows `instances` and `inService` rising). After the load stops it scales back in to 1.
Evidence: EC2 → Auto Scaling groups → `wvc-serving-asg` → **Activity**; CloudWatch dashboard `WVC-Phase2`.

## 5. Hardening of the existing resources

* S3 `wvc-data-244737` → Properties → **Bucket Versioning → Enable**; Permissions → Block Public Access = **On**.
* Lambda `wvc-processor` → Configuration → Permissions → Edit → existing role **`wvc-processor-role`** → Save.
* IAM → Users: one user per team member (group `wvc-team`, see `cloud/iam/teammate-group-policies.md`).

## 6. Clean-up (after the discussion)

CloudFormation → `wvc-main` → **Delete** (removes everything in the table above, ECR images included).
Stop both benchmark nodes.
