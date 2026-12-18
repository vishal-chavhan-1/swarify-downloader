#!/bin/sh
# Mac / Linux:  ./run.sh        (first run sets everything up)
set -e
cd "$(dirname "$0")"
if [ ! -d venv ]; then
    echo "Setting up Swarify for the first time..."
    python3 -m venv venv
    venv/bin/pip install -r requirements.txt
fi
exec venv/bin/python swarify.py "$@"
