import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

MAX_VIDEO = 50_000_000
MAX_MESSAGE = 4096


def fit_video_for_telegram(path):
    if path.stat().st_size <= MAX_VIDEO:
        return False
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
        check=True, capture_output=True, text=True,
    )
    duration = float(json.loads(probe.stdout)["format"]["duration"])
    if duration <= 0:
        raise ValueError("Cannot size a video with no duration")
    rate = min(3500, int(44_000_000 * 8 / duration / 1000) - 128)
    if rate < 160:
        raise ValueError("Episode is too long for one Telegram video")
    with TemporaryDirectory(dir=path.parent, prefix=".telegram-") as folder:
        output = Path(folder) / "video.mp4"
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-c:v", "libx264",
             "-preset", "medium", "-b:v", f"{rate}k", "-maxrate", f"{rate}k",
             "-bufsize", f"{rate * 2}k", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", output],
            check=True, capture_output=True,
        )
        if not 0 < output.stat().st_size <= MAX_VIDEO:
            raise ValueError("Compressed video still exceeds the Telegram limit")
        output.replace(path)
    return True


def send_video(token, chat_id, path, caption, *, expected_username=None, transport=None):
    username = (expected_username or "").strip().removeprefix("@").casefold()
    if not username:
        raise ValueError("Set CHRONICLE_BOT_USERNAME before publishing")
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_VIDEO:
        raise ValueError("Expected a nonempty MP4 no larger than 50 MB")
    with httpx.Client(timeout=180, trust_env=False, follow_redirects=False, transport=transport) as client:
        def call(method, **kwargs):
            try:
                response = client.post(f"https://api.telegram.org/bot{token}/{method}", **kwargs)
                response.raise_for_status()
                data = response.json()
                if not data["ok"]:
                    raise ValueError("Rejected by Telegram")
                return data["result"]
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                # The request URL includes the bot token.
                raise RuntimeError(f"Telegram {method} failed") from None

        bot = call("getMe")
        if not bot.get("is_bot") or bot.get("username", "").casefold() != username:
            raise ValueError("BOT_TOKEN does not match CHRONICLE_BOT_USERNAME")
        with path.open("rb") as video:
            sent = call("sendVideo", data={
                "chat_id": str(chat_id), "caption": caption, "supports_streaming": "true",
            }, files={"video": (path.name, video, "video/mp4")})
        return int(sent["message_id"])


def _message_chunks(text):
    """Split a post into Telegram-sized parts, cutting on paragraph breaks."""
    chunks, chunk = [], ""
    for paragraph in text.split("\n\n"):
        piece = paragraph
        while len(piece) > MAX_MESSAGE:
            chunks.append(piece[:MAX_MESSAGE])
            piece = piece[MAX_MESSAGE:]
        candidate = f"{chunk}\n\n{piece}" if chunk else piece
        if len(candidate) > MAX_MESSAGE:
            chunks.append(chunk)
            chunk = piece
        else:
            chunk = candidate
    return chunks + ([chunk] if chunk else [])


def send_message(token, chat_id, text, *, expected_username=None, transport=None):
    username = (expected_username or "").strip().removeprefix("@").casefold()
    if not username:
        raise ValueError("Set CHRONICLE_BOT_USERNAME before publishing")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Expected a nonempty chronicle text")
    with httpx.Client(timeout=180, trust_env=False, follow_redirects=False, transport=transport) as client:
        def call(method, **kwargs):
            try:
                response = client.post(f"https://api.telegram.org/bot{token}/{method}", **kwargs)
                response.raise_for_status()
                data = response.json()
                if not data["ok"]:
                    raise ValueError("Rejected by Telegram")
                return data["result"]
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                # The request URL includes the bot token.
                raise RuntimeError(f"Telegram {method} failed") from None

        bot = call("getMe")
        if not bot.get("is_bot") or bot.get("username", "").casefold() != username:
            raise ValueError("BOT_TOKEN does not match CHRONICLE_BOT_USERNAME")
        sent = [call("sendMessage", data={"chat_id": str(chat_id), "text": piece})
                for piece in _message_chunks(text.strip())]
        return int(sent[0]["message_id"])
