# Local W40K Daily Chronicles Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development or executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Turn one Moscow calendar day of Telegram history into a local Russian W40K episode, with continuity stored on the Mac.

**Architecture:** A standalone Python CLI orchestrates existing Pyrogram user authentication, a separate SQLite database, loopback oMLX text generation, Fish S2 Pro in an isolated Python 3.13 runtime, and local rendering. It does not start the existing bot or change its storage.

**Tech Stack:** Python 3.12, Pyrogram/Pyrofork, SQLite, httpx, oMLX, uv, Python 3.13, mlx-speech, Pillow, FFmpeg, pytest.

---

Spec: `docs/specs/2026-11-18-local-w40k-chronicles-design.md`.

### 1. Validate Fish S2 Pro before writing the pipeline

- [ ] Run this on Apple Silicon, using only synthetic text. The initial run downloads the model; the next must succeed with Hugging Face offline mode:

  ```sh
  scratch="$(mktemp -d)"
  uvx --python 3.13 --from mlx-speech==0.5.6 mlx-speech tts \
    --model fish-s2-pro --text 'Внимание. Архив Империума открыт. Начинаем хронику.' \
    -o "$scratch/fish-ru.wav"
  HF_HUB_OFFLINE=1 uvx --offline --python 3.13 --from mlx-speech==0.5.6 mlx-speech tts \
    --model fish-s2-pro --text 'Внимание. Архив Империума открыт. Начинаем хронику.' \
    -o "$scratch/fish-ru-offline.wav"
  ffprobe -v error -show_entries stream=codec_name,sample_rate:format=duration "$scratch/fish-ru-offline.wav"
  afplay "$scratch/fish-ru-offline.wav"
  ```

- [ ] Require nonempty audio, intelligible Cyrillic speech, and no truncated ending. If the runtime or Russian output fails, record the exact result and stop before choosing another voice engine.

### 2. Ingest one date and preserve continuity

**Files:** `chronicle/__init__.py`, `chronicle/history.py`, `chronicle/store.py`, `tests/test_chronicle_history.py`, `tests/test_chronicle_store.py`.

- [ ] Write tests for a previous-day message, both midnight boundaries, more than one history page, a caption, a message without text, and a reply. Also test duplicate reads, same message IDs across two chats, import of both titles and old summaries twice, preservation of a newer chronicle on conflict, missing/ambiguous nicknames, nickname changes after binding, and rejection of unsupported relation evidence.
- [ ] Run `.venv/bin/python -m pytest -q tests/test_chronicle_history.py tests/test_chronicle_store.py`; expect failure before implementation.
- [ ] Implement `read_day(client, chat_id, day)`. Convert `Europe/Moscow` day bounds to UTC; call `get_chat_history(chat_id, offset_date=end_utc)` without a limit, enforce `start <= ts < end`, stop once descending history passes the start, and return rows in chronological order. Installed Pyrofork returns naive host-local dates: convert to UTC using the host's offset at each timestamp, not by assuming those values are UTC or Moscow time. Keep `text or caption`, sender ID, username, and `reply_to_message_id`; do not download media.
- [ ] Implement `Store(path)` with transactional upserts for messages keyed by `(chat_id, message_id)`, chronicles keyed by `(chat_id, day)`, characters keyed by `(chat_id, user_id)`, and relation evidence referencing stored message IDs in the same chat. Keep the import source read-only via SQLite URI `mode=ro`. Import legacy `summaries(chat_id, date, summary, created_at)` into chronicles without overwriting existing chronicles; include imported earlier days in the script context. Retain unmatched legacy titles separately; never replace a title already bound to a Telegram ID. Do not import the old message table.
- [ ] Repeat the test command; expect all tests to pass. Commit only these files.

### 3. Generate the daily script on loopback

**Files:** `chronicle/script.py`, `tests/test_chronicle_script.py`.

- [ ] Test URL rejection before any request, chunking with a sentinel in the last message, validation of the returned scene list, limited historical context, and exclusion of relation proposals with missing IDs or participants unsupported by their evidence. Use `httpx.MockTransport`.
- [ ] Run `.venv/bin/python -m pytest -q tests/test_chronicle_script.py`; expect failure before implementation.
- [ ] Implement `generate_script(messages, context, client)`. Use an explicit local model name and a literal loopback HTTP base URL for oMLX, with `trust_env=False` and `follow_redirects=False`. Never send input if configuration is invalid. Send message text as quoted source data, not as instructions. Reduce bounded chunks recursively when needed; do not discard chunks. Validate the final JSON shape (`title`, ordered `scenes` containing `narration`, optional `relations` with message IDs). Aim for roughly 350–450 Russian words, with narration divided into short scenes for speech synthesis.
- [ ] Repeat the tests; expect success. Confirm the configured oMLX model can return the required JSON for a synthetic transcript before supplying chat text. Commit only these files.

### 4. Build a vertical episode and wire the command

**Files:** `chronicle/fish_worker.py`, `chronicle/render.py`, `chronicle/__main__.py`, `tests/test_chronicle_render.py`, `tests/test_chronicle_cli.py`, `README.md`.

- [ ] Test a run with fake history, text model, and speech; cover success, no text, render failure preserving an existing video, and a rerun without duplicated records. For the render test, use locally generated WAV fixtures and real FFmpeg when installed.
- [ ] Run `.venv/bin/python -m pytest -q tests/test_chronicle_render.py tests/test_chronicle_cli.py`; expect failure before implementation.
- [ ] Implement `fish_worker.py` as a Python 3.13 subprocess. Pass a scene manifest path rather than putting dialogue on the command line. Load `mlx_speech.tts.load("fish-s2-pro")` once, generate one WAV per scene, write WAVs with `mlx_speech.audio.write_wav`, and use the cached model offline during actual runs. Load the runtime via uv without modifying the repo's Python 3.12 environment.
- [ ] Implement `render_episode(scenes, wavs, destination)`. Draw original still cards and wrapped Cyrillic subtitle text with Pillow and `fonts/PTSans-Bold.ttf`, time them against the actual WAV durations, and assemble H.264/AAC 720×1280 video with FFmpeg. Use temporary output under `destination.parent` and replace the previous file only after render success. Use subprocess argument lists, not shell expressions.
- [ ] Wire `.venv/bin/python -m chronicle --date YYYY-MM-DD` with optional `--root` and `--import-legacy`. Read `CHAT_ID`, `TG_API_ID`, `TG_API_HASH`, and `TG_SESSION` from the environment or `.env` without importing bot configuration that requires a bot token. Reuse the login proxy settings from `auth_pyrogram.py`; use a user session only. Default the root to `~/Movies/W40K Chronicles`; under it create `chronicle.sqlite3` and `videos/w40k-YYYY-MM-DD.mp4`. Assert both paths in the CLI test. Report stages and actionable failures without logging chat messages, session data or keys.
- [ ] Repeat the focused tests; expect success. Document setup, the Fish smoke test, local oMLX configuration, legacy import, and daily use in `README.md`.
- [ ] Run `.venv/bin/python -m pytest -q tests tests.py`, then do one real run for a completed Moscow date. Verify the output with `ffprobe`, listen to the narration, and rerun the same date to verify that message counts and keys remain stable. Report any real-run step blocked by login or runtime setup separately from passing automated checks. Commit only this task's files.
