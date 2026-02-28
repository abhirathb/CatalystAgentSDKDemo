#!/bin/bash
# BeanLoop Agent — interactive chat loop
# Usage: ./run.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV="$SCRIPT_DIR/.venv/bin/python"

"$VENV" "$SCRIPT_DIR/main.py"
