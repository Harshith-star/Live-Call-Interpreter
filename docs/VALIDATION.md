# PS1 validation worksheet — no manufactured results

## Required pass criteria

1. **Rooms:** exactly 2 simultaneous private 1:1 calls (4 human peers), each with a subscribed mic/audio stream and local worker, all on one 4-vCPU/8-GiB Azure VM.
2. **Translated captions:** ≥100 controlled Hindi/English phrases; p95 ≤3000ms from the **end of spoken phrase at source** to **caption visible on remote screen**. Measure per-direction and overall; log every missing caption.
3. **Voice under weak 4G:** network RTT 150ms, loss 3%, rate 1.5 Mbps; judged intelligible through actual original-audio WebRTC channel.
4. **Recovery:** disable one client's network 10 seconds, restore; no page reload, new speech audible, new translated captions rendered, old transcript events dropped.
5. **Safety:** invalid invite denied, 3rd human rejected, worker hidden, another room's caption never displayed.

## Trace JSONL schema

Each controlled utterance should create one row:

```json
{"phrase_id":"en_001","direction":"en-hi","room":"opaque-room-id","phrase_end_ms":10000,"rendered_ms":12100,"status":"ok"}
{"phrase_id":"hi_002","direction":"hi-en","room":"opaque-room-id","phrase_end_ms":13000,"rendered_ms":null,"status":"missing"}
```

**The two timestamps must belong to a calibrated clock basis** (ideally browser-side controlled microphone fixture/media clock plus remote browser paint mark and measured offset). The engine's VAD audio cutoff isn't a substitute for reference phrase-end. Do not compute a passing p95 from only successful phrases while suppressing the missing sample count.

```
python scripts/analyze_caption_trace.py report.jsonl
```

The script reports p50/p95/max and coverage. It only marks a *candidate* pass if >=100 and no missing/invalid rows and p95<=3000ms; you must still prove both directions, shaped network and two rooms.

## Suggested Linux shaping

Execute `scripts/netem_example.sh` only in an isolated **client namespace**, never on the Azure VM's main SSH NIC. Set both uplink and downlink appropriately; `delay 75ms` on each direction approximates 150ms RTT but actual RTT needs measurement. A separate disposable client namespace is needed for an intentional 10-second blackout.

## Working status

- [x] FastAPI in-process tests for tokens, rooms, seat locks, sessions and capacity
- [x] Synthetic segmentation tests
- [ ] Two real browsers on LiveKit SFU with bidirectional original voice
- [ ] Offline model preprocessing/translation runtime check against actual Hindi/English speech
- [ ] End-to-end web UI caption display across WebRTC worker
- [ ] 10-second reconnection test on physical phone
- [ ] Fixed 100+ FLEURS test corpus and calibrated trace harness
- [ ] ≤3s p95 under two simultaneous calls and shaped network
- [ ] Worker shutdown/room lifecycle hardening + token revocation enforcement
