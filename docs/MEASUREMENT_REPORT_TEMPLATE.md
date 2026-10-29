# PS1 measurement report — blank until measurements exist

Do not report simulated or unit-test values as measured acceptance results.

## Environment

- Test date / operator: **NOT RUN**
- Server: Windows laptop for dev / Azure VM for acceptance: **NOT RUN**
- CPU, available RAM, OS, GPU disabled: **NOT RUN**
- Server commit: **NOT RUN**
- ASR/translation model, versions and licenses: **NOT RUN**
- WebRTC topology, UDP/TCP candidate pair: **NOT RUN**
- Network shaping commands and measured 150ms RTT / 3% loss / 1.5Mbps: **NOT RUN**

## Mandatory result table

| Test | Pass limit | Observed | Evidence |
|---|---|---|---|
| Concurrent calls | 2 rooms / 4 human seats | NOT RUN | LiveKit logs and client IDs |
| Caption phrase-end → paint p95 | ≤3000ms / ≥100 phrases | NOT RUN | JSONL trace / replay harness |
| Caption coverage | Count ALL attempted phrases | NOT RUN | Missing/invalid trace rows |
| Voice under shaped network | Understandable | NOT RUN | Listening notes and RTC stats |
| 10-s blackout recovery | No page reload, voice + new captions | NOT RUN | Timeline, reconnection events |
| Room privacy | Only invited two seats | NOT RUN | API and SFU observation |

**Reporting principle:** include the unsuccessful trials as well as successful trials and keep untouched raw trace artifacts and model metadata. No benchmark proof is implied by a running UI.
