Built as a team project; originally developed at unwanted-user-rgb/PS1

The LAN worker now defaults to multilingual Whisper `small` (CPU int8), with
separate model caches (`/models/asr-small`, `/models/asr-base`). A first run downloads
the selected checkpoint. Translation models warm up before the worker reports ready.
The packaged Stanza sentence splitters load with downloads disabled; ordinary
worker startup no longer depends on fetching remote resource metadata.
Set `ASR_MODEL=base` explicitly only if the lower memory/CPU cost is needed; changing
the model now selects a separate cache instead of silently reusing the previous one.

Speech now uses the bundled neural detector on a rolling 1.024-second window,
checked every 80 ms, and waits for a 500 ms pause. The 8-second safety limit remains
for uninterrupted speech. This replaces the WebRTC detector that could hold segments
open on continuous hum. Recognition uses beam search and an additional
speech filter. Low-confidence or repetitive decoder output is rejected with a
request to repeat, rather than translated. This cannot catch every recognition error.
Each successful caption has a **Heard in English/Hindi** disclosure showing the
recognized source text. Source text goes only to the same call recipient and is not
added to persisted metrics. Argos transcript debug logging is suppressed.

Accuracy takes priority in these defaults: the larger model and longer pause may
increase delay, and no p95 <=3000 ms claim is made. October 28 validation: 42 Python
tests pass. In six controlled synthetic English checks (two sentences, each clean,
with hum and with noise), recognition preserved every word. Capture delay after the
last audible sample was 580-674 ms. The old detector took 4.42-6.43 seconds on the two
hum cases before starting recognition. This comparison isolates capture delay;
recognition, translation, queueing and network delay are additional. Repeated text
can hit the translator cache, so this is not a live caption latency benchmark.
Run `python -m scripts.check_endpoint_latency <fixture-directory>` inside the worker
environment to reproduce with generated 16kHz PCM WAV fixtures and a manifest.
The next call export includes the segment endpoint reason and pause duration.
Real microphone performance and Hindi speech recognition require a two-device retest.

## Docker Desktop first-start recovery (updated October 2026)

If Docker was just installed, the Docker command-line client may exist before its **Linux engine** has started. In this release the launcher **opens Docker Desktop**, **quietly polls the engine until ready**, and only then runs Docker Compose. It no longer throws a PowerShell `NativeCommandError` for a temporary `docker info` failure. Do **not** reinstall Docker because of a missing `docker_engine` named pipe.

If Docker Desktop displays a license acceptance or WSL 2 setup/reboot prompt, Windows requires you to approve it. If a reboot is requested, restart Windows and double-click **`PS1.bat` again**. All PS1 settings and model downloads are kept; there is no second PS1 command. If Docker never becomes ready, this launcher reports exactly that and stops *before* attempting to build PS1.

## Windows PowerShell 5.1 encoding fix

This package corrects a launch failure (`TerminatorExpectedAtEndOfString`) caused by a BOMless UTF-8 Unicode dash in the previous `PS1.ps1`. All distributed `.ps1` launcher files use UTF-8 with BOM, ASCII-only executable content, and CRLF line endings. Extract this release into a new directory (or replace the previous files), then run `PS1.bat` as before.

The 23 automated tests and a static quotation scan passed in the build environment. This is not a live Windows/Docker/Android execution test.

# PS1 — Live Interpreter Call · single-command Windows release

**One command on the Windows laptop** starts the full self-hosted Hindi ↔ English captioned voice-call stack and leaves an interactive control menu for benchmarking, health checks, diagnostics export, and shutdown.

## The only command you type

1. Extract `PS1_ONE_COMMAND_WINDOWS.zip` to a normal folder (e.g. `C:\PS1`). Do not execute from inside the ZIP.
2. Connect the Windows laptop and Android phone to the **same private Wi-Fi** (no guest isolation).
3. Open the extracted folder in PowerShell and run:

```powershell
.\PS1.bat
```

Or simply **double-click `PS1.bat`**. Do not run Python, pip, Node, Playwright, or Docker commands yourself. The launcher generates secrets, installs Docker Desktop through Windows `winget` if available and missing, starts Docker Desktop, picks the Wi-Fi address, asks once for Windows Firewall approval, builds all containers, downloads the models on the worker's first start, trusts the local CA for the current Windows user, checks health, and opens the app in your browser.

**Windows / hardware realities:** Docker Desktop may require approving installation, WSL 2 setup, virtualization, a Windows reboot, or a first-launch terms prompt. If Windows requests a reboot, restart and run **the same one command again**. We cannot silently bypass OS permission prompts. A small desktop with 12 GB RAM may run low on memory while loading the models and browser benchmark concurrently. The first installation needs internet for container packages, dependencies, and public speech-model files; there is **no external AI inference service**.

## Phone connection (one manual Android trust action)

The launcher prints **Laptop call application** (`https://<laptop-IP>`) and **Android phone setup** (`http://<laptop-IP>:8080`). On the phone open the **Android phone setup** link in Chrome. The page has two buttons:

1. Download the laptop's **local CA certificate**. Use Android Settings → Security → Encryption & credentials → **Install a certificate → CA certificate** to trust your laptop's CA. Android may request unlock/PIN and show a security warning. This cannot be performed remotely by a Windows command. Trust only the CA generated by your laptop, and remove it after testing.
2. Tap **Open PS1 call** on that same setup page. Chrome now has a trusted HTTPS origin and can request microphone access.

In the Windows app, select **English** and create a room. Send the full invite link to Android, including `#invite=...`. Android selects **Hindi** and joins. Both people talk normally; translated text appears on the opposite screen while original WebRTC audio remains independent of the speech worker. Use headphones for echo prevention.

## What the single launcher menu does

Once the server starts, the **same terminal session** shows a numbered menu. Press just the number (no extra command):

| Menu | Action |
|---|---|
| `1` | Open Windows laptop call page |
| `2` | Automatically prepare/reuse 120 real FLEURS voice clips, launch **two concurrent browser calls**, compute caption-render latency, save raw JSONL and p50/p95 summary |
| `3` | Read live FastAPI health and offline AI model readiness |
| `4` | Export server logs, live SQLite metrics snapshot and available benchmark traces as a ZIP in `results/` |
| `5` | View web/API/worker/LiveKit logs and model errors |
| `6` | Reprint the phone onboarding URL |
| `7` | Stop containers; keep saved models and measurements |
| `0` | Close menu but keep the server running |

The **first benchmark** also downloads the headless Chromium test image and FLEURS audio if they are not already cached. It should be started **only when menu `3` shows `ai_status: ready`**. Its raw results live at `results/browser_trace.jsonl` and `results/browser_trace_summary.json`. Missing captions are counted as missing, not quietly excluded. A model may meet or miss the required **p95 ≤3000 ms**; no latency result is asserted in advance.

**Measured latency categories:** network RTT/jitter/loss, recognition stage, translation stage, queue delay, estimated live caption delay, plus controlled phrase-end→remote-browser-paint benchmark timings. Only the browser benchmark measures the official phrase-end/display interval. SQLite call metrics remain on a persistent Docker named volume even after stopping the server. Exported JSON/CSV can also be downloaded from the call UI.

## Full manual acceptance walkthrough (after one-command startup)

1. **Audio and captions:** In the single room, speak English on Windows and verify Hindi captions on Android; speak Hindi on Android and verify English captions on Windows. Confirm original audio is audible both ways, microphone mute works, and translation outages don't cut voice.
2. **Reconnection:** While both sides are in the call, switch **Android Wi-Fi off for exactly 10 seconds** then back on. Leave the app open. Confirm the UI reports reconnection, original audio returns, and **fresh** captions appear without a page reload. Export diagnostics with menu `4`.
3. **Concurrency:** Choose menu `2` to create two headless browser rooms with 120 phrase fixture playback. The automated benchmark uses independent browser identities. For physical realism, also use two pairs of users across four devices/browser profiles.
4. **Latency:** Examine `results/browser_trace_summary.json`. Count all attempted phrases and missing/timeouts, compare p95 in both directions and overall against the **3000 ms** goal. Keep the unfiltered JSONL trace for reviewers.
5. **Network constraints:** The official test still requires separately isolated Linux **client** networks shaped by `tc netem` to **150 ms RTT / 3% loss / 1.5 Mbps** and a listening assessment. The single Windows launcher does **not** falsely claim to emulate OS-level WebRTC packet loss on your Android Wi-Fi. Scripts are included in `scripts/` for use on suitable Linux test-client environments; do not apply them to your server's Wi-Fi.
6. **Evidence:** Menu `4` creates a single diagnostics ZIP containing saved traces/logs/database. Review sensitive data before sharing the bundle.

## What's included

- Self-hosted LiveKit (WebRTC / Opus), FastAPI, SQLite, offline CPU faster-whisper + Argos Translate worker
- Server-generated room secrets, two-person seats and two-room admission, lifecycle/revocation handling
- Local HTTPS Caddy reverse proxy, local Android onboarding page and one-time Windows firewall helper
- Interactive WebRTC-quality and AI-processing dashboard, CSV/JSON exports, persistent server database
- One-command benchmark container with headless Chromium and bilingual FLEURS fixture preparation
- Existing design/AI-log/measurement report templates in `docs/`

The benchmark Docker image and the client browser tests are **development tools**, not additional production AI hosts. There is no commercial API key needed. Translated *speech dubbing*, TURN/TLS 443 and 4-call stretch are deliberately not bundled.

## Known verification boundary

The project has passing Python unit tests and syntax/configuration checks in the build environment. We have **not** run Docker Desktop, installed Android's certificate, established your actual two-device call, downloaded all models, or finished a real 120-phrase benchmark in your environment. The release is not a demonstrated PS1 performance pass until those measurements are produced. If setup fails, use menu `5` or `4` and provide the error and redacted logs. See `docs/TESTING_WINDOWS_ANDROID.md` for advanced Linux shaper and test details.
