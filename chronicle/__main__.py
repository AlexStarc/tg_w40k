import argparse
import asyncio
import os
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv

from .history import read_day
from .render import render_episode, synthesize
from .script import generate_script
from .store import Store

PROJECT = Path(__file__).resolve().parents[1]


async def run_episode(root, chat_id, day, history, script, render, legacy=None, *, report=lambda _: None):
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
    destination = root / "videos" / f"w40k-{day.isoformat()}.mp4"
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
    return destination


async def _history(chat_id, day):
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


def main(argv=None):
    parser = argparse.ArgumentParser(description="Make one local W40K video chronicle")
    parser.add_argument("--date", type=date.fromisoformat, required=True, help="Moscow day (YYYY-MM-DD)")
    parser.add_argument("--root", type=Path, default=Path.home() / "Movies/W40K Chronicles")
    parser.add_argument("--import-legacy", type=Path, help="Read old titles and chronicles from bot.db")
    args = parser.parse_args(argv)
    load_dotenv(PROJECT / ".env")
    os.umask(0o077)
    stage = "configuration"

    def report(value):
        nonlocal stage
        stage = value
        print(f"→ {stage}", file=sys.stderr, flush=True)

    try:
        required = ("CHAT_ID", "TG_API_ID", "TG_API_HASH", "CHRONICLE_MODEL")
        missing = [name for name in required if not os.environ.get(name)]
        if missing:
            print(f"Missing .env settings: {', '.join(missing)}.", file=sys.stderr)
            return 1
        chat_id = int(os.environ["CHAT_ID"])
        model = os.environ["CHRONICLE_MODEL"]
        base_url = os.environ.get("CHRONICLE_LLM_URL", "http://127.0.0.1:8000/v1")

        def script(rows, context):
            return generate_script(rows, context, base_url, model,
                                   api_key=os.environ.get("CHRONICLE_LLM_KEY"))

        def render(result, scratch, destination):
            report("Fish S2 Pro")
            wavs = synthesize(result, scratch)
            report("FFmpeg render")
            render_episode(result, wavs, scratch, destination)

        destination = asyncio.run(run_episode(
            args.root.expanduser(), chat_id, args.date, lambda: _history(chat_id, args.date),
            script, render, args.import_legacy, report=report,
        ))
    except Exception as exc:  # noqa: BLE001 -- avoid echoing secrets and chat contents at the CLI boundary.
        detail = ""
        if stage == "configuration":
            detail = " Set CHAT_ID and CHRONICLE_MODEL in .env."
        elif stage == "Telegram history":
            detail = " Check Telegram access, credentials and the user session (auth_pyrogram.py)."
        elif stage == "local script":
            detail = " Check the oMLX server, CHRONICLE_MODEL and CHRONICLE_LLM_KEY."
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
