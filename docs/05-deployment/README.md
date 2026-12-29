# Cloud Deployment & Installation Guides (`docs/05-deployment/`)

Step-by-step, human-readable installation guides for deploying Keeper / Docket to **Azure** and **AWS**, designed to be followed directly for live test installations and clean teardowns.

## Guides

| Guide | Target Stack | Cloud Services | Estimated Test Install Time |
|---|---|---|---|
| **[install-azure.md](install-azure.md)** | **Azure Stack** (`docket-azure` .NET 9 + `stack-azure` .NET 10 + `keeper-web`) | Azure Container Apps, Azure Container Registry (ACR), Azure SQL Database, Azure AI Foundry (+ optional Azure Bot Service / Teams) | ~15–20 min |
| **[install-aws.md](install-aws.md)** | **Portable Stack** (`docket-portable` Python + `keeper-portable` Python + `keeper-web`) | Amazon EC2 (Ubuntu 24.04 + Docker Compose), Amazon RDS for PostgreSQL 16, Anthropic Claude (+ optional Slack & ECS Fargate notes) | ~10–15 min |

## Shared Container Packaging

All five services ship production-ready Dockerfiles built from the **repository root** (required so `stack-azure` and `keeper-portable` bundle the shared canonical prompt from `src/core/prompts/extract_commitments.v1.md`):

| Service | Dockerfile | Default Container Port |
|---|---|---|
| `docket-azure` (.NET 9) | [src/docket-azure/Dockerfile](../../src/docket-azure/Dockerfile) | `8080` |
| `stack-azure` (.NET 10) | [src/stack-azure/Dockerfile](../../src/stack-azure/Dockerfile) | `3002` |
| `docket-portable` (Python) | [src/docket-portable/Dockerfile](../../src/docket-portable/Dockerfile) | `57528` |
| `keeper-portable` (Python) | [src/keeper-portable/Dockerfile](../../src/keeper-portable/Dockerfile) | `3000` |
| `keeper-web` (Python/Flask) | [src/keeper-web/Dockerfile](../../src/keeper-web/Dockerfile) | `3001` |

A root compose file ([docker-compose.portable.yml](../../docker-compose.portable.yml)) is also provided for single-command deployment of the Portable Stack on AWS EC2 or any Linux/Docker host.

## Important v1 Note: Test Installs vs. Production Auth

In v1, Keeper / Docket uses a **stubbed current-user identity** (`00000000-0000-0000-0000-000000000001`, plus optional `X-Dev-User-Id` header switching in `Development` mode) rather than Entra ID / OAuth2 JWT enforcement.

- **For test installations:** Restrict inbound access to your IP address (or tear down the test environment when finished) — never expose an unauthenticated test deployment to the public internet long-term.
- **Before production rollout:** Replace `StubCurrentUserService` (`docket-azure`) / `auth.py` (`docket-portable`) with JWT validation, place `keeper-web` behind Entra ID / Cognito / OAuth2 Proxy, store secrets in Azure Key Vault / AWS Secrets Manager, and enforce TLS end-to-end.
