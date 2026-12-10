import argparse
import asyncio
import fcntl
import hashlib
import os
import sqlite3
import sys
from contextlib import closing
from datetime import date
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv

from .history import read_day, read_telethon_day
from .omlx import local_server
from .publish import fit_video_for_telegram, send_message, send_video
from .render import render_episode, synthesize
from .script import generate_script
from .store import Store
from .story import generate_glm_story
from .story_render import compose_text, render_story

PROJECT = Path(__file__).resolve().parents[1]


async def run_episode(root, chat_id, day, history, script, render, legacy=None, *,
                      report=lambda _: None, destination=None):
    report("SQLite")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    store = Store(root / "chronicle.sqlite3")
    if legacy is not None:
        store.import_legacy(legacy, chat_id)
    report("Telegram history")
    rows = await history()
    store.ingest(chat_id, day, rows)
    if not any(row.text and row.text.strip() for row in rows):
        return None
    report("local script")
    participants = {row.user_id for row in rows if row.user_id is not None}
    result = script(rows, store.context(chat_id, day, participants))
    report("Fish S2 Pro and video render")
    destination = destination or root / "videos" / f"w40k-{day.isoformat()}.mp4"
    destination.parent.mkdir(exist_ok=True, mode=0o700)
    with TemporaryDirectory(prefix=".episode-", dir=destination.parent) as folder:
        scratch = Path(folder)
        pending = scratch / "episode.mp4"
        try:
            render(result, scratch, pending)
            if not pending.is_file() or not pending.stat().st_size:
                raise ValueError("Renderer produced no video")
        except Exception as exc:
            raise RuntimeError("Video render failed") from exc
        report("save episode")
        store.save_chronicle(chat_id, day, "\n".join(scene["narration"] for scene in result["scenes"]))
        store.save_titles(chat_id, result.get("characters", {}))
        for relation in result["relations"]:
            store.save_relation(chat_id, **relation)
        pending.replace(destination)
        backgrounds = pending.with_suffix(".backgrounds.json")
        if backgrounds.is_file():
            backgrounds.replace(destination.with_suffix(".backgrounds.json"))
    return destination


async def _history(chat_id, day, root):
    telethon_session = root / ".telegram/w40k-user.session"
    if telethon_session.is_file():
        from telethon import TelegramClient

        client = TelegramClient(str(telethon_session), int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"])
        await client.connect()
        try:
            if not await client.is_user_authorized():
                raise RuntimeError("Telethon user session is unauthorized")
            return await read_telethon_day(client, chat_id, day)
        finally:
            await client.disconnect()

    from pyrogram import Client

    from auth_pyrogram import _login_proxy

    path = Path(os.environ.get("TG_SESSION", "tg_w40k_user")).expanduser()
    path = PROJECT / path if not path.is_absolute() else path
    name = path.name.removesuffix(".session")
    if not path.with_name(name + ".session").is_file():
        raise RuntimeError("Telegram session missing; run .venv/bin/python auth_pyrogram.py first")
    client = Client(
        name, workdir=path.parent, api_id=int(os.environ["TG_API_ID"]),
        api_hash=os.environ["TG_API_HASH"], proxy=_login_proxy(), no_updates=True,
    )
    if not await client.connect():
        await client.disconnect()
        raise RuntimeError("Telegram session is unauthorized; renew it with auth_pyrogram.py")
    try:
        return await read_day(client, chat_id, day)
    finally:
        await client.disconnect()


def _configured_chat(legacy):
    value = os.environ.get("CHAT_ID")
    if value:
        return int(value)
    if legacy.is_file():
        with closing(sqlite3.connect(legacy.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("SELECT DISTINCT chat_id FROM messages WHERE chat_id IS NOT NULL LIMIT 2").fetchall()
        if len(rows) == 1:
            return int(rows[0][0])
    raise ValueError("Set CHAT_ID in .env")


def _digest(path):
    with path.open("rb") as video:
        return hashlib.file_digest(video, "sha256").hexdigest()


async def run_for_date(root, chat_id, day, llm, history, script, render, legacy, *,
                       bot_token=None, report=lambda _: None, publisher=send_video,
                       text_mode=False):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    store = Store(root / "chronicle.sqlite3")
    suffix = "-glm-flash-archive" if llm == "glm" else "-local"
    folder, extension = ("posts", ".txt") if text_mode else ("videos", ".mp4")
    destination = root / folder / f"w40k-{day.isoformat()}{suffix}{extension}"
    destination.parent.mkdir(exist_ok=True, mode=0o700)
    with destination.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        artifact = store.artifact(chat_id, day, llm)
        if bot_token and artifact and artifact[2] is not None:
            print(f"Already sent: Telegram message {artifact[2]}")
            return destination
        reusable = (bot_token and artifact and artifact[0] == str(destination)
                    and destination.is_file() and artifact[1] == _digest(destination))
        if not reusable:
            destination = await run_episode(
                root, chat_id, day, history, script, render, legacy, report=report,
                destination=destination,
            )
            if destination is None:
                return None
            store.record_artifact(chat_id, day, llm, destination, _digest(destination))
        if text_mode:
            if bot_token:
                report("Telegram publishing")
                message_id = publisher(bot_token, chat_id, destination.read_text(encoding="utf-8"))
                store.record_publication(chat_id, day, llm, message_id)
                print(f"Sent: Telegram message {message_id}")
            return destination
        report("Telegram video size check")
        if fit_video_for_telegram(destination):
            store.record_artifact(chat_id, day, llm, destination, _digest(destination))
        if bot_token:
            report("Telegram publishing")
            message_id = publisher(bot_token, chat_id, destination, f"Хроника W40K · {day:%d.%m.%Y}")
            store.record_publication(chat_id, day, llm, message_id)
            print(f"Sent: Telegram message {message_id}")
        return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description="Make one local W40K video chronicle")
    parser.add_argument("--date", type=date.fromisoformat, required=True, help="Moscow day (YYYY-MM-DD)")
    parser.add_argument("--root", type=Path, default=Path.home() / "Movies/W40K Chronicles")
    parser.add_argument("--import-legacy", type=Path, help="Read old titles and chronicles from bot.db")
    parser.add_argument("--llm", choices=("local", "glm"), default="local")
    parser.add_argument("--format", choices=("text", "video"), default="text",
                        help="publish a text post (default) or render and send an MP4")
    parser.add_argument("--send", action="store_true", help="Send to the source chat using the configured bot")
    args = parser.parse_args(argv)
    load_dotenv(PROJECT / ".env")
    os.umask(0o077)
    stage = "configuration"

    def report(value):
        nonlocal stage
        stage = value
        print(f"→ {stage}", file=sys.stderr, flush=True)

    try:
        required = ("TG_API_ID", "TG_API_HASH",
                    "GLM_API_KEY" if args.llm == "glm" else "CHRONICLE_MODEL")
        if args.send:
            required += ("BOT_TOKEN", "CHRONICLE_BOT_USERNAME")
        missing = [name for name in required if not os.environ.get(name)]
        if missing:
            print(f"Missing .env settings: {', '.join(missing)}.", file=sys.stderr)
            return 1
        legacy = args.import_legacy.expanduser() if args.import_legacy else PROJECT / "bot.db"
        chat_id = _configured_chat(legacy)
        if not legacy.is_file() and not args.import_legacy:
            legacy = None
        root = args.root.expanduser().resolve()
        model = os.environ.get("CHRONICLE_MODEL", "")
        base_url = os.environ.get("CHRONICLE_LLM_URL", "http://127.0.0.1:8000/v1")

        def script(rows, context):
            if args.llm == "glm":
                return generate_glm_story(rows, context, os.environ["GLM_API_KEY"])
            key = os.environ.get("CHRONICLE_LLM_KEY")
            with local_server(base_url, model, key):
                return generate_script(rows, context, base_url, model, api_key=key)

        def render(result, scratch, destination):
            if args.format == "text":
                destination.write_text(compose_text(result, args.date), encoding="utf-8")
                return
            if "turns" in result:
                report("Fish S2 Pro and story montage")
                render_story(result, root, args.date, destination)
                return
            report("Fish S2 Pro")
            wavs = synthesize(result, scratch)
            report("FFmpeg render")
            render_episode(result, wavs, scratch, destination)

        destination = asyncio.run(run_for_date(
            root, chat_id, args.date, args.llm, lambda: _history(chat_id, args.date, root),
            script, render, legacy, report=report,
            bot_token=os.environ["BOT_TOKEN"] if args.send else None,
            text_mode=args.format == "text",
            publisher=partial(send_message if args.format == "text" else send_video,
                              expected_username=os.environ.get("CHRONICLE_BOT_USERNAME")),
        ))
    except Exception as exc:  # noqa: BLE001 -- avoid echoing secrets and chat contents at the CLI boundary.
        detail = ""
        if stage == "configuration":
            detail = " Set CHAT_ID and CHRONICLE_MODEL in .env."
        elif stage == "Telegram history":
            detail = " Check Telegram access, credentials and the user session (auth_pyrogram.py)."
        elif stage == "local script":
            detail = (" Check OpenCode, GLM_API_KEY and the Z.ai Coding Plan." if args.llm == "glm"
                      else " Check the oMLX server, CHRONICLE_MODEL and CHRONICLE_LLM_KEY.")
        elif stage == "Telegram publishing":
            detail = " MP4 retained. Check bot identity, membership, video upload permissions and file size."
        elif stage == "Telegram video size check":
            detail = " MP4 retained. Check FFmpeg and the 50 MB Bot API video limit."
        elif stage == "Fish S2 Pro":
            detail = " Run the offline voice probe in README.md."
        elif stage == "FFmpeg render":
            detail = " Check FFmpeg with libx264 support and free disk space."
        print(f"{stage}: {type(exc).__name__}.{detail}", file=sys.stderr)
        return 1
    print(destination if destination else f"No text for {args.date} (Europe/Moscow).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
