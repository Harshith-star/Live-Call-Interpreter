#!/usr/bin/env bash
# TWO-WAY 4G shaping for an isolated Linux client namespace/container ONLY.
# Requires CAP_NET_ADMIN + IFB kernel support; never run on server/SSH NIC.
set -euo pipefail
: "${PS1_CLIENT_NETNS:?Set PS1_CLIENT_NETNS=YES only inside an isolated client namespace}"
[[ "$PS1_CLIENT_NETNS" == YES ]] || { echo 'Refusing to touch host network.' >&2; exit 2; }
IFACE="${1:-eth0}"; MODE="${2:-on}"; IFB=ifb_ps1
[[ "$IFACE" =~ ^[a-zA-Z0-9_.-]+$ ]] || exit 2
if [[ "$MODE" == on ]]; then
    (ip link show "$IFB" >/dev/null 2>&1 || ip link add "$IFB" type ifb) || {
      echo 'IFB unavailable; ensure Linux kernel ifb module and CAP_NET_ADMIN.' >&2;exit 1; }
    ip link set "$IFB" up
    tc qdisc replace dev "$IFACE" root netem delay 75ms 20ms distribution normal loss 3% rate 1.5mbit
    tc qdisc replace dev "$IFACE" handle ffff: ingress
    tc filter replace dev "$IFACE" parent ffff: protocol all prio 10 u32 match u32 0 0 action mirred egress redirect dev "$IFB"
    tc qdisc replace dev "$IFB" root netem delay 75ms 20ms distribution normal loss 3% rate 1.5mbit
    echo 'Two directions each: 75±20 ms, 3% loss, 1.5Mbit/s; inspect tc -s and actual WebRTC RTT.'
elif [[ "$MODE" == off ]]; then
    tc qdisc del dev "$IFACE" root 2>/dev/null || true
    tc qdisc del dev "$IFACE" ingress 2>/dev/null || true
    ip link del "$IFB" 2>/dev/null || true
else
    echo 'Usage: PS1_CLIENT_NETNS=YES bash scripts/netem_client_namespace.sh eth0 on|off' >&2;exit 2
fi
