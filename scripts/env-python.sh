#!/bin/sh
# Print the Python of a conda env (py311 by default), for the Makefile and make-bin.sh.
# MEDIA_TAGGER_PYTHON, when set, wins over the env lookup.
#
# Usage: scripts/env-python.sh [ENV_NAME]
set -eu

if [ -n "${MEDIA_TAGGER_PYTHON:-}" ]; then
    echo "$MEDIA_TAGGER_PYTHON"
    exit 0
fi

env_name=${1:-py311}
for conda in "${CONDA_EXE:-}" "$(command -v conda 2>/dev/null || true)" \
    "$HOME/miniconda3/bin/conda" "$HOME/anaconda3/bin/conda" "$HOME/miniforge3/bin/conda"; do
    if [ -n "$conda" ] && [ -x "$conda" ]; then
        prefix=$("$conda" env list | awk -v name="$env_name" '$1 == name { print $NF }')
        if [ -z "$prefix" ]; then
            echo "env-python: no conda env named '$env_name' (see: conda env list)" >&2
            exit 1
        fi
        echo "$prefix/bin/python"
        exit 0
    fi
done
echo "env-python: conda not found; set MEDIA_TAGGER_PYTHON to the Python to use" >&2
exit 1
