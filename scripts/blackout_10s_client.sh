#!/usr/bin/env bash
# Must run INSIDE isolated Linux client netns/container, not Windows server.
set -euo pipefail
[[ "${PS1_CLIENT_NETNS:-}" == YES ]] || { echo 'For isolated Linux client namespace ONLY.' >&2; exit 2; }
undo() { iptables -D OUTPUT -j DROP 2>/dev/null || true; iptables -D INPUT -j DROP 2>/dev/null || true; }
trap undo EXIT INT TERM
iptables -I OUTPUT 1 -j DROP
iptables -I INPUT 1 -j DROP
sleep 10
undo
trap - EXIT INT TERM
echo 'Exactly 10 seconds requested. Check actual reconnect events and remote captions.'
