# Login and FLEURS testing

## Two devices

1. Start through PS1.bat and use the HTTPS LAN URL it prints. Both devices need the laptop's trusted local CA and the same reachable Wi-Fi network.
2. On each device choose **Create an account**, enter a name, email and a password of at least 12 characters. The local security check runs automatically. No email is sent in this demo.
3. Sign in, select the language you will speak, and create a room. Anyone with an account may create one, subject to the two-room limit.
4. Share the invite link. The other person signs in on their device, chooses their speaking language and joins. Use headphones and allow microphone access.
5. End the call to release capacity immediately. If a tab disappears, the server frees an empty room after a two-minute grace period. A slow/failed media-presence check delays cleanup instead of guessing that an active call is empty.

Accounts and Better Auth's secret persist in the `auth-data` Docker volume. Do not delete this volume during normal restarts. Authentication is a small Node service; audio and offline inference retain their existing path. Signing in and bot checks happen outside the caption-latency measurement.

## Reproduce the dataset test

```
python scripts/prepare_fleurs.py --per-language 60 --max-seconds 7.5
python scripts/bench_browser.py --url https://YOUR_LAN_IP:8443 --calls 2 --fixtures benchmark-fixtures --out results/fleurs_browser_trace.jsonl
python scripts/report_fleurs.py results/fleurs_browser_trace.jsonl
```

Preparation requires the optional benchmark dependencies. It downloads published Parquet data from [Google FLEURS](https://huggingface.co/datasets/google/fleurs), CC BY 4.0, with no executable dataset script. The first 60 eligible test rows per language are selected in dataset order. Audio is mono 16 kHz; only trailing silence is trimmed with a 30 ms margin. The manifest includes original row identity, transcript, duration, source subset and WAV SHA-256. Cached fixture files must match their checksums. The original 4.5-second cutoff provided only 13 English samples and was insufficient for 120 phrases.

The browser runner creates four fresh test accounts through the real signup/PoW flow, then two concurrent calls. Test account addresses use `example.test` and no email is sent. It streams prerecorded dataset audio through controlled microphone tracks and logs final caption paint on the other browser. Test accounts remain in the local database; they do not own active rooms after cleanup.

The report counts missing captions and computes recognition word error rate (Unicode NFC, case folded, punctuation ignored), including missing speech as deletions. It does not turn recognition WER into a translation accuracy score. Translation text and source references are available for human review. No simulated speech is used in this evaluation.

This is a local laptop/browser test, not physical phone or shaped weak-4G validation. Test-host timestamps are shared by both browsers. Speech-to-caption percentiles include endpointing, inference, queuing, media transport and paint. Login/bot verification is excluded.
