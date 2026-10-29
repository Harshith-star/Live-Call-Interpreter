> **Single-command edition:** Users do not need to type any of the installation or test commands described in older copies of this guide. Start `PS1.bat` once and use its control menu: **2 = FLEURS benchmark, 3 = model health, 4 = export diagnostics, 5 = logs, 7 = stop**. For Android, open the automatically provided phone onboarding page; CA installation still requires manual approval. The detailed instructions below are retained for judges and advanced troubleshooting only.

# Complete PS1 testing procedure — Windows server, Windows caller, Android caller

**Scope:** This guide tests the mandatory features plus engineering improvements, **not** dubbing, four calls, or TURN/TLS. It never substitutes local LAN observations for the competition's final Azure/network-shaped measurements.

## A. Requirements and preparation

- Laptop: Windows 10/11, Docker Desktop (Linux containers/WSL2), 12 GB RAM recommended minimum for the *first local experiment*, 4+ CPU threads. Your server uses CPU for all inference even if Windows has an NVIDIA GPU.
- Phone: Chrome on Android. Both devices on the **same private Wi-Fi**. Do not use mobile data for the first call; disable phone mobile data during the initial LAN test if Chrome swaps networks.
- Laptop available TCP ports **443, 8080, 7881** and UDP **50000–50020**. Check VPN, guest Wi-Fi client isolation, hotel hotspot firewalls, and Windows Defender. Use headphones to avoid acoustic feedback.
- Internet is needed **only for first-time downloads** of Docker images, Python/npm packages, and model weights. Actual caption inference is local and requires no paid/free inference API.
- **Keep `.env` and `ps1-local-ca.crt` private.** The certificate is a local root CA; only install one created by your own laptop and remove it from Android/Windows trust stores after testing.

## B. Install and start on the Windows laptop

1. Extract `PS1_Core_Release.zip` to a normal folder, e.g. `C:\PS1\`. Do not run inside the ZIP.
2. Install Docker Desktop and enable Linux/WSL2 containers. Open Docker Desktop and verify it says running.
3. Connect the laptop to the same Wi-Fi you intend to use on the phone.
4. Double-click **`START_PS1_WINDOWS.bat`**, select your Wi-Fi adapter if multiple are shown. Do **not** run it as administrator unless you specifically need to change firewall rules. The launcher generates `.env` secrets and stores your private LAN IP there.
5. If Windows firewall blocks incoming LAN traffic, right-click PowerShell → **Run as administrator** and run `./ALLOW_LAN_FIREWALL_ADMIN.ps1` **only while connected to a trusted home Wi-Fi**. Do not expose your Docker ports on a public router/internet.
6. Confirm services:

```powershell
cd C:\PS1
# Use the actual extracted path if different.
docker compose -f compose.lan.yml ps
docker compose -f compose.lan.yml logs --tail=100 worker
docker compose -f compose.lan.yml logs --tail=100 livekit
```

7. Wait until the app reports AI readiness. Use the actual IP printed by your launcher:

```powershell
curl.exe https://YOUR_LAPTOP_IP/api/health
# Expected structure: {"ok":true,"service":"control-plane","ai_status":"ready"}
```

`ready` only means models initialized and worker heartbeat is active; it is **not** proof of translation accuracy or full end-to-end functionality. If worker says unavailable, inspect its logs before speaking.

## C. Enable trusted local HTTPS for Android microphone

1. Open the launcher-provided `http://YOUR_LAPTOP_IP:8080/ps1-local-ca.crt` in Chrome on Android, on the same Wi-Fi.
2. In Android Settings, find **Install a certificate → CA certificate**, and install that local root CA. Android may display a high-trust warning. **Do not** import any certificate someone else sends you.
3. Restart Android Chrome and visit `https://YOUR_LAPTOP_IP`. Check that it loads without certificate warnings and microphone permissions can be granted.
4. Windows's CurrentUser certificate import should be done by the launcher; if Chrome still distrusts it, inspect local CA trust rather than pressing through the warning.
5. After your PS1 testing finishes, remove the local CA from Android's user-installed CA store and Windows's user Trusted Root store. If you don't want to trust a local CA, you need a genuine trusted HTTPS domain/tunnel instead; plain HTTP to a LAN IP does not reliably support `getUserMedia` on Android.

## D. Real laptop ↔ Android call

1. On laptop Chrome, open `https://YOUR_LAPTOP_IP`, enter `Laptop`, select **English**, create private call, grant mic.
2. Click **Invite** and copy the **entire invitation link**, including its `#invite=...` URL fragment. Open it on Android Chrome. Never post the invite publicly.
3. On Android enter `Mobile`, select **Hindi**, grant mic, join.
4. Verify **both ways**: laptop hears Android's original speech; Android hears laptop's original speech. Do not use captions as proof that the original WebRTC audio is flowing.
5. Speak distinct **short utterances** to exercise captions. Example: laptop speaks *“Where is the station?”* and Android should see Hindi. Android speaks *“मुझे आपकी आवाज़ सुनाई दे रही है।”* and laptop should see English. Verify caption meaning manually.
6. Check call state, `ai_status=ready`, at least one final caption **per direction**, no stale captions from another room, and microphone mute/unmute. Export CSV and JSON from **Live diagnostics**.
7. End and recreate the room with languages reversed. Verify the model path both ways again. Close both clients when done.

### Inspect and interpret diagnostics

The dashboard refreshes about every 5 seconds: WebRTC RTT, jitter, received packet loss, ASR p95, MT p95, worker queue, estimated caption latency, trend line, threshold alerts and per-direction details. JSON export contains full metric events and summary; CSV is easier for Excel. Data persists in SQLite in the `room-data` Docker named volume even after `down` (without `-v`).

**Do not call the dashboard's VAD estimated caption p95 the official PS1 score.** The benchmark below measures actual fixture phrase-end → browser caption paint and counts missing phrases; RTT, speech recognition and transport stages are separate quantities.

## E. 10-second no-reload reconnection test

1. Keep both callers on the live call. Write down the time and the last displayed caption.
2. **On Android only**, turn off Wi-Fi for exactly **10 seconds**; do not shut off the laptop Wi-Fi, because it is the server. Then turn Android Wi-Fi back on.
3. The app should display **Reconnecting…** while disconnected, then recover on the same page. If it fails, use Retry connection, but record that as a failure of the auto-recovery acceptance test.
4. Speak **new phrases after reconnection** and confirm *both* original voice and fresh translated captions return. Verify old stale captions are not replayed. Check the persisted `reconnect_outage_ms`, `caption_stale` and `connection_state` samples.
5. Repeat from laptop side only if you can impair that browser's networking **without** disabling the laptop's server networking (e.g. a separate Linux test client); do not turn off the server's Wi-Fi.

## F. Two simultaneous calls (mandatory)

- A single 1:1 call **does not meet** the two-call requirement.
- Create two rooms using **four independent browser identities** (two regular browser profiles plus two other independent browser profiles/devices; do not duplicate a session link or it may replace the same seat).
- Each room has one English speaker and one Hindi speaker. Check four active seats, two active original-audio paths, two directions and no caption cross-room leak. A third seat in the same room must be denied; creation of a third simultaneous room must be rejected with `server_busy`.
- For consistent 4-client automated browser runs, see step G. On your 12-GB laptop, close other applications; if containers exhaust RAM, record that failure honestly.

## G. FLEURS / headless Chrome benchmark — **100+ spoken phrases**

**Run this from Windows PowerShell** while the stack is already healthy. Python 3.11 is recommended for the benchmark runner. This client-side test code is separate from the Docker application.

```powershell
cd C:\PS1
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-benchmark.txt
.\.venv\Scripts\python.exe -m playwright install chromium
# Downloads a fixed local corpus of 60 short English + 60 short Hindi clips.
.\.venv\Scripts\python.exe scripts\prepare_fleurs.py --per-language 60 --max-seconds 4.5
# The app must already show ai_status: ready.
.\.venv\Scripts\python.exe scripts\bench_browser.py --url https://YOUR_LAPTOP_IP --calls 2 --out results\browser_trace.jsonl
.\.venv\Scripts\python.exe scripts\analyze_caption_trace.py results\browser_trace.jsonl
```

`prepare_fleurs.py` streams public FLEURS test clips from the Hugging Face dataset; you need an internet connection during that **setup step only**. If the source dataset decoder/version changes, the installer may need adjustment; record an explicit error rather than replacing FLEURS with synthetic text. The manifest records fixture filenames, source language, transcription, duration and SHA-256. **No audio clips are bundled in the source ZIP.**

The benchmark launches headless Chromium contexts with fake-media flags, replaces their microphone track with deterministic WAV playback, creates two private rooms, runs English → Hindi and Hindi → English clips simultaneously, and saves **phrase-end-to-render** traces to `results/browser_trace.jsonl`. It matches source-speaker identity and destination caption render events. Missing/late/error events are retained, not silently filtered. Actual browser `AudioBufferSourceNode.onended` plus remote `requestAnimationFrame` timestamps form the reference (same test-host clock). This is an instrumented *browser fixture* rather than a human's physical speech boundary, and model accuracy requires independent bilingual review.

**Acceptance interpretation:** At least 100 fixtures, measured raw p95 ≤3000ms, both directions, no unaccounted-for missing captions, two concurrent calls and repeatable raw trace; then separately demonstrate shaped-network audio and blackout handling. A good 1-call LAN trace alone is not enough. Run `--calls 1` only as a *debugging preliminary*, never as final proof.

## H. Poor-network acceptance (requires an isolated Linux client test environment)

**Windows Wi-Fi alone does not emulate the official specified 4G.** Use Linux clients in their own network namespace/container with `CAP_NET_ADMIN` and IFB support, and run **only inside those isolated clients**:

```bash
export PS1_CLIENT_NETNS=YES
sudo -E bash scripts/netem_client_namespace.sh eth0 on
# Verify live WebRTC RTT near 150ms, 3% loss, and 1.5Mb/s: inspect tc -s qdisc.
# Place each headless Chromium client in its own shaped namespace for a full official test.
sudo tc -s qdisc show dev eth0
sudo -E bash scripts/blackout_10s_client.sh
sudo -E bash scripts/netem_client_namespace.sh eth0 off
```

The shaping script attaches a 75ms/3%/1.5Mbit netem qdisc to egress **and** the client's ingress redirect IFB (approximate 150ms added RTT). Actual achieved RTT must be measured; ingress rules depend on Linux/IFB support and won't work as-is in normal Windows PowerShell. Do **not** apply these scripts to the host's SSH interface or to your laptop server networking. Audio intelligibility still requires a listening check on live speakers under loss.

## I. Security, logs and troubleshooting

- Invalid invite denied; a third participant denied; cross-room captions never displayed; revoke test from host can call `POST /api/rooms/{id}/remove-guest` with its session secret (admin-only).
- Check for `room_full`, `server_busy`, `session_revoked`, worker load errors in API response or logs.
- If API health is ready but captions are missing: `docker compose -f compose.lan.yml logs -f worker` and check whether the audio worker subscribed to each track and emitted captions.
- If audio not connected but UI does load: inspect the LiveKit logs and firewall **UDP 50000–50020, TCP 7881**. The app's HTTPS alone does not establish a media connection.
- If phone browser cannot open HTTPS: recheck the Caddy local CA, Windows private-LAN firewall settings, LAN IP and same-Wi-Fi assumption.
- If memory spikes or worker segments are dropped: close unrelated applications; compare `caption_worker_queue_ms`, ASR and MT p95 in JSON. Do **not** hide failing samples.
- Save redacted logs and screenshots with the JSONL/CSV/JSON artifacts. **Do not share `.env`, the CA's private key, session secrets, or private invite links.**

## J. Cleanup

```powershell
# Stops services, keeps models and SQLite measurements.
docker compose -f compose.lan.yml down
# NEVER use down -v unless you explicitly intend to erase the model cache and logs.
```

Remove the temporary local CA after your last phone test. Keep anonymized exported diagnostics and raw fixture traces for the evaluation report. See `docs/MEASUREMENT_REPORT_TEMPLATE.md` and `docs/SUBMISSION_CHECKLIST.md`.

**Validation boundary:** The distributed source has automated Python/API tests and syntax checks; actual Docker image build, live Android permission and live WebRTC/AI runtime must be validated on the user's machine. A downloaded ZIP or successful unit tests are not evidence of the ≥100-phrase PS1 benchmark passing.
