#!/bin/bash
# Packages src/ as dist/Calendar.alfredworkflow.
set -euo pipefail
cd "$(dirname "$0")"
python3 -c 'import plistlib; print("version", plistlib.load(open("src/info.plist","rb"))["version"])'
mkdir -p dist
rm -f "dist/Calendar.alfredworkflow"
(cd src && zip -q -X -r "../dist/Calendar.alfredworkflow" . -x '.DS_Store' -x '*/__pycache__/*')
echo "built dist/Calendar.alfredworkflow"
