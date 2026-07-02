# Docker Setup

GridChat runs as three containers: a PostgreSQL database, the FastAPI backend, and a React frontend. Docker Compose ties them together so you only need one command to get the full stack running locally.

---

## Overview of the Containers

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   frontend      │     │      api        │     │    postgres      │
│                 │     │                 │     │                 │
│  React + Vite   │────►│  FastAPI 8000   │────►│  Postgres 5432  │
│  port 5173      │     │  Uvicorn        │     │  postgres:15    │
│                 │     │                 │     │                 │
└─────────────────┘     └─────────────────┘     └─────────────────┘
         │                       │
         └───────────────────────┘
              gridchat network
           (containers talk by name,
            not by localhost)
```

All three services live on a Docker bridge network called `gridchat`. They reference each other by service name. The API connects to the database as `postgresql+asyncpg://gridchat:gridchat_pass@postgres:5432/gridchat_db` — not `localhost:5432`. Docker's internal DNS resolves `postgres` to the container's IP automatically.

---

## Quick Start (Development)

```bash
# 1. Copy environment config
cp .env.example .env

# 2. Build images and start everything
docker compose up --build

# 3. On subsequent runs (no code changes):
docker compose up

# 4. Stop everything and remove containers
docker compose down

# 5. Stop and also delete the database volume (full reset)
docker compose down --volumes
```

After startup:
- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000`
- Swagger UI: `http://localhost:8000/docs`
- Database: `localhost:5432` (accessible to pgAdmin or psql from your host)

---

## The Backend Dockerfile (Multi-Stage Build)

The `Dockerfile` at the project root uses two build stages. The reason is image size: if you install everything in one stage, pip, build tools, and compiler headers all end up in the final image. That makes it ~1.2GB. With two stages it drops to ~180MB.

### Stage 1: Builder

```dockerfile
FROM python:3.11-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

# System packages needed to compile some Python packages (asyncpg needs C)
RUN apt-get update && apt-get install -y --no-install-recommends build-essential

# Copy requirements BEFORE source code — this is the layer caching trick
# If only app code changed (not requirements.txt), Docker reuses the pip layer
COPY requirements.txt .
RUN python -m venv /build/venv && \
    /build/venv/bin/pip install --upgrade pip && \
    /build/venv/bin/pip install -r requirements.txt
```

The key insight here is **layer caching**. Docker caches each `RUN` instruction as a layer, keyed by the instruction and all preceding layers. By copying `requirements.txt` first (before the source code), the `pip install` layer is only invalidated when `requirements.txt` actually changes — not on every code change. In practice this saves 2–5 minutes per build during development.

### Stage 2: Runtime

```dockerfile
FROM python:3.11-slim AS runtime

ENV PATH="/app/venv/bin:$PATH"  # use the venv's Python by default

WORKDIR /app

# Only runtime OS deps — no compilers or build tools
RUN apt-get update && apt-get install -y --no-install-recommends curl

# Non-root user for security
RUN groupadd --gid 1000 appuser && \
    useradd --uid 1000 --gid appuser --shell /bin/bash --create-home appuser

# Copy ONLY the venv from stage 1 — not pip, not build tools
COPY --from=builder /build/venv ./venv

# Copy application source
COPY app/ ./app/
COPY alembic.ini .

RUN chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Health check — Docker marks the container unhealthy if this fails 3 times
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
```

The non-root user matters in production. If the container is compromised, the attacker gets a user with limited OS privileges rather than root. Most security standards (SOC2, PCI-DSS) require it.

The `--workers 1` flag is intentional. GridChat's WebSocket connection manager stores active connections in a Python dict in process memory. If you run two workers, each has its own dict. User A on worker 1 sends a message, but User B on worker 2 never receives it because they are in different dicts. At scale, you solve this with Redis Pub/Sub as a shared message bus. For now, one worker keeps everything in one process.

---

## docker-compose.yml (Development)

```yaml
services:
  postgres:
    image: postgres:15-alpine        # alpine variant — smaller image (~240MB vs 400MB)
    environment:
      POSTGRES_USER: gridchat
      POSTGRES_PASSWORD: gridchat_pass
      POSTGRES_DB: gridchat_db
    ports:
      - "5432:5432"                  # also expose to host for debugging
    volumes:
      - postgres_data:/var/lib/postgresql/data   # persist data across restarts
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U gridchat -d gridchat_db"]
      interval: 5s
      retries: 10

  api:
    build:
      context: .
      dockerfile: Dockerfile
      target: runtime                # use the runtime stage, discard builder
    environment:
      DATABASE_URL: postgresql+asyncpg://gridchat:gridchat_pass@postgres:5432/gridchat_db
      SECRET_KEY: dev-secret-key-change-in-production
      DEBUG: "true"
    ports:
      - "8000:8000"
    depends_on:
      postgres:
        condition: service_healthy   # wait until pg_isready passes before starting
    volumes:
      - ./app:/app/app               # hot reload: code changes reflect immediately
    command: >
      sh -c "
        alembic upgrade head &&      # run migrations on startup
        uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
      "

  frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile.frontend
    ports:
      - "5173:5173"
    depends_on:
      - api
    environment:
      VITE_API_URL: http://localhost:8000
      VITE_WS_URL: ws://localhost:8000
    volumes:
      - ./frontend/src:/app/src      # hot reload for React
```

### Things worth understanding here

**`depends_on` with `condition: service_healthy`** — `depends_on: postgres` alone just waits for the container to start, not for Postgres to be ready to accept connections (it takes a few seconds to initialize). The `service_healthy` condition waits until the `healthcheck` passes — i.e., `pg_isready` returns success. Without this, the API container starts, tries to run migrations, gets "connection refused" from Postgres, and crashes.

**Volume mounts for hot reload** — `./app:/app/app` mounts your local `app/` directory into the container. When you edit a file, Uvicorn's `--reload` flag detects the change and restarts the server in ~1 second. Same for `./frontend/src:/app/src` with Vite's HMR (Hot Module Replacement). This is a development convenience — in production, the source code is baked into the image and there are no volume mounts.

**Named volume `postgres_data`** — Docker manages this volume. It persists across `docker compose down`. To completely reset the database: `docker compose down --volumes` (the `--volumes` flag removes the named volumes too).

---

## docker-compose.prod.yml (Production)

```yaml
services:
  postgres:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: ${POSTGRES_USER}        # from .env.prod file
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      POSTGRES_DB: ${POSTGRES_DB}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    restart: unless-stopped                  # auto-restart on crash

  api:
    build:
      context: .
      target: runtime
    environment:
      DATABASE_URL: ${DATABASE_URL}
      SECRET_KEY: ${SECRET_KEY}
      DEBUG: "false"                         # no Swagger UI in production
      ALLOWED_ORIGINS: ${ALLOWED_ORIGINS}
    depends_on:
      postgres:
        condition: service_healthy
    command: >
      sh -c "
        alembic upgrade head &&
        uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
      "
    restart: unless-stopped

  frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile.frontend.prod   # Nginx, not Vite dev server
      args:
        VITE_API_URL: ${VITE_API_URL}
        VITE_WS_URL: ${VITE_WS_URL}
    ports:
      - "80:80"                              # serve on port 80 (HTTP)
    restart: unless-stopped
```

Key differences from the development compose:

| | Development | Production |
|---|---|---|
| Frontend server | Vite dev server | Nginx serving static build |
| Source code | Volume-mounted from host | Baked into image |
| Hot reload | Yes (--reload, HMR) | No |
| Secrets | Hardcoded in compose file | From `.env.prod` file |
| DEBUG | true | false |
| Swagger UI | Available at /docs | Disabled |
| Restart policy | None | `unless-stopped` |

### Running production compose

```bash
# Create a production env file (never commit this)
cp .env.example .env.prod
# Edit .env.prod — real SECRET_KEY, real DB credentials, real ALLOWED_ORIGINS

# Start
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d

# View logs
docker compose -f docker-compose.prod.yml logs -f api

# Stop
docker compose -f docker-compose.prod.yml down
```

---

## Frontend Dockerfiles

### Development (`frontend/Dockerfile.frontend`)

```dockerfile
FROM node:20-alpine
WORKDIR /app
COPY package*.json ./
RUN npm install              # cached layer — only reruns if package.json changes
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
```

The `--host 0.0.0.0` is required so the Vite dev server is reachable from outside the container (Docker networking). Without it, Vite binds to `127.0.0.1` inside the container and the port mapping does nothing.

### Production (`frontend/Dockerfile.frontend.prod`)

The production build compiles the React app into static HTML/JS/CSS and serves it with Nginx. Build-time environment variables (`VITE_API_URL`, `VITE_WS_URL`) are injected as Docker build args:

```dockerfile
FROM node:20-alpine AS builder
ARG VITE_API_URL
ARG VITE_WS_URL
ENV VITE_API_URL=$VITE_API_URL
ENV VITE_WS_URL=$VITE_WS_URL
WORKDIR /app
COPY package*.json ./
RUN npm install
COPY . .
RUN npm run build            # outputs to /app/dist

FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
```

The `nginx.conf` handles client-side routing:

```nginx
server {
    listen 80;
    root /usr/share/nginx/html;
    index index.html;

    # React SPA: unknown routes fall back to index.html
    location / {
        try_files $uri $uri/ /index.html;
    }

    # Aggressive caching for hashed static assets
    location ~* \.(js|css|png|svg|woff2?)$ {
        expires 1y;
        add_header Cache-Control "public, immutable";
    }
}
```

The `try_files ... /index.html` fallback is what makes client-side routing work. If a user directly navigates to `http://yourapp.com/rooms/5`, Nginx looks for a file at `/rooms/5`, does not find it, and falls back to `index.html`. React Router then reads the URL and renders the right component. Without this, direct navigation returns Nginx's 404 page.

---

## Useful Commands

```bash
# View running containers
docker compose ps

# Stream logs from a specific service
docker compose logs -f api
docker compose logs -f postgres

# Open a shell inside the API container
docker compose exec api bash

# Run Alembic migrations manually inside the container
docker compose exec api alembic upgrade head

# Connect to Postgres with psql inside the container
docker compose exec postgres psql -U gridchat -d gridchat_db

# Rebuild one service (after requirements.txt change)
docker compose build api
docker compose up -d api

# Check image sizes
docker images | grep gridchat

# Remove all stopped containers and dangling images (cleans up disk)
docker system prune
```

---

## Migrations in Docker

Alembic runs automatically on startup (the `sh -c "alembic upgrade head && uvicorn ..."` command). If you add a new migration file while the stack is running:

```bash
# Generate a new migration from model changes
docker compose exec api alembic revision --autogenerate -m "add_bio_column"

# Or create an empty migration to write manually
docker compose exec api alembic revision -m "add_index_on_created_at"

# Apply pending migrations without restarting the service
docker compose exec api alembic upgrade head

# Check current migration version
docker compose exec api alembic current

# Roll back one migration
docker compose exec api alembic downgrade -1
```

---

## Health Checks

Both the Postgres and API containers have health checks. Docker uses these to:

1. Control startup order — the API waits for `service_healthy` on Postgres
2. Mark containers as unhealthy for orchestrators (ECS, Kubernetes) to restart
3. Show status in `docker compose ps`

```bash
# See health status
docker compose ps
# NAME                STATUS
# gridchat_postgres   Up (healthy)
# gridchat_api        Up (healthy)
# gridchat_frontend   Up

# Inspect health check history
docker inspect gridchat_api | jq '.[0].State.Health'
```

The API health check hits `GET /health`, which returns:

```json
{
  "status": "healthy",
  "app": "GridChat",
  "active_connections": 3
}
```

The `active_connections` field counts WebSocket connections currently open — useful for quick operational checks.
