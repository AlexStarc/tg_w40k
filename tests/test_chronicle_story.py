import json

import pytest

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


@pytest.mark.parametrize("nickname", ["actual_nick", None])
def test_guest_label_comes_from_telegram_and_saved_rank(nickname):
    result = parse_story(json.dumps({
        "title": "Запись",
        "characters": [{"author": "a1", "title": "Подмена звания"}],
        "turns": [
            {"voice": "narrator", "text": "Архивариус открывает запись.",
             "shot": "archive", "section": "Архив"},
            {"author": "a1", "evidence": [1], "speaker": "@invented_nick",
             "lead_in": "По воксу {speaker} передал:",
             "voice": "vox", "text": "Принято.", "shot": "vox", "section": "Архив"},
            {"voice": "narrator", "text": "Так завершился очередной дозор.",
             "shot": "archive", "section": "Архив"},
        ],
    }), {1: Message(7, 0, 10, nickname, "Принято", None)}, {"a1": 10}, {10: "Магос"})
    assert result["turns"][1]["voice"] == "narrator"
    assert result["turns"][1]["speaker_key"] == "narrator"
    assert result["turns"][1]["text"] == "По воксу Магос передал:"
    assert result["turns"][2]["speaker"] == "Магос"
    assert result["turns"][2]["username"] == nickname


@pytest.mark.parametrize(("author", "evidence"), [
    ("a2", [1]), ("unknown", [1]), ("a1", [99]), ("a1", []), ("a1", [True]), ("a1", [1, 2]),
])
def test_guest_requires_evidence_from_the_claimed_author(author, evidence):
    narration = {"speaker": "Архивариус", "voice": "narrator", "text": "Архивариус открывает запись.",
                 "shot": "archive", "section": "Архив"}
    guest = {**narration, "author": author, "evidence": evidence, "voice": "character", "text": "Принято."}
    with pytest.raises(ValueError, match="Guest author"):
        parse_story(json.dumps({"title": "Запись", "turns": [narration, guest, narration]}),
                    {1: Message(7, 0, 10, "first", "Принято", None),
                     2: Message(8, 1, 20, "second", "Конец", None)}, {"a1": 10, "a2": 20}, {10: "Магос"})


def test_new_rank_keeps_latest_nick_and_stable_speaker_across_roles():
    narrator = {"voice": "narrator", "text": "Архивариус открывает запись, чтобы рассказать эту историю.",
                "shot": "archive", "section": "Архив"}
    guest = {**narrator, "author": "a1", "evidence": [1], "voice": "character", "text": "Принято.",
             "username": "fake", "lead_in": "На это {speaker} ответил:"}
    result = parse_story(json.dumps({
        "title": "Запись",
        "characters": [{"author": "a1", "title": "Техножрец"}],
        "turns": [narrator, guest, {**guest, "voice": "vox", "evidence": [2]}, narrator],
    }), {1: Message(7, 0, 10, "old_nick", "Принято", None),
         2: Message(8, 1, 10, "new_nick", "Принято", None)}, {"a1": 10}, {})
    assert result["characters"] == {10: "Техножрец"}
    assert [t["voice"] for t in result["turns"]] == ["narrator", "narrator", "character",
                                                     "narrator", "vox", "narrator"]
    assert [(t["username"], t["speaker"], t["speaker_key"]) for t in result["turns"]
            if t["voice"] != "narrator"] == [
        ("new_nick", "Техножрец", 10), ("new_nick", "Техножрец", 10),
    ]


@pytest.mark.parametrize("lead", [None, "Кто-то сказал:", "{speaker} и {speaker}:", "{speaker} передал @fake:"])
def test_guest_without_verified_archivist_lead_in_is_rejected(lead):
    narrator = {"voice": "narrator", "text": "Архивариус открывает запись.",
                "shot": "archive", "section": "Архив"}
    guest = {**narrator, "author": "a1", "evidence": [1], "voice": "vox", "lead_in": lead}
    with pytest.raises(ValueError, match="archivist lead-in"):
        parse_story(json.dumps({"title": "Запись", "turns": [narrator, guest, narrator]}),
                    {1: Message(7, 0, 10, "first", "Принято", None)}, {"a1": 10}, {10: "Магос"})
