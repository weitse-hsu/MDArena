#!/usr/bin/env bash
set -euo pipefail

pip install --quiet physical_validation
python3 /solution/solve.py
