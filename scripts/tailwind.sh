#!/usr/bin/env sh
# Build static/css/app.css with the Tailwind standalone CLI (no Node needed).
# Usage: scripts/tailwind.sh          build once, minified
#        scripts/tailwind.sh --watch  rebuild on template changes
# The CLI is downloaded once into .bin/ and checked against a pinned SHA-256.
# The built CSS is committed, so the Docker image and servers never need this script.
set -eu

VERSION="v4.3.5"
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)  ASSET="tailwindcss-linux-x64";   SHA="e47695cee3f0d90623a91f3939b08bdee610eb5ad99340adff9d4145b284d6cc" ;;
  Linux-aarch64) ASSET="tailwindcss-linux-arm64"; SHA="ffcd0d21dbd7c605dc12743ff0c0b47debc963c86b399674084c1c8f2c96ecad" ;;
  Darwin-arm64)  ASSET="tailwindcss-macos-arm64"; SHA="f3f4f5d1727e2b693b8f1c9a1492b5dd87008c86ea286bee1589cb458e6235fc" ;;
  Darwin-x86_64) ASSET="tailwindcss-macos-x64";   SHA="a63702686a3ed048b3135d84a73be49ea9d47f880c9b20e54b3ef60934ad8cdf" ;;
  *) echo "Unsupported platform; on Windows download tailwindcss-windows-x64.exe $VERSION by hand." >&2; exit 1 ;;
esac

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/.bin/tailwindcss-$VERSION"

if [ ! -x "$BIN" ]; then
  mkdir -p "$ROOT/.bin"
  curl -fsSL -o "$BIN.tmp" "https://github.com/tailwindlabs/tailwindcss/releases/download/$VERSION/$ASSET"
  if command -v sha256sum >/dev/null 2>&1; then
    ACTUAL="$(sha256sum "$BIN.tmp" | cut -d' ' -f1)"
  else
    ACTUAL="$(shasum -a 256 "$BIN.tmp" | cut -d' ' -f1)"
  fi
  if [ "$ACTUAL" != "$SHA" ]; then
    rm -f "$BIN.tmp"
    echo "Checksum mismatch for $ASSET" >&2
    exit 1
  fi
  chmod +x "$BIN.tmp"
  mv "$BIN.tmp" "$BIN"
fi

cd "$ROOT"
if [ "${1:-}" = "--watch" ]; then
  exec "$BIN" -i assets/css/input.css -o static/css/app.css --watch
fi
exec "$BIN" -i assets/css/input.css -o static/css/app.css --minify
