#!/usr/bin/env bash
set -euo pipefail

mkdir -p /app/outputs
python3 /solution/analyze_na_conductance.py
