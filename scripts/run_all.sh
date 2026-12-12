#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
for s in v4_build v4_analysis v4_age v4_robust v4_stress v4_figs; do echo "== $s"; python3 $s.py; done
