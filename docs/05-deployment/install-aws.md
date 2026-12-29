# Installing Keeper / Docket on Amazon Web Services (AWS)

This guide walks through a complete, end-to-end installation of the **Portable Stack** (`docket-portable` Python/FastAPI + `keeper-portable` Python/Flask + `keeper-web`) on **Amazon EC2 (Ubuntu 24.04 + Docker Compose)** backed by **Amazon RDS for PostgreSQL 16** and **Anthropic Claude** (per [ADR-001](../02-architecture/ADR-001-two-stack.md)).

It is written for running a real test installation from scratch and tearing it down cleanly afterward.

---

## Architecture Deployed

```
Internet (HTTP :3001 or HTTPS via ALB/Caddy)
   │
   ▼
┌────────────────────────────────────────────────────────┐
│  Amazon EC2 (Ubuntu 24.04 + Docker Compose)            │
│                                                        │
│  [ keeper-web :3001 ]  (exposed to your IP / ALB)      │
│     ├──► [ docket-portable :57528 ] ───────────────────┼──► Amazon RDS for PostgreSQL 16
│     └──► [ keeper-portable :3000  ] ──► Anthropic API  │     (private SG: port 5432 from EC2 only)
│               │         └──► SQLite staging (/data)    │
│               ▲                                        │
│       Slack Events API (optional POST /slack/events)   │
└────────────────────────────────────────────────────────┘
```

---

## Prerequisites

1. **AWS account** with permissions to create EC2 instances, Security Groups, and RDS PostgreSQL databases.
2. **An SSH key pair** in your chosen AWS region (e.g. `us-east-1` or `us-east-2`).
3. **Anthropic API key** (`ANTHROPIC_API_KEY`) for commitment extraction (`claude-sonnet-4-6`).
4. **Optional:** Slack app tokens (`SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET`) if testing Slack intake (see [src/keeper-portable/SLACK.md](../../src/keeper-portable/SLACK.md)).
5. **AWS CLI (`aws`)** configured (`aws configure`), **or** follow the equivalent steps in the AWS Management Console.

---

## Step 1 — Create Security Groups

> **PowerShell tip:** Run all steps in the **same** PowerShell terminal (or if you split steps into separate `.ps1` files, dot-source them with `. .\AWS-Step1.ps1` so variables persist across scripts).

Run in **PowerShell** (or create the two Security Groups in **EC2 → Security Groups**):

```powershell
$REGION = "us-east-2"
$VPC_ID = aws ec2 describe-vpcs --region $REGION --filters "Name=isDefault,Values=true" --query "Vpcs[0].VpcId" --output text
$MY_IP  = (Invoke-RestMethod -Uri "https://api.ipify.org").Trim()

# 1. EC2 Security Group: allow SSH (22) and keeper-web (3001) + keeper API (3000) from YOUR IP only
$EC2_SG = aws ec2 create-security-group `
  --region $REGION `
  --group-name keeper-docket-ec2-sg `
  --description "Keeper/Docket EC2 test install" `
  --vpc-id $VPC_ID `
  --query GroupId --output text

aws ec2 authorize-security-group-ingress --region $REGION --group-id $EC2_SG --protocol tcp --port 22   --cidr "$MY_IP/32"
aws ec2 authorize-security-group-ingress --region $REGION --group-id $EC2_SG --protocol tcp --port 3001 --cidr "$MY_IP/32"
aws ec2 authorize-security-group-ingress --region $REGION --group-id $EC2_SG --protocol tcp --port 3000 --cidr "$MY_IP/32"

# 2. RDS Security Group: allow PostgreSQL (5432) ONLY from the EC2 Security Group
$RDS_SG = aws ec2 create-security-group `
  --region $REGION `
  --group-name keeper-docket-rds-sg `
  --description "Keeper/Docket RDS PostgreSQL" `
  --vpc-id $VPC_ID `
  --query GroupId --output text

aws ec2 authorize-security-group-ingress `
  --region $REGION `
  --group-id $RDS_SG `
  --protocol tcp --port 5432 `
  --source-group $EC2_SG
```

---

## Step 2 — Provision Amazon RDS for PostgreSQL 16

> **5-Minute Zero-RDS Shortcut:** If you want to test on EC2 without waiting ~5 minutes for RDS provisioning, skip Step 2 and pass `--profile local-db` in Step 4 (`docker compose -f docker-compose.portable.yml --profile local-db up -d --build`) to run PostgreSQL 16 in a container on EC2.

Create a Free-Tier-eligible `db.t4g.micro` PostgreSQL 16 instance:

```powershell
$REGION  = "us-east-2"
$RDS_SG  = aws ec2 describe-security-groups --region $REGION --filters "Name=group-name,Values=keeper-docket-rds-sg" --query "SecurityGroups[0].GroupId" --output text
$DB_ID   = "docket-portable-test"
$DB_USER = "docket"
$DB_PASS = "ChangeMeStrongPass2026"   # Alphanumeric only avoids URL-encoding hassles

aws rds create-db-instance `
  --region $REGION `
  --db-instance-identifier $DB_ID `
  --db-instance-class db.t4g.micro `
  --engine postgres `
  --engine-version 16 `
  --allocated-storage 20 `
  --db-name docket `
  --master-username $DB_USER `
  --master-user-password $DB_PASS `
  --vpc-security-group-ids $RDS_SG `
  --no-publicly-accessible `
  --backup-retention-period 0

Write-Host "Waiting for RDS instance to become available (~4-6 minutes)..."
aws rds wait db-instance-available --region $REGION --db-instance-identifier $DB_ID

$RDS_HOST = aws rds describe-db-instances `
  --region $REGION `
  --db-instance-identifier $DB_ID `
  --query "DBInstances[0].Endpoint.Address" --output text
Write-Host "RDS Endpoint: $RDS_HOST"
```

---

## Step 3 — Launch EC2 Instance & Install Docker

Launch an **Ubuntu 24.04 LTS** `t3.small` instance (2 vCPU / 2 GB RAM — comfortable for building and running all 3 Python containers):

```powershell
$REGION   = "us-east-2"
$EC2_SG   = aws ec2 describe-security-groups --region $REGION --filters "Name=group-name,Values=keeper-docket-ec2-sg" --query "SecurityGroups[0].GroupId" --output text
$KEY_NAME = "<your-aws-keypair-name>"
$AMI_ID   = aws ssm get-parameter `
  --region $REGION `
  --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id `
  --query Parameter.Value --output text

$INSTANCE_ID = aws ec2 run-instances `
  --region $REGION `
  --image-id $AMI_ID `
  --instance-type t3.small `
  --key-name $KEY_NAME `
  --security-group-ids $EC2_SG `
  --block-device-mappings "DeviceName=/dev/sda1,Ebs={VolumeSize=20,VolumeType=gp3}" `
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=keeper-docket-test}]" `
  --query "Instances[0].InstanceId" --output text

aws ec2 wait instance-running --region $REGION --instance-ids $INSTANCE_ID

$EC2_IP = aws ec2 describe-instances `
  --region $REGION `
  --instance-ids $INSTANCE_ID `
  --query "Reservations[0].Instances[0].PublicIpAddress" --output text
Write-Host "EC2 Public IP: $EC2_IP"
```

SSH into the EC2 instance:

```powershell
ssh -i <path-to-key.pem> ubuntu@$EC2_IP
```

Once connected on Ubuntu, install Docker Engine & Docker Compose plugin:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo usermod -aG docker $USER
newgrp docker
```

---

## Step 4 — Clone Repo, Configure `.env`, and Launch the Portable Stack

On the EC2 instance:

```bash
git clone https://github.com/jeff-griffith-dev/keeper-docket.git
cd keeper-docket
```

Create `.env` in the repository root (substitute your real RDS endpoint, DB password, EC2 public IP, and Anthropic API key):

```bash
cat <<'EOF' > .env
# Amazon RDS PostgreSQL 16 (sslmode=require for RDS TLS)
DATABASE_URL=postgresql+psycopg://docket:<DB_PASS>@<RDS_HOST>:5432/docket?sslmode=require
DOCKET_ENV=Development
DOCKET_STUB_USER_ID=00000000-0000-0000-0000-000000000001

# Keeper Portable (Anthropic Claude)
ANTHROPIC_API_KEY=<your-anthropic-api-key>
KEEPER_MODEL=claude-sonnet-4-6
KEEPER_WEB_URL=http://<EC2_IP>:3001

# Optional: Slack Events API (leave blank to submit transcripts via keeper-web only)
SLACK_BOT_TOKEN=
SLACK_SIGNING_SECRET=
EOF
```

Build and start the stack:

```bash
# Using Amazon RDS PostgreSQL 16:
docker compose -f docker-compose.portable.yml up -d --build

# (OR, if you skipped Step 2 and want bundled Postgres 16 on EC2, omit DATABASE_URL above and run:)
# docker compose -f docker-compose.portable.yml --profile local-db up -d --build
```

Check container health:

```bash
docker compose -f docker-compose.portable.yml ps
docker compose -f docker-compose.portable.yml logs --tail 30
```

`docket-portable` automatically creates all 12 PostgreSQL tables on startup and seeds the 6 system labels (`Decision`, `Proposal`, `New`, `Status:GREEN`, `Status:YELLOW`, `Status:RED`) plus the dev stub user (`00000000-0000-0000-0000-000000000001`).

---

## Step 5 — Verify the Installation

From your local workstation:

```powershell
# 1. Health checks through keeper-web
Invoke-RestMethod "http://${EC2_IP}:3001/health"
Invoke-RestMethod "http://${EC2_IP}:3001/api/health"
Invoke-RestMethod "http://${EC2_IP}:3001/keeper/health"

# 2. Verify seeded system labels & stub user came from RDS PostgreSQL 16
Invoke-RestMethod "http://${EC2_IP}:3001/api/labels"
Invoke-RestMethod "http://${EC2_IP}:3001/api/users"

# 3. Run the shared extraction eval suite directly against your AWS deployment!
python src\core\evals\run_evals.py --target http --url "http://${EC2_IP}:3000"
```

Then open **`http://<EC2_IP>:3001/app/attention`** in your browser:
1. Open **Series** (`/app/series`) → create a test series and add a couple of users/participants.
2. Open **Review** (`/app/review`) → paste `src/core/evals/fixtures/bridge_meeting_1.txt` → click **Extract & Stage** → verify Anthropic Claude extracts all 4 commitments, grounds quotes, and flags `Project Manager`.
3. Resolve `Project Manager` → click **Confirm & Write to Docket** → verify Draft Minutes opens and persists in RDS PostgreSQL 16.
4. Click **Finalize** to verify the ADR-006 `409 UNRESOLVED_ITEMS` blocker → defer one item (auto-promoting `Adhoc → Recurring`) → finalize → create Meeting 2 and verify mechanical carry-forward and item history.
5. Open **What's New** (`/app/attention`) → use the topbar **`as <User>`** switcher (active because `DOCKET_ENV=Development`) to test Watch, Personal Reminder, and **Mark caught up** across real user identities.

---

## Step 6 — (Optional) HTTPS, Slack Webhook & Managed ECS Path

### Adding HTTPS & Slack on EC2
Slack Events API requires an HTTPS endpoint (`POST https://<your-domain>/slack/events`). Point a DNS A-record at `$EC2_IP`, open port `443` in `$EC2_SG`, and run Caddy or an AWS Application Load Balancer forwarding `/slack/events` → `localhost:3000` and `/` → `localhost:3001`.

### Moving to Managed AWS ECS Fargate + ECR (Production Path)
The exact same three verified Dockerfiles (`src/docket-portable/Dockerfile`, `src/keeper-portable/Dockerfile`, `src/keeper-web/Dockerfile`) deploy directly to **AWS ECS Fargate** without changes:
1. Push the 3 images to **Amazon ECR** (`docker build -f src/<svc>/Dockerfile ...` from repo root).
2. Run 3 ECS services in a Fargate cluster using **ECS Service Connect** (so `http://docket-portable:57528` and `http://keeper-portable:3000` resolve identically to Compose).
3. Mount an **Amazon EFS** volume to `/data` on `keeper-portable` for durable SQLite staging/personal state.
4. Put an **Application Load Balancer (ACM TLS)** in front of `keeper-web` (`:3001`) and store `DATABASE_URL` + `ANTHROPIC_API_KEY` in **AWS Secrets Manager**.

---

## Step 7 — Troubleshooting

| Symptom | Likely Cause & Fix |
|---|---|
| `docket-portable` exits with `connection timed out` to RDS | Confirm `$RDS_SG` allows TCP `5432` from `$EC2_SG`, and both EC2 and RDS are in the same VPC. |
| `docket-portable` fails with SSL error connecting to RDS | Ensure `?sslmode=require` is appended to `DATABASE_URL`. |
| `keeper-portable` returns `422 EXTRACTION_FAILED` | Check `docker compose -f docker-compose.portable.yml logs keeper-portable` and verify `ANTHROPIC_API_KEY` and `KEEPER_MODEL=claude-sonnet-4-6`. |
| Browser cannot reach `http://<EC2_IP>:3001` | Confirm your current public IP matches the `/32` CIDR rule on `$EC2_SG` (port `3001`). |

---

## Step 8 — Clean Teardown

When your test installation is complete, delete EC2, RDS, and Security Groups to stop all billing:

```powershell
# 1. Terminate EC2 instance
aws ec2 terminate-instances --region $REGION --instance-ids $INSTANCE_ID

# 2. Delete RDS PostgreSQL instance (skip final snapshot for test installs)
aws rds delete-db-instance `
  --region $REGION `
  --db-instance-identifier $DB_ID `
  --skip-final-snapshot `
  --delete-automated-backups

# 3. Once both finish deleting (~3-5 min), remove the Security Groups:
aws ec2 wait instance-terminated --region $REGION --instance-ids $INSTANCE_ID
aws rds wait db-instance-deleted --region $REGION --db-instance-identifier $DB_ID
aws ec2 delete-security-group --region $REGION --group-id $RDS_SG
aws ec2 delete-security-group --region $REGION --group-id $EC2_SG
```
