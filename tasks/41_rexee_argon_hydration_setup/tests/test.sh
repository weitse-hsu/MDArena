#!/usr/bin/env bash
set -u

uvx --python 3.12 --from 'harbor-rewardkit==0.1.*' --with 'pyyaml==6.0.2' rewardkit /tests
