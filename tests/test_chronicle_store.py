import sqlite3
from datetime import date

from chronicle.history import Message
from chronicle.store import Store

DAY = date(2026, 11, 16)


def test_messages_and_grounded_relations(tmp_path):
    store = Store(tmp_path / "new.sqlite3")
    rows = [Message(1, 10, 7, "sister", "Привет", None),
            Message(2, 11, 9, "brother", "Ответ", 1)]
    store.ingest(-100, DAY, rows)
    store.ingest(-100, DAY, rows)
    store.ingest(-200, DAY, rows[:1])
    assert store.messages(-100, DAY) == rows
    assert store.messages(-200, DAY) == rows[:1]
    assert store.save_relation(-100, 7, 9, "Обсуждают рейд", [1, 2])
    assert not store.save_relation(-100, 7, 9, "Не подтверждено", [1])
    assert not store.save_relation(-200, 7, 9, "Не тот чат", [1, 2])
    assert len(store.context(-100, DAY, {7, 9})["relations"]) == 1


def test_legacy_import_preserves_existing_and_binds_once(tmp_path):
    legacy = tmp_path / "old.db"
    with sqlite3.connect(legacy) as db:
        db.executescript("""
            CREATE TABLE summaries(chat_id, date, summary, created_at);
            INSERT INTO summaries VALUES (-100, '2026-11-14', 'Архив', 1),
                                        (-100, '2026-11-15', 'Старый текст', 2);
            CREATE TABLE characters(username, wh40k_title, first_seen, updated_at);
            INSERT INTO characters VALUES ('sister', 'Канонисса', '', 1),
                                          ('same', 'Лорд', '', 1);
        """)
    original = legacy.read_bytes()
    store = Store(tmp_path / "new.sqlite3")
    store.save_chronicle(-100, date(2026, 11, 15), "Новый текст")
    for _ in range(2):
        store.import_legacy(legacy, -100)
    store.ingest(-100, DAY, [Message(1, 10, 7, "sister", "1", None),
                            Message(2, 11, 8, "same", "2", None),
                            Message(3, 12, 9, "Same", "3", None)])
    store.ingest(-100, DAY, [Message(1, 10, 7, "newnick", "1", None)])
    context = store.context(-100, DAY, {7, 8, 9})
    assert context["chronicles"] == [("2026-11-14", "Архив"), ("2026-11-15", "Новый текст")]
    assert context["characters"] == [(7, "newnick", "Канонисса"), (8, "same", None), (9, "Same", None)]
    store.save_titles(-100, {7: "Не заменять", 8: "Новый титул", 99: "Не создавать"})
    assert store.context(-100, DAY, {7, 8, 99})["characters"] == [
        (7, "newnick", "Канонисса"), (8, "same", "Новый титул"),
    ]
    assert legacy.read_bytes() == original
