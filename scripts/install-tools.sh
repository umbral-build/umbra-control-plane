#!/usr/bin/env bash
# Install pinned tools on a GitHub-hosted Ubuntu runner, output suppressed.
# Usage: install-tools.sh [--rust VER] [--wasm32] [--nextest] [--wasm-bindgen]
#                         [--pnpm VER] [--bun VER] [--pyyaml VER] [--apt "PKG..."]
# Binary downloads are checked against SHA-256 sums pinned here.
set -euo pipefail
NEXTEST=0.9.151
NEXTEST_SHA256=1d4ce302b820c41f4b89c5fb9bce45f0f0c94882c1cf08fc360caf08be6e7df4
WASM_BINDGEN=0.2.128
WASM_BINDGEN_SHA256=b51f0208fdff83515a787bd8ab9ac5865ed84dabb66d0c709957bb59793c645f
bin=$HOME/.cargo/bin
quiet() { "$@" >/dev/null 2>&1 || { echo "::error::tool install failed: $1 $2"; exit 1; }; }
fetch() {  # url sha256 -> extracted into a temp dir printed on stdout
  local dir; dir=$(mktemp -d)
  quiet curl -fsSL --retry 3 -o "$dir/archive.tar.gz" "$1"
  echo "$2  $dir/archive.tar.gz" | sha256sum -c --status || { echo "::error::checksum mismatch for $1" >&2; exit 1; }
  tar -xzf "$dir/archive.tar.gz" -C "$dir"
  echo "$dir"
}
while (($#)); do
  case $1 in
    --rust) quiet rustup toolchain install "$2" --profile minimal -c rustfmt,clippy; rust=$2; shift 2 ;;
    --wasm32) quiet rustup target add --toolchain "${rust:?--rust first}" wasm32-unknown-unknown; shift ;;
    --nextest)
      dir=$(fetch "https://github.com/nextest-rs/nextest/releases/download/cargo-nextest-$NEXTEST/cargo-nextest-$NEXTEST-x86_64-unknown-linux-gnu.tar.gz" "$NEXTEST_SHA256")
      install -m 0755 "$dir/cargo-nextest" "$bin/cargo-nextest"; shift ;;
    --wasm-bindgen)
      dir=$(fetch "https://github.com/wasm-bindgen/wasm-bindgen/releases/download/$WASM_BINDGEN/wasm-bindgen-$WASM_BINDGEN-x86_64-unknown-linux-musl.tar.gz" "$WASM_BINDGEN_SHA256")
      install -m 0755 "$dir/wasm-bindgen-$WASM_BINDGEN-x86_64-unknown-linux-musl/wasm-bindgen" "$bin/wasm-bindgen"; shift ;;
    --pnpm) quiet npm install -g --no-fund --no-audit "pnpm@$2"; shift 2 ;;
    --bun) quiet npm install -g --no-fund --no-audit "bun@$2"; shift 2 ;;
    --pyyaml) quiet python3 -m pip install -q --disable-pip-version-check --no-deps "PyYAML==$2"; shift 2 ;;
    --apt) quiet sudo apt-get update -qq; quiet sudo apt-get install -y -qq --no-install-recommends $2; shift 2 ;;
    *) echo "::error::unknown option $1"; exit 2 ;;
  esac
done
echo "tools ready"
