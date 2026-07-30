#!/usr/bin/env bash
set -u

uvx --from 'harbor-rewardkit==0.1.*' --with 'physical_validation' --with numpy rewardkit /tests
