# K1S – GoatGambling: gRPC Microservices on Kubernetes

> Python gRPC microservices and an Astro frontend, deployed on Kubernetes via Argo Workflows.
> EFREI project done in pairs.

## Table of Contents

- [The Game](#-the-game)
- [Architecture](#-architecture)
- [Stack](#-stack)
- [Quick Start](#-quick-start)
- [Development](#-development)
- [Build and Deploy](#-build-and-deploy)
- [Project Structure](#-project-structure)
- [Commands Reference](#-commands-reference)
- [Configuration](#-configuration)
- [CI/CD and Quality](#-cicd-and-quality)
- [Common Issues](#-common-issues)
- [Resources](#-resources)
- [Project Requirements](#-project-requirements)

## 🎯 The Game

First-person gambling game: the player bets against a goat croupier.

| Element | Rule |
|---------|------|
| Start | 10 blades of grass |
| Action | *Skip* (score is recorded) or bet 1 to N/2 blades |
| Odds | Lose (3/6) · Win ×1.25 (1/6) · Win ×1.5 (1/6) · Win ×2 (1/6) |
| Leaderboard | Top 10 scores |

## 🏗 Architecture

```
Browser ──► Astro Frontend (SSR) ──/api/*──► API Gateway (HTTP)
                                                │ gRPC
                                  ┌─────────────┴─────────────┐
                           game-service              leaderboard-service
                                  │                           ▲   │
                                  └── Kafka `game.events` ────┘   └──► PostgreSQL
                                      (game_over events)
```

- **Synchronous calls**: frontend → gateway (HTTP), gateway → services (gRPC).
- **Asynchronous calls**: when a player cashes out, `game-service` publishes a `game_over` event on Kafka; `leaderboard-service` consumes it and stores the score (idempotent thanks to the event id).
- **Fallback**: without Kafka (`KAFKA_BOOTSTRAP_SERVERS` unset), or if publishing fails, the gateway records the score over gRPC.
- **Persistence**: the leaderboard uses PostgreSQL when `DATABASE_URL` is set, otherwise an in-memory SQLite database.

## 🛠 Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Astro |
| Backend | Python 3.8+ gRPC services |
| Build | Buildx + BuildKit |
| Messaging | Apache Kafka (KRaft) |
| Database | PostgreSQL (in-memory SQLite locally) |
| Deploy | Argo Workflows → Kubernetes (Kustomize), optional Istio ambient service mesh |
| Quality | Ruff, pytest |

## 🚀 Quick Start

Requires Python 3.8+, Node 18+ and curl.

```bash
./quickstart.sh   # installs, builds, starts everything → http://localhost:4321
```

`Ctrl+C` stops all services. Ports: `PORT` (site, default 4321), `GATEWAY_PORT` (HTTP API, default 8080).

To run with Kafka and PostgreSQL locally (needs Docker):

```bash
docker compose up -d
KAFKA_BOOTSTRAP_SERVERS=localhost:9094 \
DATABASE_URL=postgresql://goat:goat@localhost:5432/leaderboard ./quickstart.sh
```

### Manual Setup

```bash
# 1. Check requirements
python scripts/course.py prerequisites

# 2. Create the virtual environment
python scripts/course.py setup-venv
source .venv/bin/activate  # Linux/macOS; .venv\Scripts\activate on Windows
```

## 💻 Development

```bash
python scripts/course.py generate-grpc   # generate gRPC stubs from .proto files
python scripts/course.py test            # pytest
python scripts/course.py lint            # Ruff
python scripts/course.py verify          # full verification
```

## 📦 Build and Deploy

```bash
# Local build (development)
python scripts/course.py build-local

# Multi-platform build & push (CI/CD)
python scripts/course.py build

# Deploy with Argo
python scripts/course.py validate-workflows
python scripts/course.py deploy
python scripts/course.py watch
```

## ☸️ Kubernetes

Manifests live in [`k8s/`](k8s) (Kustomize):

| Path | Content |
|------|---------|
| `k8s/base` | Namespace, Deployments/Services (frontend, gateway, game, leaderboard), Kafka and PostgreSQL StatefulSets with persistent volumes, RBAC, NetworkPolicies, HTTPS Ingress |
| `k8s/overlays/istio` | Service mesh variant (Istio ambient, no sidecars): strict mTLS via ztunnel, AuthorizationPolicies per ServiceAccount; the Ingress is kept |
| `k8s/overlays/cloud` | Cloud variant: images from your registry, 2 replicas for stateless tiers |

```bash
python scripts/course.py k8s-validate                  # render all variants
python scripts/course.py k8s-deploy                    # secrets + kubectl apply -k k8s/base
K8S_OVERLAY=istio python scripts/course.py k8s-deploy  # or: cloud
```

Then add `<ingress-ip> goat.local` to `/etc/hosts` and open `https://goat.local` (self-signed certificate).

**Service mesh (Istio ambient)**: `istioctl install --set profile=ambient` (on k3s, also pass `--set values.cni.cniConfDir=/var/lib/rancher/k3s/agent/etc/cni/net.d --set values.cni.cniBinDir=/var/lib/rancher/k3s/data/cni`), then deploy with `K8S_OVERLAY=istio`. The namespace is labelled `istio.io/dataplane-mode=ambient`, so ztunnel encrypts all pod-to-pod traffic with mTLS without restarting pods or adding sidecars. `AuthorizationPolicy` resources deny everything by default and allow only the expected callers (frontend → gateway → game/leaderboard → Kafka/PostgreSQL). Port 15008 (HBONE) is allowed in the NetworkPolicies, and the frontend port stays plain-text-capable because the Ingress controller is outside the mesh. Check with `istioctl ztunnel-config workloads`.

**Security**: Pod Security `restricted`, non-root containers with read-only root filesystem and dropped capabilities, one token-less ServiceAccount per workload, least-privilege RBAC (`deployer` for Argo, read-only `viewer`), default-deny NetworkPolicies, HTTPS at the edge, mTLS between services (Istio overlay), secrets generated by `scripts/k8s-secrets.sh` (never committed).

## 📂 Project Structure

```
apps/
├── game-service/           # Game logic (Python gRPC)
├── leaderboard-service/    # Score management (Python gRPC)
├── api-gateway/            # gRPC clients + HTTP API for the frontend (Python)
├── common/                 # Shared Kafka event bus (events.py)
└── frontend/               # Astro SSR: menu (/) + pseudo-3D game table (/play), proxies /api/* to the gateway

k8s/                        # Kubernetes manifests (base + istio/cloud overlays)
docker-compose.yml          # Local Kafka + PostgreSQL
quickstart.sh               # Run the whole stack locally
.argo/workflows/            # Argo Workflows (Kubernetes)
.venv/                      # Python virtual environment (auto-created)
```

## 📋 Commands Reference

| Command | Purpose |
|---------|---------|
| `prerequisites` | Verify Python, buildx, kubectl, argo |
| `setup-venv` | Create `.venv` with dependencies |
| `generate-grpc` | Compile `.proto` → Python stubs |
| `test` | Run pytest on all services |
| `lint` | Run Ruff linting |
| `verify` | Full QA gate (test + lint + supply chain) |
| `build-local` | Build images locally |
| `build` | Build & push multi-platform images |
| `validate-workflows` | Validate Argo YAML syntax |
| `k8s-validate` | Render all Kustomize variants |
| `k8s-deploy` | Create secrets and apply manifests (`K8S_OVERLAY=base\|istio\|cloud`) |
| `deploy` | Submit Argo Workflow to the cluster |
| `watch` | Monitor Workflow execution |

## 🔧 Configuration

### Ruff

Enabled rules: **E** (errors), **F** (pyflakes), **I** (imports).

```bash
python -m ruff check .
python -m ruff format --check .
```

### gRPC Services

Each service contains:
- `service.proto` – service definition (Protocol Buffers)
- `main.py` – gRPC server implementation
- `Dockerfile` – Buildx multi-stage build
- `requirements.txt` – service dependencies
- `tests/` – pytest tests

Example (`game.proto`):

```protobuf
syntax = "proto3";
service GameService {
  rpc PlaceBet(BetRequest) returns (BetResponse);
}
message BetRequest { uint32 amount = 1; }
message BetResponse { bool win = 1; uint32 payout = 2; }
```

### Dockerfile

Base images must be pinned to a digest:

```dockerfile
FROM python:3.11@sha256:abc123...

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. *.proto

CMD ["python", "main.py"]
```

### Argo Workflows

Defined in `.argo/workflows/*.yaml`:

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Workflow
metadata:
  generateName: game-pipeline-
spec:
  entrypoint: build-and-deploy
  templates:
  - name: build-and-deploy
    dag:
      tasks:
      - name: test
        template: run-tests
      - name: build
        template: buildx-build
        depends: test.Succeeded
      - name: deploy
        template: deploy-k8s
        depends: build.Succeeded
```

## 🔐 CI/CD and Quality

`python scripts/course.py verify` runs, in order:
1. pytest (all services)
2. Ruff linting
3. Supply chain policy (pinned images, action SHAs)

Branch protection requires: passing tests, Ruff clean, no secrets (Gitleaks), successful Buildx builds, code review.

## 🐛 Common Issues

| Symptom | Fix |
|---------|-----|
| Virtual environment not found | `python scripts/course.py setup-venv` |
| gRPC stubs missing | `python scripts/course.py generate-grpc` |
| Ruff violations | `python -m ruff format .` then `python -m ruff check --show-source .` |
| Buildx not found | Docker Desktop: Settings > Experimental Features, or `brew install --cask docker` (macOS) |

## 📖 Resources

- [gRPC Python](https://grpc.io/docs/languages/python/)
- [Protocol Buffers](https://protobuf.dev)
- [Buildx](https://docs.docker.com/buildx/working-with-buildx/)
- [Argo Workflows](https://argoproj.github.io/argo-workflows/)
- [Kubernetes](https://kubernetes.io/)

---

## 🎓 Project Requirements

### Constraints

Free topic, but mandatory technologies and patterns:

- Microservices (any language: Java, Node…) using REST and/or gRPC (gRPC is a bonus)
- Docker / Kubernetes
- Options:
  - Cloud deployment
  - Frontend (Angular, React, Vue.js), Android… or other frameworks

Work in **pairs**. Tip: save your applications on GitHub or GitLab.

### Progression and Grading

| Grade | Step | Content | References |
|-------|------|---------|------------|
| **10/20** | A single service locally | <ul><li>Code a mini application (any language)</li><li>Write a `Dockerfile`</li><li>Publish the image on Docker Hub</li><li>Create a Kubernetes Deployment</li><li>Create a Kubernetes Service</li></ul> | [kubernetes-minikube](https://github.com/charroux/kubernetes-minikube) · gRPC option: [gRPCSpring](https://github.com/charroux/gRPCSpring) |
| **12/20** | Gateway locally | Ingress or service mesh | [Ingress](https://github.com/charroux/kubernetes-minikube#routing-rule-to-a-service-using-ingress) · [servicemesh](https://github.com/charroux/servicemesh) |
| **14/20** | Second service locally | <ul><li>Repeat the 10/20 step</li><li>Connect the services together</li></ul> | [CodingWithKubernetes](https://github.com/charroux/CodingWithKubernetes) · Two services + mesh: [servicemesh-kubernetes](https://github.com/charroux/servicemesh-kubernetes) · [Full Istio gateway config](https://github.com/charroux/rentalservice/blob/main/k8s/base/istio-internal-gateway.yaml) |
| **16/20** | Database (local or cloud) and/or file system | Start with an in-memory database (no Kubernetes), then MySQL or PostgreSQL | [MySQL](https://github.com/charroux/noops/tree/main/mysql) · [PostgreSQL](https://github.com/charroux/noops/tree/main/postgres) · [Volumes](https://github.com/charroux/kubernetes-volumes) |
| **18/20** | Secure the cluster | <ul><li>Kubernetes RBAC</li><li>Proxy security (service mesh)</li><li>Encrypted traffic (mTLS)</li><li>Image registry security</li><li>Kubernetes security audit tools</li><li>HTTPS</li></ul> | [RBAC](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) · [Istio mTLS](https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/) · [Docker Hub security](https://hub.docker.com/settings/security) |
| **20/20** | Cloud (bonus option) and/or secured cluster | Deploy to a cloud infrastructure and/or fully secure the cluster | – |

### Progress Tracker

- [x] **10/20** – Local gRPC service, Dockerfile, published image, K8s Deployment + Service
- [x] **12/20** – Gateway (API gateway + Traefik/nginx Ingress)
- [x] **14/20** – Second service connected to the first (gRPC + Kafka)
- [x] **16/20** – Persistence (PostgreSQL + PersistentVolumes)
- [x] **18/20** – RBAC, NetworkPolicies, mTLS (Istio ambient), HTTPS, signed images in Harbor
- [ ] **20/20** – Cloud deployment (`k8s/overlays/cloud` is ready; needs a real cluster) and secured cluster
- [x] **Bonus** – Kafka for inter-service communication

### Evaluation Criteria (in decreasing order of importance)

1. Full integration of as many technologies as possible (Web Services, Docker, Kubernetes…)
2. Code quality
3. Features
4. Presentation (front office, CSS)

---

**Stack**: Python 3.8+, gRPC, Buildx, Argo, Kubernetes · **Team**: pair · **Status**: EFREI educational project
