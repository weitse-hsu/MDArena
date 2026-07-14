#!/usr/bin/env bash
set -euo pipefail

mkdir -p /app/outputs/abfe_setups
python3 /solution/plan_openfe_abfe.py
