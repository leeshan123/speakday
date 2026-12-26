#!/bin/zsh
# Run from the project directory. Install project-local components only.
set -eu
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
mkdir -p tmp models
if ! .venv/bin/python -c 'import fastapi, uvicorn, pymupdf, reportlab, multipart, pywhispercpp, httpx, jwt, cryptography, cmudict' 2>/dev/null; then
  command -v uv >/dev/null || { echo '이 Mac의 uv 설치를 확인하세요.'; exit 1; }
  if ! .venv/bin/python -c 'import sys; assert sys.version_info[:2]==(3,12)' 2>/dev/null; then
    if [[ -d .venv ]]; then mv .venv "tmp/venv-backup-$(date +%Y%m%d%H%M%S)"; fi
    uv venv --python 3.12 .venv
  fi
  uv pip sync requirements.txt
fi
if [[ ! -f dist/index.html ]]; then
  [[ -x node_modules/.bin/vite ]] || npm ci --no-audit --no-fund
  npm run build
fi
if [[ "${SPEAKDAY_SKIP_MODELS:-0}" == "1" ]]; then exit 0; fi
model_revision=5359861c739e955e79d9a303bcbc70fb988958b1
verify_speakday_voice_model() {
  .venv/bin/python -B - "$1" "$2" <<'PY'
import hashlib, sys
with open(sys.argv[1], "rb") as stream:
    sys.exit(hashlib.file_digest(stream, "sha256").hexdigest() != sys.argv[2])
PY
}
install_speakday_voice_model() {
  local name="$1" digest="$2" dest="models/ggml-$1.bin" partial
  if [[ -s "$dest" ]] && verify_speakday_voice_model "$dest" "$digest"; then
    return 0
  fi
  echo "로컬 음성 인식 모델 $name 을 준비합니다."
  partial="$(mktemp "models/.$name-XXXXXXXX")" || return 1
  if curl --proto '=https' --proto-redir '=https' -fsSL --connect-timeout 8 --max-time 900 --retry 1 \
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/$model_revision/ggml-$name.bin" -o "$partial" &&
     verify_speakday_voice_model "$partial" "$digest" &&
     mv "$partial" "$dest"; then
    return 0
  fi
  unlink "$partial"
  return 1
}

install_speakday_voice_model base.en a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002 ||
  echo '보조 음성 모델을 준비하지 못했어요.'
install_speakday_voice_model small.en c6138d6d58ecc8322097e0f987c32f1be8bb0a18532a3f88f734d1bbf9c41e5d ||
  echo 'small.en을 준비하지 못했어요. 사용 가능한 다른 모델을 확인합니다.'
install_speakday_voice_model medium.en cc37e93478338ec7700281a7ac30a10128929eb8f427dda2e865faa8f6da4356 ||
  echo 'medium.en을 준비하지 못했어요. 사용 가능한 다른 모델을 확인합니다.'
install_speakday_voice_model large-v3-turbo 1fc70f774d38eb169993ac391eea357ef47c88757ef72ee5943879b7e8e2bc69 ||
  echo 'large-v3-turbo를 준비하지 못했어요. 사용 가능한 모델이 없으면 직접 입력해 주세요.'
