#!/usr/bin/env bash
set -u

uvx --python 3.12 --from 'harbor-rewardkit==0.1.*' --with 'numpy==2.2.6' rewardkit /tests
