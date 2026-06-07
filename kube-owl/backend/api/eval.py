"""
KubeOwl — promptfoo Eval API

Akış:
1. UI karşılaştırması → 3 model cevabı yakalanır
2. "Promptfoo Analizi Yap" → cevaplar _answer_cache'e alınır
3. npx promptfoo eval → YAML, /api/eval/cache endpoint'ini çağırır (LLM yok)
4. eval DB'ye kaydeder → promptfoo view doğru sonucu gösterir
"""

import asyncio
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Optional

from fastapi import APIRouter
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/eval", tags=["eval"])

PROJECT_ROOT   = Path(__file__).parent.parent.parent
RESULTS_FILE   = PROJECT_ROOT / "evals" / "results" / "latest.json"
CONFIG_FILE    = PROJECT_ROOT / "evals" / "promptfooconfig.yaml"
PROMPTFOO_PORT = 15500

_MODELS = [
    {"label": "GPT-OSS 120B (Cloud)",    "key": "gpt-oss:120b-cloud"},
    {"label": "Gemma3 4B (Cloud)",        "key": "gemma3:4b-cloud"},
    {"label": "Nemotron-3 Super (Cloud)", "key": "nemotron-3-super:cloud"},
]

# Geçici bellek — eval sırasında cache endpoint'i tarafından okunur
_answer_cache: Dict[str, Optional[str]] = {}


def _npx_available() -> bool:
    try:
        return subprocess.run(["which", "npx"], capture_output=True, timeout=5).returncode == 0
    except Exception:
        return False


def _kill_view_server():
    """Port üzerindeki promptfoo view sürecini sonlandırır."""
    try:
        subprocess.run(
            ["fuser", "-k", f"{PROMPTFOO_PORT}/tcp"],
            capture_output=True, timeout=5,
        )
    except Exception:
        pass
    try:
        subprocess.run(
            ["pkill", "-f", f"promptfoo.*view.*{PROMPTFOO_PORT}"],
            capture_output=True, timeout=5,
        )
    except Exception:
        pass


def _start_view_server():
    """Portu temizleyip promptfoo view'u taze başlatır."""
    _kill_view_server()
    import time
    time.sleep(0.5)
    try:
        subprocess.Popen(
            ["npx", "promptfoo@latest", "view", "--port", str(PROMPTFOO_PORT), "--yes", "--no"],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception as e:
        logger.warning(f"promptfoo view Popen: {e}")


def _build_cache_yaml(query: str) -> str:
    """
    /api/eval/cache endpoint'ini kullanan YAML üretir.
    Eval çalışır ama LLM yerine cache'den okur → DB'ye doğru kaydeder.
    """
    safe_query = query.replace('"', '\\"').replace('\n', ' ')

    providers_yaml = ""
    for m in _MODELS:
        providers_yaml += f"""
  - id: https
    label: "{m['label']}"
    config:
      url: http://localhost:8000/api/eval/cache
      method: POST
      headers:
        Content-Type: application/json
      body:
        model_key: "{m['key']}"
      transformResponse: "json.answer"
"""

    return f"""description: "KubeOwl UI Karşılaştırması"

providers:{providers_yaml}
tests:
  - description: "Kullanıcı sorusu"
    vars:
      prompt: "{safe_query}"
    assert:
      - type: javascript
        value: "output.length > 50"
        metric: yeterli_uzunluk
      - type: contains-any
        value:
          - "kubectl"
          - "pod"
          - "namespace"
          - "cluster"
          - "node"
          - "kubernetes"
          - "deployment"
          - "service"
        metric: k8s_icerigi

outputPath: evals/results/latest.json
sharing: false
"""


# ── Request modelleri ─────────────────────────────────────────────────────────

class DynamicEvalRequest(BaseModel):
    query: str
    answers: Optional[Dict[str, Optional[str]]] = None
    latencies: Optional[Dict[str, int]] = None


class CacheQueryRequest(BaseModel):
    model_key: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/cache")
async def serve_cached_answer(request: CacheQueryRequest):
    """
    promptfoo eval sırasında UI cevabını döndürür.
    Sadece eval YAML tarafından çağrılır — LLM çağrısı yapılmaz.
    """
    answer = _answer_cache.get(request.model_key) or "(Yanıt alınamadı)"
    return {"answer": answer}


@router.post("/dynamic")
async def run_dynamic_eval(request: DynamicEvalRequest):
    """
    UI cevaplarını promptfoo ile analiz eder:
    1. Cevapları cache'e al
    2. YAML ile npx promptfoo eval çalıştır (cache endpoint'e yönlenir)
    3. View server'ı başlat
    """
    global _answer_cache

    query = request.query.strip()
    if not query:
        return {"ok": False, "error": "Soru boş olamaz.", "url": None}

    if not _npx_available():
        return {"ok": False, "error": "npx bulunamadı. Node.js kurulu olmalı.", "url": None}

    answers = request.answers or {m["key"]: None for m in _MODELS}

    # Cache'e yükle
    _answer_cache = {k: v for k, v in answers.items()}
    logger.info(f"Cache yüklendi: {list(_answer_cache.keys())} — soru: {query[:60]}")

    # Geçici YAML yaz (PROJECT_ROOT'ta, path resolution doğru olsun)
    (PROJECT_ROOT / "evals" / "results").mkdir(parents=True, exist_ok=True)

    yaml_content = _build_cache_yaml(query)
    yaml_tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", prefix="kubeowl_eval_",
        dir=str(PROJECT_ROOT), delete=False, encoding="utf-8"
    )
    yaml_tmp.write(yaml_content)
    yaml_tmp.flush()
    yaml_tmp.close()
    yaml_path = Path(yaml_tmp.name)

    try:
        proc = await asyncio.create_subprocess_exec(
            "npx", "promptfoo@latest", "eval",
            "--config", str(yaml_path),
            "--no-cache",
            cwd=str(PROJECT_ROOT),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
        except asyncio.TimeoutError:
            proc.kill()
            return {"ok": False, "error": "Eval zaman aşımına uğradı.", "url": None}

        stdout_text = stdout.decode(errors="replace")
        success = proc.returncode == 0 or "Eval complete" in stdout_text

        if not success:
            err = (stderr.decode(errors="replace") + stdout_text)[-400:]
            logger.error(f"promptfoo eval hata: {err}")
            return {"ok": False, "error": f"Eval başarısız: {err}", "url": None}

        logger.info("Eval tamamlandı → view server başlatılıyor")
        _start_view_server()
        await asyncio.sleep(2)
        return {"ok": True, "url": f"http://localhost:{PROMPTFOO_PORT}", "error": None}

    finally:
        _answer_cache.clear()
        try:
            yaml_path.unlink()
        except Exception:
            pass


@router.post("/view")
async def start_promptfoo_view():
    """Önceki eval sonuçlarını promptfoo view'da açar."""
    if not _npx_available():
        return {"ok": False, "error": "npx bulunamadı.", "url": None}
    if not RESULTS_FILE.exists():
        return {
            "ok": False,
            "error": "Henüz eval sonucu yok. Önce 'Promptfoo Analizi Yap' butonunu kullanın.",
            "url": None,
        }
    _start_view_server()
    await asyncio.sleep(2)
    return {"ok": True, "url": f"http://localhost:{PROMPTFOO_PORT}", "error": None}


@router.post("/run")
async def run_static_eval():
    """Statik YAML (6 senaryo) ile eval'i arka planda başlatır."""
    if not _npx_available():
        return {"ok": False, "error": "npx bulunamadı.", "started": False}
    if not CONFIG_FILE.exists():
        return {"ok": False, "error": "evals/promptfooconfig.yaml bulunamadı.", "started": False}
    try:
        subprocess.Popen(
            ["npx", "promptfoo@latest", "eval", "--config", str(CONFIG_FILE), "--no-cache"],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {"ok": True, "started": True, "message": "Statik eval başladı (≈5-10 dk)."}
    except Exception as e:
        return {"ok": False, "error": str(e), "started": False}
