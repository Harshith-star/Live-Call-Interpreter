# Continuous recognition latency experiments

The current experiment follows this flow: consume speech continuously with a streaming recognizer, finalize text on a pause, then run offline translation once. There is no additional grammar model and no cloud inference call.

## Local measurements already completed

Same first four English and four Hindi FLEURS test clips, real-time audio replay, one active speaker, four assigned CPU threads. Timings end when the worker has the final translation; they exclude network and browser paint. Missing/rejected clips remain in coverage and WER.

| Configuration | Delivered | Median | p95 | Under 3 seconds | Recognition WER |
|---|---:|---:|---:|---:|---:|
| Whisper small, wait for endpoint | 7/8 | 3.40 s | 5.20 s | 3/8 | 46.4% |
| Whisper small, speculative ASR and MT drafts | 7/8 | 4.37 s | 7.23 s | 1/8 | 42.0% |
| Vosk incremental STT, one final Argos translation | 8/8 | 0.80 s | 1.03 s | 8/8 | 25.9% |

The small Vosk English model was less accurate on these four English clips (35.5% WER versus 12.9% for endpoint Whisper), while Hindi was better (14.0% versus 88.0%). This small pilot is not an accuracy certification or a browser latency result. Recognizing a word incorrectly can change the translation's meaning even when it arrives quickly.

The earlier two-room browser baseline, 120 FLEURS clips: 62 delivered within the 9-second test deadline, 58 timed out, delivered-caption median 7.328 s and p95 8.685 s. This larger browser run is a different measurement from the eight-clip worker pilot.

## Reproduction

`scripts/test_streaming_fleurs.py` replays checked WAV fixtures at a 20 ms cadence while inference runs. Modes: `baseline`, `streaming`, `incremental`. `--streams 2` sends two utterances concurrently. `--per-language 60` evaluates all 120 cached clips. Raw outputs include partial availability, final latency, recognized text, translation, reference words, edit count and audio-feed lag.

`deploy/Dockerfile.latency-cpu` supplies pinned CPU-only dependencies. `scripts/prepare_streaming_models.py` downloads Apache-2.0 Vosk English/Hindi models from the official provider and records archive checksums. Existing offline Argos models and FLEURS fixtures must be mounted. No model or credential download occurs during the measured offline run.

AWS target: the user's existing Lightsail instance, verified as 2 vCPUs and 7,816 MiB RAM. AWS results will be recorded separately; local timings must not be presented as AWS timings.

## References

- [Vosk models and licenses](https://alphacephei.com/vosk/models)
- [Vosk incremental recognition example](https://github.com/alphacep/vosk-api/blob/master/python/example/test_simple.py)
- [Google FLEURS dataset](https://huggingface.co/datasets/google/fleurs)
