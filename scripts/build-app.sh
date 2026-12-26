#!/bin/zsh
# Build a local, ad-hoc signed macOS launcher. The project and private data stay put.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
[[ -x .venv/bin/python && -f dist/index.html ]] || ./scripts/setup.sh
mkdir -p tmp
work="$(mktemp -d "$PWD/tmp/build-app-XXXXXX")"
export SWIFT_MODULECACHE_PATH="$PWD/tmp/swift-modules"
mkdir -p "$SWIFT_MODULECACHE_PATH"
target="$PWD/Speakday.app"
defines=()
case "${1:-}" in
  --install) mkdir -p "$HOME/Applications"; target="$HOME/Applications/Speakday.app" ;;
  --smoke) target="$work/Speakday-QA.app"; defines=(-D SPEAKDAY_QA) ;;
  "") ;;
  *) echo '사용법: scripts/build-app.sh [--install | --smoke]' >&2; exit 2 ;;
esac
app="$work/Speakday.app"
mkdir -p "$app/Contents/"{MacOS,Resources}
cp macos/Info.plist "$app/Contents/Info.plist"
if [[ "${1:-}" == "--smoke" ]]; then
  /usr/bin/plutil -replace CFBundleIdentifier -string local.speakday.test "$app/Contents/Info.plist"
fi
printf '%s' "$PWD" > "$app/Contents/Resources/ProjectRoot"
swiftc -module-cache-path "$SWIFT_MODULECACHE_PATH" -target "$(uname -m)-apple-macos14.0"   "${defines[@]}" -swift-version 5 macos/Speakday.swift -o "$app/Contents/MacOS/Speakday"
swift -module-cache-path "$SWIFT_MODULECACHE_PATH" macos/AppIcon.swift "$work/AppIcon.iconset"
iconutil -c icns -o "$app/Contents/Resources/AppIcon.icns" "$work/AppIcon.iconset"
codesign --force --sign - --timestamp=none "$app"
codesign --verify --strict "$app"
if [[ -e "$target" || -L "$target" ]]; then
  [[ ! -L "$target" && "$(/usr/bin/plutil -extract CFBundleIdentifier raw "$target/Contents/Info.plist")" == local.speakday.mac && "$(cat "$target/Contents/Resources/ProjectRoot")" == "$PWD" ]] || { echo '다른 앱이 같은 이름을 사용하고 있습니다.' >&2; exit 1; }
  if pgrep -fx "$target/Contents/MacOS/Speakday" > /dev/null; then
    echo '실행 중인 Speakday를 먼저 종료하세요.' >&2; exit 1
  fi
  mv "$target" "$work/Previous.app"
fi
if ! mv "$app" "$target"; then
  [[ ! -d "$work/Previous.app" ]] || mv "$work/Previous.app" "$target"
  exit 1
fi
echo "$target"
