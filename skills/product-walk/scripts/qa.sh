#!/usr/bin/env bash
# Atlas's wrapper for qa.py (product-walk's CHANGES.md): skill_run copies a helper into a fresh
# folder on every call, so qa.py keeps its state in one folder of the cloud computer instead.
export QA_HOME="${QA_HOME:-$HOME/startup-qa}"
exec python3 "$ATLAS_SKILL_DIR/scripts/qa.py" "$@"
