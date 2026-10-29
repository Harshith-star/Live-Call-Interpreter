#!/usr/bin/env bash
# Execute ONLY inside a disposable Linux network namespace/container used as
# a browser/client. Do NOT run against a production VM primary NIC or SSH link.
set -euo pipefail
IFACE=${1:-eth0}
CMD=${2:-on}
if [[ $CMD == on ]]; then
    tc qdisc replace dev "$IFACE" root netem delay 75ms 20ms distribution normal loss 3% rate 1.5mbit
    echo 'Client egress: approx 75 ms one-way added delay, 3% loss, 1.5 Mbps.'
    echo 'Configure the reverse direction separately for ~150 ms RTT; measure actual network RTT.'
elif [[ $CMD == off ]]; then
    tc qdisc del dev "$IFACE" root 2>/dev/null || true
else
    echo 'Usage: netem_example.sh eth0 on|off' >&2; exit 2
fi
