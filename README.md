# CSE474 distributed file storage

Upload a file through Metadata and retrieve the same bytes after a storage pod goes offline. The system splits files into chunks, stores two replicas per chunk and repairs missing copies. This is a single-host teaching cluster.

[Architecture](docs/architecture.md) · [Upload sequence](docs/collaboration.md) · [Deployment](docs/deployment.md) · [Demo](docs/demo.md) · [Design](DESIGN.md) · [Plan](PLAN.md)

## Services

| Guide | Responsibility | Compose port |
|---|---|---|
| [Auth](docs/services/auth.md) | Accounts and tokens | 8001 |
| [Metadata](docs/services/metadata.md) | File ownership, upload and download | 8002 |
| [Node Registry](docs/services/node-registry.md) | Heartbeats and failure detection | 8003 |
| [Replication](docs/services/replication.md) | Placement and repair | 8004 |
| [Storage Node](docs/services/storage-node.md) | Verified local objects | 8010–8012 |

## Run with Compose

Open the dev container. Run from the repository root in Bash. Keep forwarded ports private. Use a fresh Python environment or activate the existing one.

~~~bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
for s in services/*; do pip install -r "$s/requirements.txt"; done
if [ ! -e .env ]; then
  (umask 077; for key in DB_PASSWORD INTERNAL_TOKEN JWT_SECRET; do echo "$key=$(openssl rand -hex 24)"; done > .env)
fi
docker compose up -d --build --wait
docker compose ps
~~~

Register through Auth at /docs, then authorize Metadata at /docs with the returned token. Upload a file and download it by ID. Stop the stack with ` docker compose stop ` before running Minikube on a small machine.

## Test

Use only a disposable PostgreSQL database on port 5433. The unit fixtures recreate its schema. Start the existing test-pg container if already created. Run the end-to-end suite against Compose in a test workspace because it simulates a node outage.

~~~bash
ruff check .
docker start test-pg || docker run -d --name test-pg -e POSTGRES_PASSWORD=test -p 127.0.0.1:5433:5432 postgres:16-alpine
until docker exec test-pg pg_isready -U postgres; do sleep 2; done
for s in services/*; do (cd "$s" && python -m pytest -v) || break; done
python -m pytest tests/e2e -v
~~~

## Run with Minikube

The existing two-core Codespace uses 4096 MiB. Allow extra startup time on a cold machine. Use the normal Codespace Docker daemon to build the images.

~~~bash
minikube start --driver=docker --cpus=2 --memory=4096
for s in auth metadata storage-node node-registry replication; do
  docker build -t local/dfs-$s:dev services/$s && minikube image load local/dfs-$s:dev || break
done
bash infra/deploy.sh local dev
kubectl -n dfs get pods
python infra/smoke.py
~~~

Expect 17 ready pods and a successful byte comparison. Follow the [demo](docs/demo.md) for monitoring, failure recovery and scaling. Stop the Codespace after use. Never commit .env, decoded Secrets or real credentials.

## Automation

[The workflow](.github/workflows/ci.yml) checks pull requests. On main it also publishes commit images, tests the previous release when available, deploys to runner-local Minikube and gates release tags on success. Hosted execution requires package and repository write permissions. A local rollback test does not verify those permissions.
