#!/bin/bash
# KubeOwl — promptfoo Evaluation Çalıştırıcı
# Kullanım: ./evals/run_evals.sh [--view]

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "------------------------------------------------------------"
echo "KubeOwl — Model Karşılaştırma Evaluation"
echo "------------------------------------------------------------"

# kube-owl API ayakta mı?
if ! curl -sf http://localhost:8000/api/health > /dev/null 2>&1; then
    echo "[!] kube-owl API çalışmıyor. Önce ./start.sh ile başlatın."
    exit 1
fi
echo "[✓] kube-owl API hazır"

# npx mevcut mu?
if ! command -v npx &> /dev/null; then
    echo "[!] npx bulunamadı. Node.js kurun: https://nodejs.org"
    exit 1
fi

echo "[*] promptfoo eval başlatılıyor (3 model × 6 senaryo = 18 test)..."
echo "    Bu işlem her model için birkaç dakika sürebilir."
echo "------------------------------------------------------------"

cd "$PROJECT_DIR"
npx promptfoo@latest eval --config evals/promptfooconfig.yaml --no-cache

echo ""
echo "------------------------------------------------------------"
echo "[✓] Evaluation tamamlandı!"
echo "    Sonuçlar: evals/results/latest.json"
echo ""

if [[ "$1" == "--view" ]]; then
    echo "[*] HTML raporu açılıyor..."
    npx promptfoo@latest view
fi

echo "Raporu tarayıcıda açmak için:"
echo "  npx promptfoo view"
echo "------------------------------------------------------------"
