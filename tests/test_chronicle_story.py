import json

from chronicle.history import Message
from chronicle.story import make_payload, parse_story


def test_preserve_nicks_without_telegram_ids_and_restore_relation():
    rows = [Message(6523, 0, 10435, "tech_priest", "Ссылка https://t.me/test", None),
            Message(6525, 1, 10999, "sister", "Привет", 6523)]
    transcript, messages, authors, titles = make_payload(rows, {
        "characters": [(10435, "tech_priest", "Магос")],
    })
    assert transcript == [[1, "a1", "tech_priest", "Магос", None, "Ссылка [скрыто]"],
                          [2, "a2", "sister", "", 1, "Привет"]]
    result = parse_story(json.dumps({
        "title": "Запись",
        "turns": [{"speaker": "Архивариус", "voice": "narrator", "text": "Начинаю запись.",
                   "shot": "archive", "section": "Архив"}],
        "characters": [{"author": "a1", "title": "Замена"}, {"author": "a2", "title": "Канонисса"}],
        "relations": [{"first": "a1", "second": "a2", "description": "Ответила", "evidence": [1, 2]},
                      {"first": "a1", "second": "a2", "description": "Нет", "evidence": [1, 3]}],
    }), messages, authors, titles)
    assert result["characters"] == {10999: "Канонисса"}
    assert result["relations"] == [
        {"first": 10435, "second": 10999, "description": "Ответила", "evidence": [6523, 6525]},
    ]
