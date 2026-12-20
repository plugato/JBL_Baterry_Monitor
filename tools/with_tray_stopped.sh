#!/usr/bin/env bash
# Runs a command with the tray service stopped, and ALWAYS restarts it afterwards.
set -u
SVC=jbl-quantum910-tray.service
WAS_ACTIVE=0
systemctl --user is-active --quiet "$SVC" && WAS_ACTIVE=1
restore() { [ "$WAS_ACTIVE" = 1 ] && systemctl --user start "$SVC"; }
trap restore EXIT
[ "$WAS_ACTIVE" = 1 ] && systemctl --user stop "$SVC"
sleep 1
"$@"
