#!/bin/zsh
set -eu
cd "$(dirname "$0")"
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
./scripts/setup.sh
exec .venv/bin/python -m server.launch "$@"
