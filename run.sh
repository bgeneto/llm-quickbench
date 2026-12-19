#!/usr/bin/env bash
# Runs quickbench in a throwaway container (model-written code is executed there, not on your host).
# Usage: ./run.sh --url http://localhost:8080/v1 --key KEY --name my-run [other quickbench options]
# QB_URL / QB_KEY / QB_MODEL environment variables are used when the flags are omitted.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p results
args=$(printf '%q ' "$@")
docker run --rm --network host -v "$PWD":/qb -w /qb -v quickbench-pip:/root/.cache/pip \
  -e PYTHONDONTWRITEBYTECODE=1 -e QB_URL -e QB_KEY -e QB_MODEL --memory 4g --pids-limit 512 python:3.12-slim \
  sh -c "pip install -q --root-user-action=ignore --disable-pip-version-check -r requirements.txt \
         && python -m quickbench.run $args; rc=\$?; chown -R $(id -u):$(id -g) results; exit \$rc"
