#!/usr/bin/env bash
# Cloudflare build command:  bash cloudflare-build.sh
#   Pages:   output directory "site"
#   Workers: deploy command "npx wrangler deploy" (reads wrangler.jsonc, serves ./site)
set -euo pipefail
python3 --version
python3 -m pip install --quiet -e . 2>/dev/null || python3 -m pip install --quiet --break-system-packages -e .
python3 -m leptokurtic.cli build-site --out site --notebooks-dir /tmp/notebooks --repo "${LEPTO_REPO:-theleptokurtic/theleptokurtic}"
