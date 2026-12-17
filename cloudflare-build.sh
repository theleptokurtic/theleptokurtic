#!/usr/bin/env bash
# Cloudflare Pages build command:  bash cloudflare-build.sh      Output directory: site
set -euo pipefail
python3 -m pip install --quiet -e .
lepto build-site --out site --notebooks-dir /tmp/notebooks --repo "${LEPTO_REPO:-trbaluv30/theleptokurtic}"
