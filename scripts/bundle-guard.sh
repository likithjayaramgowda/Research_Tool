#!/usr/bin/env bash
# Bundle guard (outstanding since slice 0.3): fail if a heavy library can reach the API's
# Vercel bundle. Vercel's Python bundle limit is 500 MB, and both litlens-api and the shared
# litlens-core end up in it, so Docling and PyTorch must stay in the worker only (CLAUDE.md).
#
# It reads the locked dependency tree, so it checks everything pulled in indirectly too.
# Usage: scripts/bundle-guard.sh [package ...]   (default: litlens-core litlens-api)
set -euo pipefail

forbidden='docling|torch|torchvision|transformers|onnxruntime'
packages=("$@")
[ ${#packages[@]} -eq 0 ] && packages=(litlens-core litlens-api)

status=0
for package in "${packages[@]}"; do
  tree=$(uv tree --locked --no-dev --package "$package")
  # Tree lines look like "│   ├── torch v2.5.1"; match the package name, not a substring.
  hits=$(grep -Ei "(^|[ ─])(${forbidden})(-[a-z0-9-]+)? v[0-9]" <<<"$tree" || true)
  if [ -n "$hits" ]; then
    echo "FAIL: $package depends on a heavy library that belongs in the worker only:" >&2
    echo "$hits" >&2
    status=1
  else
    echo "ok: $package has no docling or torch in its dependency tree"
  fi
done
exit $status
