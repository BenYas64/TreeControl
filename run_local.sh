#!/bin/bash
# Runs TreeControl on your Mac in SIMULATOR mode at http://localhost:8077
set -e
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q -r requirements.txt
venv/bin/uvicorn app:app --reload --port 8077
