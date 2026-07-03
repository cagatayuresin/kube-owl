#!/bin/bash

# KubeOwl — development start script.
# Launches the application with the right environment settings.

echo "------------------------------------------------------------"
echo "☸ Starting KubeOwl..."
echo "------------------------------------------------------------"

# Activate the virtual environment if one exists.
UVICORN_CMD="uvicorn"
if [ -d "venv" ]; then
    echo "[1/3] Activating the virtual environment (venv)..."
    source venv/bin/activate
    UVICORN_CMD="venv/bin/uvicorn"
elif [ -d ".venv" ]; then
    echo "[1/3] Activating the virtual environment (.venv)..."
    source .venv/bin/activate
    UVICORN_CMD=".venv/bin/uvicorn"
else
    echo "[!] No venv directory found; using the system Python."
fi

# Set PYTHONPATH so backend imports resolve.
echo "[2/3] Setting PYTHONPATH..."
export PYTHONPATH=$PYTHONPATH:.

# Ensure .env exists.
if [ ! -f ".env" ]; then
    echo "[!] .env not found — copying it from .env.example..."
    cp .env.example .env
    echo "[!] PLEASE EDIT THE .env FILE (API keys etc.)"
fi

# Create the data/ directories and fix their permissions.
# (If Docker created them as root earlier, fix ownership via Docker — no sudo needed.)
mkdir -p data/uploads data/chromadb
if [ -w "data/uploads" ] && [ -w "data/chromadb" ]; then
    : # Permissions are already fine.
else
    echo "[!] Fixing data/ directory permissions (using Docker)..."
    docker run --rm \
        -v "$(pwd)/data:/data" \
        alpine chown -R "$(id -u):$(id -g)" /data 2>/dev/null \
        && echo "[OK] Permissions fixed."
fi

# Start the service.
echo "[3/3] Starting uvicorn: http://localhost:8000"
echo "------------------------------------------------------------"
PYTHONPATH=. $UVICORN_CMD backend.main:app --reload --host 0.0.0.0 --port 8000
