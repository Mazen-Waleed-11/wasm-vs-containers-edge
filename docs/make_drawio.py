#!/usr/bin/env python3
"""Generates docs/architecture.drawio: the WVC deployment, drawn with the official draw.io AWS 4 shapes."""
import html, sys

cells, edges = [], []
_id = [10]


def nid():
    _id[0] += 1
    return f"c{_id[0]}"


def esc(s):
    return html.escape(s, quote=True)


GROUP = ("points=[[0,0],[0.25,0],[0.5,0],[0.75,0],[1,0],[1,0.25],[1,0.5],[1,0.75],[1,1],[0.75,1],[0.5,1],[0.25,1],[0,1],"
         "[0,0.75],[0,0.5],[0,0.25]];outlineConnect=0;gradientColor=none;html=1;whiteSpace=wrap;fontSize=13;fontStyle=1;"
         "container=0;pointerEvents=0;collapsible=0;recursiveResize=0;shape=mxgraph.aws4.group;verticalAlign=top;"
         "align=left;spacingLeft=30;")
STY = {
    "cloud": GROUP + "grIcon=mxgraph.aws4.group_aws_cloud_alt;strokeColor=#232F3E;fillColor=none;fontColor=#232F3E;dashed=0;",
    "region": GROUP + "grIcon=mxgraph.aws4.group_region;strokeColor=#00A4A6;fillColor=none;fontColor=#147EBA;dashed=1;",
    "vpc": GROUP + "grIcon=mxgraph.aws4.group_vpc2;strokeColor=#8C4FFF;fillColor=none;fontColor=#8C4FFF;dashed=0;",
    "pub": GROUP + "grIcon=mxgraph.aws4.group_security_group;grStroke=0;strokeColor=#7AA116;fillColor=#F2F6E8;fontColor=#248814;dashed=0;fontStyle=0;fontSize=12;",
    "priv": GROUP + "grIcon=mxgraph.aws4.group_security_group;grStroke=0;strokeColor=#00A4A6;fillColor=#E6F6F7;fontColor=#147EBA;dashed=0;fontStyle=0;fontSize=12;",
    "az": "fillColor=none;strokeColor=#147EBA;dashed=1;verticalAlign=top;fontStyle=0;fontColor=#147EBA;whiteSpace=wrap;html=1;fontSize=13;",
    "sg": "fillColor=none;strokeColor=#DD3522;verticalAlign=top;fontStyle=0;fontColor=#DD3522;whiteSpace=wrap;html=1;fontSize=11;spacingTop=-2;",
    "asg": GROUP.replace("shape=mxgraph.aws4.group;", "shape=mxgraph.aws4.groupCenter;").replace("align=left;spacingLeft=30;", "align=center;spacingTop=25;")
           + "grIcon=mxgraph.aws4.group_auto_scaling_group;grStroke=1;strokeColor=#D86613;fillColor=none;fontColor=#D86613;dashed=1;fontStyle=1;fontSize=12;",
    "band": "rounded=1;arcSize=4;fillColor=#FAFAFA;strokeColor=#AAB7B8;dashed=1;verticalAlign=top;align=left;spacingLeft=12;fontColor=#545B64;fontSize=12;fontStyle=1;whiteSpace=wrap;html=1;",
    "note": "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=top;whiteSpace=wrap;fontSize=11;fontColor=#232F3E;",
}
ICON = ("sketch=0;outlineConnect=0;fontColor=#232F3E;gradientColor=none;strokeColor=none;dashed=0;verticalLabelPosition=bottom;"
        "verticalAlign=top;align=center;html=1;fontSize=11;fontStyle=0;aspect=fixed;pointerEvents=1;whiteSpace=nowrap;")
RES = ("sketch=0;outlineConnect=0;fontColor=#232F3E;gradientColor=none;strokeColor=#ffffff;dashed=0;verticalLabelPosition=bottom;"
       "verticalAlign=top;align=center;html=1;fontSize=11;fontStyle=0;aspect=fixed;whiteSpace=nowrap;shape=mxgraph.aws4.resourceIcon;")
COL = {"compute": "#ED7100", "storage": "#7AA116", "net": "#8C4FFF", "mgmt": "#E7157B", "sec": "#DD344C", "app": "#E7157B", "cost": "#7AA116", "gen": "#232F3E"}


def box(kind, x, y, w, h, label):
    i = nid(); cells.append((i, STY[kind], label, x, y, w, h)); return i


def res(name, color, x, y, label, s=56):
    i = nid(); cells.append((i, RES + f"fillColor={COL[color]};resIcon=mxgraph.aws4.{name};", label, x, y, s, s)); return i


def ico(name, color, x, y, label, w=48, h=48):
    i = nid(); cells.append((i, ICON + f"fillColor={COL[color]};shape=mxgraph.aws4.{name};", label, x, y, w, h)); return i


def edge(a, b, label="", style="", pts=None, dashed=False):
    i = nid()
    st = ("edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;endFill=1;strokeColor=#232F3E;strokeWidth=1.6;"
          "fontSize=11;fontColor=#232F3E;labelBackgroundColor=#FFFFFF;" + ("dashed=1;" if dashed else "") + style)
    edges.append((i, st, label, a, b, pts or []))
    return i


def num(n):
    return f'<b style="background:#FF9900;color:#232F3E;border-radius:9px;padding:0 5px">{n}</b> '


# ------------------------------------------------------------------ layout
W, H = 1900, 1330
title = nid(); cells.append((title, "text;html=1;align=left;verticalAlign=top;fontSize=20;fontStyle=1;fontColor=#232F3E;whiteSpace=wrap;",
                             "WVC — WebAssembly vs Containers for Serverless Functions at the Edge · AWS architecture (CS489 Team 11)", 20, 10, 1400, 30))

team = ico("users", "gen", 40, 392, "Project team<br>(4 IAM users)", 56, 56)
clients = ico("users", "gen", 1597, 40, "Clients / examiners (browser, load test)", 52, 52)
viewers = ico("users", "gen", 40, 905, "Dashboard viewers<br>(browser)", 56, 56)

box("cloud", 160, 120, 1720, 1190, "AWS Cloud")
box("region", 185, 160, 1675, 1130, "Region eu-north-1 (Stockholm)")

# ---------------- default VPC: benchmark tier
box("vpc", 215, 215, 545, 585, "Default VPC 172.31.0.0/16 — benchmark tier")
igw0 = ico("internet_gateway", "net", 690, 190, "", 50, 50)
cells.append((nid(), STY["note"] + "align=right;", "Internet gateway<br>(default)", 570, 168, 112, 34))
box("az", 235, 265, 245, 515, "Availability Zone eu-north-1b")
box("az", 497, 265, 245, 515, "Availability Zone eu-north-1c")
box("pub", 250, 300, 215, 465, "Public subnet (default)")
box("pub", 512, 300, 215, 465, "Public subnet (default)")
sg_c = box("sg", 265, 345, 185, 200, "Security group wvc-sg<br>(no inbound rules)")
sg_e = box("sg", 527, 345, 185, 200, "Security group wvc-sg<br>(no inbound rules)")
cloudnode = ico("instance2", "compute", 333, 395, "<b>wvc-cloud-x86</b><br>c7i-flex.large · AL2023<br>Docker · Wasmtime · WasmEdge")
edgenode = ico("instance2", "compute", 595, 395, "<b>wvc-edge-x86</b><br>t3.small (edge) · AL2023<br>Docker · Wasmtime · WasmEdge")
res("elastic_block_store", "storage", 385, 600, "EBS gp3<br>20 GiB", 40)
res("elastic_block_store", "storage", 647, 600, "EBS gp3<br>20 GiB", 40)

# ---------------- wvc-vpc: serving + container tier (CloudFormation)
box("vpc", 800, 215, 1030, 585, "wvc-vpc 10.20.0.0/16 — serving &amp; container tier (CloudFormation stack wvc-main)")
igw1 = ico("internet_gateway", "net", 1598, 190, "", 50, 50)
cells.append((nid(), STY["note"], "Internet gateway wvc-igw<br>public route 0.0.0.0/0", 1654, 196, 170, 34))
box("az", 822, 265, 370, 515, "Availability Zone eu-north-1b")
box("az", 1438, 265, 370, 515, "Availability Zone eu-north-1c")
box("pub", 837, 300, 340, 175, "Public subnet 10.20.1.0/24")
box("pub", 1453, 300, 340, 175, "Public subnet 10.20.2.0/24")
box("priv", 837, 495, 340, 270, "Private subnet 10.20.11.0/24 (no internet route)")
box("priv", 1453, 495, 340, 270, "Private subnet 10.20.12.0/24 (no internet route)")
box("sg", 880, 338, 190, 125, "wvc-fargate-sg (no inbound)")
fargate = ico("ecs_task", "compute", 956, 372, "Fargate task wvc-fargate-bench", 37, 48)
albsg = box("sg", 1203, 300, 228, 150, "Security group wvc-alb-sg<br>(HTTP 80 from internet)")
cells[-1] = (cells[-1][0], cells[-1][1] + "verticalAlign=bottom;spacingBottom=4;",) + cells[-1][2:]
alb = ico("application_load_balancer", "net", 1222, 350, "<b>Application<br>Load Balancer</b><br>wvc-alb · 2 AZs", 56, 56)
cells[-1] = (cells[-1][0], cells[-1][1] + "labelPosition=right;verticalLabelPosition=middle;align=left;verticalAlign=middle;spacingLeft=4;",) + cells[-1][2:]
box("asg", 860, 555, 915, 195, "Auto Scaling group wvc-serving-asg<br>min 1 / max 4 · CPU target 50%")
box("sg", 900, 600, 220, 130, "wvc-app-sg (8080 from ALB only)")
box("sg", 1515, 600, 220, 130, "wvc-app-sg (8080 from ALB only)")
inst_a = ico("instance2", "compute", 986, 640, "t3.micro · Wasmtime AOT")
inst_b = ico("instance2", "compute", 1601, 640, "t3.micro · Wasmtime AOT")
gwep = ico("endpoints", "net", 1290, 760, "", 50, 50)
cells.append((nid(), STY["note"], "<b>S3 gateway endpoint</b><br>(private route table)", 1346, 770, 150, 34))

# ---------------- regional services
box("band", 215, 845, 1615, 420, "Regional and global services")
dash = res("s3", "storage", 260, 905, "<b>S3 wvc-dash-244737</b><br>static website (dashboard)")
lam = res("lambda", "compute", 520, 905, "<b>Lambda wvc-processor</b><br>Python 3.12 · arm64<br>role wvc-processor-role")
data = res("s3", "storage", 800, 905, "<b>S3 wvc-data-244737</b><br>private · Block Public Access · versioned<br>dataset/ artifacts/ raw/ processed/<br>serving/ loadtest/")
ecr = res("ecr", "compute", 1010, 905, "<b>ECR wvc-functions</b><br>container image")
ecs = res("ecs", "compute", 1220, 905, "<b>ECS cluster wvc-cluster</b><br>Fargate capacity")
cw = res("cloudwatch_2", "mgmt", 1530, 905, "<b>CloudWatch</b><br>dashboard WVC-Phase2<br>Logs · 3 alarms")
sns = res("sns", "app", 1730, 905, "<b>SNS wvc-alarms</b><br>e-mail")
iam = res("identity_and_access_management", "sec", 300, 1110, "<b>IAM</b><br>1 user per member · roles: wvc-ec2-role,<br>wvc-serving-role, wvc-processor-role,<br>wvc-fargate-exec-role")
ssm = res("systems_manager", "mgmt", 580, 1110, "<b>Systems Manager</b><br>Session Manager<br>(no SSH, no key pair)")
cfn = res("cloudformation", "mgmt", 830, 1110, "<b>CloudFormation</b><br>stack wvc-main")
bud = res("cost_management", "cost", 1060, 1110, "<b>AWS Budgets</b><br>wvc-zero-spend alert")

# ---------------- flows
edge(team, cloudnode, num(1) + "Session Manager (no SSH)", style="exitX=1;exitY=0.5;entryX=0;entryY=0.5;", dashed=True)
edge(sg_c, data, "", style="exitX=0.3;exitY=1;entryX=0;entryY=0.5;", pts=[(320, 815), (770, 815), (770, 933)])
edge(sg_e, data, num(2) + "CSV → raw/", style="exitX=0.3;exitY=1;entryX=0;entryY=0.5;", pts=[(582, 815), (770, 815), (770, 933)])
edge(data, lam, num(3) + "S3 event", style="exitX=0;exitY=0.75;entryX=1;entryY=0.75;")
edge(lam, dash, num(4) + "summary.json", style="exitX=0;exitY=0.5;entryX=1;entryY=0.5;")
edge(viewers, dash, num(5) + "HTTP", style="exitX=1;exitY=0.5;entryX=0;entryY=0.5;")
edge(clients, igw1, num(6) + "HTTP :80", style="exitX=0.5;exitY=1;entryX=0.5;entryY=0;labelPosition=right;align=left;")
edge(igw1, alb, "", style="exitX=0.5;exitY=1;entryX=0.5;entryY=0;", pts=[(1623, 282), (1250, 282)])
edge(alb, inst_a, num(7) + ":8080", style="exitX=0.25;exitY=1;entryX=0.5;entryY=0;", pts=[(1236, 485), (1010, 485)])
edge(alb, inst_b, ":8080", style="exitX=0.75;exitY=1;entryX=0.5;entryY=0;", pts=[(1264, 485), (1625, 485)])
edge(gwep, inst_a, num(8) + "Wasm modules + inputs from S3", style="exitX=0;exitY=0.5;entryX=1;entryY=0.5;", pts=[(1150, 785), (1150, 664)])
edge(gwep, inst_b, "", style="exitX=1;exitY=0.5;entryX=0;entryY=0.5;", pts=[(1495, 785), (1495, 664)])
edge(data, gwep, "", style="exitX=1;exitY=0;entryX=0.5;entryY=1;", pts=[(856, 872), (1315, 872)], dashed=True)
edge(edgenode, ecr, num(9) + "docker push", style="exitX=1;exitY=0.5;entryX=0.5;entryY=0;", pts=[(785, 419), (785, 835), (1038, 835)])
edge(ecs, fargate, num(10) + "run task (pulls image)", style="exitX=0.5;exitY=0;entryX=0;entryY=0.5;", pts=[(1248, 855), (812, 855), (812, 396)], dashed=True)
edge(cw, None, "", pts=[])
edges.pop()
asg_id = [c for c in cells if c[2].startswith("Auto Scaling group wvc")][0][0]
edge(cw, asg_id, num(11) + "target tracking scale-out / in", style="exitX=0.5;exitY=0;entryX=0.763;entryY=1;", dashed=True)
edge(cw, sns, num(12) + "alarm", style="exitX=1;exitY=0.5;entryX=0;entryY=0.5;")

legend = ("<b>Data flows</b><br>"
          "1 Team opens shells via Session Manager (no inbound port, no SSH key)<br>"
          "2 Benchmark nodes upload raw CSVs to S3 raw/<br>"
          "3 S3 ObjectCreated event invokes the Lambda processor<br>"
          "4 Lambda writes processed/ and the dashboard's summary.json (logs → CloudWatch)<br>"
          "5 Anyone views the live dashboard (S3 static website)<br>"
          "6–7 Clients → internet gateway → ALB → instances in private subnets, port 8080 only<br>"
          "8 Private instances fetch Wasm modules + inputs from S3 through the gateway endpoint (no NAT)<br>"
          "9–10 Container baseline image pushed to ECR and run as a Fargate task (logs → CloudWatch)<br>"
          "11 CloudWatch target tracking scales the Auto Scaling group; 12 alarms e-mail via SNS")
cells.append((nid(), STY["note"] + "fontSize=11;", legend, 1290, 1075, 530, 180))


def geo(x, y, w, h):
    return f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/>'


out = ['<mxfile host="drawio" version="24.0.0"><diagram id="wvc" name="WVC architecture">'
       f'<mxGraphModel dx="1600" dy="1000" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" '
       f'pageScale="1" pageWidth="{W}" pageHeight="{H}" background="#FFFFFF" math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>']
for i, st, lab, x, y, w, h in cells:
    out.append(f'<mxCell id="{i}" value="{esc(lab)}" style="{esc(st)}" vertex="1" parent="1">{geo(x, y, w, h)}</mxCell>')
for i, st, lab, a, b, pts in edges:
    pp = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in pts)
    arr = f'<Array as="points">{pp}</Array>' if pts else ""
    out.append(f'<mxCell id="{i}" value="{esc(lab)}" style="{esc(st)}" edge="1" parent="1" source="{a}" target="{b}">'
               f'<mxGeometry relative="1" as="geometry">{arr}</mxGeometry></mxCell>')
out.append("</root></mxGraphModel></diagram></mxfile>")
open(sys.argv[1], "w").write("".join(out))
print("written", sys.argv[1], len(cells), "shapes", len(edges), "edges")
