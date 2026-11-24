#!/bin/bash
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  python3 install.py --run
else
  echo "Python 3 is not installed. Get it from https://www.python.org/downloads/"
  read -r -p "Press Return to close. " _
fi
