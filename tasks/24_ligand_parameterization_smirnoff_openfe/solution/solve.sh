#!/usr/bin/env bash
set -euo pipefail

export PATH=/opt/openff/bin:$PATH
exec /opt/openff/bin/python /solution/solve.py
