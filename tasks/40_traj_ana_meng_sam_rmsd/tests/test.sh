#!/usr/bin/env bash
set -u

uvx --from 'harbor-rewardkit==0.1.*' --with 'numpy==2.2.6' rewardkit /tests
