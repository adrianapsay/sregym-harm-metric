#!/bin/bash
# Build poster.pdf with LuaLaTeX (via latexmk + .latexmkrc) and write a small PNG preview.
set -euo pipefail
cd "$(dirname "$0")"
latexmk -quiet poster.tex
if command -v sips >/dev/null; then   # macOS
  sips -s format png poster.pdf --out poster_preview.png >/dev/null
fi
grep -E 'Overfull \\vbox|Citation .* undefined' poster.log || echo "layout OK (no overfull columns, all citations resolved)"
ls -la poster.pdf
