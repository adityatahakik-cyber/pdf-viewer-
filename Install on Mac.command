#!/bin/bash
# Double-click this in Finder to build PDF_Viewer on macOS.
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  python3 install.py
else
  echo "Python 3 is not installed."
  echo "Install it from https://www.python.org/downloads/ and run this again."
  read -r -p "Press Return to close. " _
fi
