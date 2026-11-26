import sqlite3
from datetime import date

import pytest

from chronicle.__main__ import run_episode
from chronicle.history import Message


async def test_episode_rerun_and_failed_render(tmp_path):
    async def history():
        return [Message(1, 1, 7, "user", "текст", None)]

    def script(rows, context):
        assert rows[0].text == "текст"
        return {"title": "Архив", "scenes": [{"narration": "История"}], "relations": []}

    def render(result, scratch, destination):
        destination.write_bytes(b"video")

    params = (tmp_path, -100, date(2026, 11, 16), history, script)
    expected = tmp_path / "videos/w40k-2026-11-16.mp4"
    assert await run_episode(*params, render) == expected
    assert await run_episode(*params, render) == expected

    def broken(result, scratch, destination):
        destination.write_bytes(b"partial")
        raise RuntimeError("failed")

    with pytest.raises(RuntimeError, match="render"):
        await run_episode(*params, broken)
    assert expected.read_bytes() == b"video"
    with sqlite3.connect(tmp_path / "chronicle.sqlite3") as db:
        assert db.execute("SELECT count(*) FROM messages").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM chronicles").fetchone() == (1,)


async def test_no_text_does_not_render(tmp_path):
    async def history():
        return [Message(1, 1, 7, "user", None, None)]

    def unexpected(*args):
        pytest.fail("Should not generate an empty episode")

    assert await run_episode(
        tmp_path, -100, date(2026, 11, 16), history, unexpected, unexpected,
    ) is None
    assert not list(tmp_path.rglob("*.mp4"))
