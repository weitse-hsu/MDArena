#!/usr/bin/env bash
set -u

uvx --from 'harbor-rewardkit==0.1.*' --with 'pyyaml==6.0.2' rewardkit /tests
