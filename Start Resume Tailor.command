#!/bin/bash
# Double-click this file in Finder. It runs start.sh and then waits, so a setup
# error stays readable in the window instead of vanishing.
cd "$(dirname "$0")" || exit 1

bash start.sh
status=$?

if [ "$status" -ne 0 ]; then
  echo
  read -r -p "Press Return to close."
fi
