#!/bin/sh
# Print the Python to use, for the Makefile and make-bin.sh: MEDIA_TAGGER_PYTHON when set,
# else the named conda env's (py311 by default). With no name given and no py311 env,
# python3 from PATH.
#
# Usage: scripts/env-python.sh [ENV_NAME]
set -eu

if [ -n "${MEDIA_TAGGER_PYTHON:-}" ]; then
    echo "$MEDIA_TAGGER_PYTHON"
    exit 0
fi

named=${1:-}
env_name=${named:-py311}
problem="conda not found"
for conda in "${CONDA_EXE:-}" "$(command -v conda 2>/dev/null || true)" \
    "$HOME/miniconda3/bin/conda" "$HOME/anaconda3/bin/conda" "$HOME/miniforge3/bin/conda"; do
    if [ -n "$conda" ] && [ -x "$conda" ]; then
        prefix=$("$conda" env list | awk -v name="$env_name" '$1 == name { print $NF }')
        if [ -n "$prefix" ]; then
            echo "$prefix/bin/python"
            exit 0
        fi
        problem="no conda env named '$env_name' (see: conda env list)"
        break
    fi
done
if [ -z "$named" ] && command -v python3 >/dev/null 2>&1; then
    command -v python3
    exit 0
fi
echo "env-python: $problem; set MEDIA_TAGGER_PYTHON to the Python to use" >&2
exit 1
