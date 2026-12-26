#!/usr/bin/env bash
# Build the example tables, then check them. First time: npm install && pip install -r requirements.txt
set -euo pipefail
cd "$(dirname "$0")"
node scripts/build_tables.js example/config.json example/example_tables.docx
python3 scripts/verify_tables.py example/config.json example/example_tables.docx
python3 scripts/check_significance.py example/config.json example/example_tables.docx
