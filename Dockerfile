# ─────────────────────────────────────────────────────────────────────────────
# GridChat Backend Dockerfile — Multi-Stage Build
# ─────────────────────────────────────────────────────────────────────────────
#
# WHY MULTI-STAGE BUILD?
#   Single-stage: FROM python → install everything → image = 1.2GB (dev tools included)
#   Multi-stage:  Stage 1 = build/install | Stage 2 = copy only what's needed
#   Result: final image is ~180MB instead of 1.2GB.
#   Smaller image = faster pull, less attack surface, less storage cost.
#
# HOW IT WORKS:
#   Stage 1 (builder): installs pip packages into a venv
#   Stage 2 (runtime): copies only the venv and source — no pip, no compilers
#   The BUILDER stage is discarded after build. Only RUNTIME ships.
#
# LAYER CACHING:
#   Docker caches each RUN step as a layer. Layers are re-used if the step
#   hasn't changed. Copy requirements.txt BEFORE copying source code so that
#   `pip install` is cached as long as requirements haven't changed.
#   Without this: every code change triggers a full pip install (minutes vs seconds).
#
# MEMORY NOTE:
#   Python process: ~80MB base
#   Uvicorn workers: ~50MB each
#   FastAPI app: ~20MB
#   Total per container: ~150MB RSS (Resident Set Size)
# ─────────────────────────────────────────────────────────────────────────────

# ── Stage 1: Builder ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

# Set environment variables for Python
# PYTHONDONTWRITEBYTECODE: don't write .pyc files (saves space in image)
# PYTHONUNBUFFERED: stdout/stderr not buffered (logs appear immediately in Docker)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# Install system deps needed to compile some Python packages (e.g. asyncpg needs C)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Copy ONLY requirements first — Docker will cache this layer
# Re-runs only if requirements.txt changes, not on every code edit
COPY requirements.txt .

# Create a virtual environment and install dependencies into it
# WHY venv? Keeps installed packages isolated from system Python.
# The venv directory (/build/venv) is what we'll copy to stage 2.
RUN python -m venv /build/venv && \
    /build/venv/bin/pip install --upgrade pip && \
    /build/venv/bin/pip install -r requirements.txt

# ── Stage 2: Runtime ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    # Use the venv's Python by default (prepend venv bin to PATH)
    PATH="/app/venv/bin:$PATH"

WORKDIR /app

# Install only runtime OS deps (no build tools)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \          
    && rm -rf /var/lib/apt/lists/*

# Create a non-root user for security
# WHY NON-ROOT?
#   If the container is compromised, attacker gets limited OS privileges.
#   Root in container ≠ root on host (namespaced), but still best practice.
#   Production security standards (PCI-DSS, SOC2) require non-root containers.
RUN groupadd --gid 1000 appuser && \
    useradd --uid 1000 --gid appuser --shell /bin/bash --create-home appuser

# Copy the installed venv from the builder stage (NOT the whole Python installation)
COPY --from=builder /build/venv ./venv

# Copy application source code
COPY app/ ./app/
COPY alembic.ini .

# Change ownership to non-root user
RUN chown -R appuser:appuser /app

# Switch to non-root user for all subsequent commands and container runtime
USER appuser

# Expose the port Uvicorn will listen on
EXPOSE 8000

# Health check: Docker will probe this URL every 30s
# If it fails 3 times → container is marked unhealthy → ECS/K8s restarts it
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Startup command:
# --host 0.0.0.0: listen on all interfaces (not just 127.0.0.1)
# --workers 1: single worker (scale with multiple containers, not workers,
#              because each worker has its OWN WebSocket manager dict)
# --log-level info: appropriate for production
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
