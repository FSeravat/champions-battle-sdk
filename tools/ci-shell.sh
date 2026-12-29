#!/usr/bin/env bash
# GitHub supplies the run step as a temporary script. Fail on errors in
# that script and propagate its exit status through the logging pipeline.
set -o pipefail
bash -eo pipefail "$1" 2>&1 | tee -a "${RUNNER_TEMP:?}/checks.log"
