from datetime import date

import httpx
import pytest

from chronicle.__main__ import run_for_date
from chronicle.history import Message
from chronicle.publish import send_message, send_video

DAY = date(2026, 11, 18)


def test_publish_checks_bot_identity_and_chat(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    methods = []

    def telegram(request):
        method = request.url.path.rsplit("/", 1)[1]
        methods.append(method)
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"username": "example_bot", "is_bot": True}})
        assert method == "sendVideo"
        assert b'name="chat_id"\r\n\r\n-100123' in request.read()
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

    assert send_video("test", -100123, video, "test", expected_username="@Example_Bot",
                      transport=httpx.MockTransport(telegram)) == 42
    assert methods == ["getMe", "sendVideo"]


def test_publish_blocks_wrong_bot_before_upload(tmp_path):
    video = tmp_path / "video.mp4"
    video.write_bytes(b"video")

    def telegram(request):
        assert request.url.path.endswith("/getMe")
        return httpx.Response(200, json={"ok": True, "result": {"username": "other_bot", "is_bot": True}})

    with pytest.raises(ValueError, match="CHRONICLE_BOT_USERNAME"):
        send_video("test", -100123, video, "", expected_username="example_bot",
                   transport=httpx.MockTransport(telegram))


def test_publish_requires_expected_bot_before_network(tmp_path):
    video = tmp_path / "video.mp4"
    video.write_bytes(b"video")
    with pytest.raises(ValueError, match="CHRONICLE_BOT_USERNAME"):
        send_video("test", -100123, video, "",
                   transport=httpx.MockTransport(lambda _: pytest.fail("Unexpected request")))


async def test_preview_retry_and_duplicate_use_same_video(tmp_path):
    async def history():
        return [Message(1, 1, 7, "reader", "Тест", None)]

    def script(rows, context):
        return {"scenes": [{"narration": "Запись"}], "relations": []}

    def render(result, scratch, output):
        output.write_bytes(b"video")

    def forbidden(*args):
        pytest.fail("Already rendered")

    def failed(*args):
        raise RuntimeError("upload rejected")

    def publish(token, chat_id, output, caption):
        assert chat_id == -100123
        assert output.read_bytes() == b"video"
        return 42

    args = (tmp_path, -100123, DAY, "glm")
    video = await run_for_date(*args, history, script, render, None, publisher=forbidden)
    with pytest.raises(RuntimeError, match="upload rejected"):
        await run_for_date(*args, forbidden, forbidden, forbidden, None, bot_token="test", publisher=failed)
    assert video.is_file()
    assert await run_for_date(*args, forbidden, forbidden, forbidden, None,
                              bot_token="test", publisher=publish) == video
    assert await run_for_date(*args, forbidden, forbidden, forbidden, None,
                              bot_token="test", publisher=forbidden) == video


def test_send_message_checks_bot_identity_and_chats(tmp_path):
    methods = []

    def telegram(request):
        method = request.url.path.rsplit("/", 1)[1]
        methods.append(method)
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"username": "example_bot", "is_bot": True}})
        assert method == "sendMessage"
        assert b"chat_id=-100123" in request.read()
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 43}})

    assert send_message("test", -100123, "Запись дня", expected_username="@Example_Bot",
                        transport=httpx.MockTransport(telegram)) == 43
    assert methods == ["getMe", "sendMessage"]


def test_send_message_splits_long_posts_on_paragraphs():
    sent = []

    def telegram(request):
        method = request.url.path.rsplit("/", 1)[1]
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"username": "example_bot", "is_bot": True}})
        assert method == "sendMessage"
        import urllib.parse
        sent.append(urllib.parse.unquote_plus(request.read().split(b"text=")[1].decode()))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 50}})

    first = "A" * 4000
    second = "B" * 400
    text = f"{first}\n\n{second}"
    assert send_message("test", -100123, text, expected_username="example_bot",
                        transport=httpx.MockTransport(telegram)) == 50
    assert [len(piece) for piece in sent] == [4000, 400]


def test_send_message_requires_expected_bot_before_network():
    with pytest.raises(ValueError, match="CHRONICLE_BOT_USERNAME"):
        send_message("test", -100123, "Запись",
                     transport=httpx.MockTransport(lambda _: pytest.fail("Unexpected request")))


def test_send_message_rejects_empty_text():
    with pytest.raises(ValueError, match="nonempty"):
        send_message("test", -100123, "  ", expected_username="example_bot")


async def test_text_publication_writes_post_and_deduplicates(tmp_path):
    async def history():
        return [Message(1, 1, 7, "reader", "Тест", None)]

    def script(rows, context):
        return {"title": "Запись", "scenes": [{"narration": "Текст выпуска"}], "relations": []}

    def render(result, scratch, output):
        output.write_text("Текст выпуска", encoding="utf-8")

    def forbidden(*args):
        pytest.fail("Already rendered")

    def failed(token, chat_id, text):
        raise RuntimeError("upload rejected")

    posts = []

    def publish(token, chat_id, text):
        assert chat_id == -100123
        assert "Текст выпуска" in text
        posts.append(text)
        return 44

    args = (tmp_path, -100123, DAY, "local")
    with pytest.raises(RuntimeError, match="upload rejected"):
        await run_for_date(*args, history, script, render, None,
                            bot_token="test", publisher=failed, text_mode=True)
    post = tmp_path / "posts" / f"w40k-{DAY.isoformat()}-local.txt"
    assert post.is_file()
    assert await run_for_date(*args, forbidden, forbidden, forbidden, None,
                              bot_token="test", publisher=publish, text_mode=True) == post
    assert len(posts) == 1
    await run_for_date(*args, forbidden, forbidden, forbidden, None,
                       bot_token="test", publisher=forbidden, text_mode=True)
