#!/bin/bash

# KubeOps Agent — Start Script
# Bu script uygulamayı doğru ortam ayarlarıyla başlatır.

echo "------------------------------------------------------------"
echo "☸ KubeOps Agent Başlatılıyor..."
echo "------------------------------------------------------------"

# Virtual environment aktif et (varsa)
UVICORN_CMD="uvicorn"
if [ -d "venv" ]; then
    echo "[1/3] Sanal ortam (venv) aktif ediliyor..."
    source venv/bin/activate
    UVICORN_CMD="venv/bin/uvicorn"
elif [ -d ".venv" ]; then
    echo "[1/3] Sanal ortam (.venv) aktif ediliyor..."
    source .venv/bin/activate
    UVICORN_CMD=".venv/bin/uvicorn"
else
    echo "[!] venv klasörü bulunamadı, sistem python'ı kullanılacak."
fi

# PYTHONPATH ayarla (import hatalarını önlemek için)
echo "[2/3] PYTHONPATH ayarlanıyor..."
export PYTHONPATH=$PYTHONPATH:.

# .env kontrolü
if [ ! -f ".env" ]; then
    echo "[!] .env dosyası bulunamadı! .env.example dosyasından kopyalanıyor..."
    cp .env.example .env
    echo "[!] LÜTFEN .env DOSYASINI DÜZENLEYİN (API Key vb.)"
fi

# data/ dizinlerini oluştur ve izinlerini düzelt
# (Docker önceden root olarak oluşturmuşsa Docker ile düzelt, sudo gerekmez)
mkdir -p data/uploads data/chromadb
if [ -w "data/uploads" ] && [ -w "data/chromadb" ]; then
    : # İzinler zaten doğru
else
    echo "[!] data/ dizin izinleri düzeltiliyor (Docker kullanılıyor)..."
    docker run --rm \
        -v "$(pwd)/data:/data" \
        alpine chown -R "$(id -u):$(id -g)" /data 2>/dev/null \
        && echo "[✓] İzinler düzeltildi."
fi

# Servisi başlat
echo "[3/3] Uvicorn başlatılıyor: http://localhost:8000"
echo "------------------------------------------------------------"
PYTHONPATH=. $UVICORN_CMD backend.main:app --reload --host 0.0.0.0 --port 8000
