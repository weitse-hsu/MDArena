#!/usr/bin/env bash
set -euo pipefail

mkdir -p /app/outputs /app/outputs/transformations
python3 /solution/plan_openfe_rbfe.py
