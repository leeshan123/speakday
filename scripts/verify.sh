#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
mkdir -p tmp
export TOEIC_HOME="$(mktemp -d "$PWD/tmp/verify-XXXXXXXX")"
export PYTHONDONTWRITEBYTECODE=1
if [[ -f data/items.json && -f tools/catalog_verify.py ]]; then
  .venv/bin/python tools/catalog_verify.py
fi
.venv/bin/python -m pytest -q --tb=short
npm run build
.venv/bin/python - <<'PY'
from server.voice import _installed, model_name, model_names
installed = [name for name, _ in _installed()]
primary = ["small.en", "medium.en", "large-v3-turbo"]
from server.core import DEMO
if not DEMO or installed:
    assert installed == [*primary, "base.en"], "음성 모델 검사 실패. scripts/setup.sh로 재설치하세요."
    assert model_names() == primary
    assert model_name() == "small.en"
    print("음성 인식 모델 검증 완료 · " + ", ".join(installed))
else:
    print("예제 모드 · 로컬 음성 모델 검사 생략")
from server.main import app
assert app.title=='Speakday'
print('음성 모델 및 로컬 서버 확인 완료')
PY
if [[ "${1:-}" == "--browser" && -f scripts/browser.mjs && -f data/items.json ]]; then
  node scripts/browser.mjs --plan --speech
  node scripts/browser.mjs --native
  node scripts/browser.mjs --plan --speech --exam
  node scripts/practice-browser.mjs
fi
