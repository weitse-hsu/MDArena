#!/usr/bin/env bash
set -u

uvx --from 'harbor-rewardkit==0.1.*' --with pandas rewardkit /tests
