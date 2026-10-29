# PS1 AI assistance / decision log

This is a **starter record**, not a substitute for the team's own complete conversation and decision trail. Only entries backed by actual design changes are included.

| Topic | Assistance / proposed approach | Our decision and reason | How to verify |
|---|---|---|---|
| Media path | WebSocket custom audio vs WebRTC | WebRTC/Opus to isolate original audio from speech-inference queuing and avoid TCP head-of-line blocking | Browser candidate stats and packet-loss test |
| Translation | Try Argos as low-memory baseline, compare IndicTrans2 | Ship Argos as initial CPU baseline; keep opt-in IndicTrans2 gated, isolated, benchmarked | Compare direction output, memory, translation speed |
| Reconnection | Rely on SDK-managed ICE reconnect, plus session refresh path | Retain browser session + manual retry; suppress stale captions; reject revoked session rejoin | 10-s phone Wi-Fi cut; blocked revoked guest |
| Captions | Short silence-endpoint segments | Adaptive 290/430ms VAD based on pending work, with 2600ms max; bound stale queued work | 100+ phrase traces, dropped-segment metrics |
| Metrics | Single estimated caption latency | Keep estimated VAD delay separate from reference fixture phrase-end → remote paint timing | Browser FLEURS trace, raw JSONL and summary |

**Team section to complete honestly before submission:** paste dated prompt excerpts, what you accepted, disagreements, code changes and observed consequences. Do not invent test outcomes or agreement history.
