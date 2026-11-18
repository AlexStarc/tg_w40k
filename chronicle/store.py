import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import astuple
from datetime import date
from pathlib import Path

from .history import Message

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    chat_id INTEGER, day TEXT, message_id INTEGER, ts INTEGER, user_id INTEGER,
    username TEXT, text TEXT, reply_to INTEGER, PRIMARY KEY (chat_id, message_id)
);
CREATE INDEX IF NOT EXISTS messages_day ON messages(chat_id, day, ts, message_id);
CREATE TABLE IF NOT EXISTS characters (
    chat_id INTEGER, user_id INTEGER, username TEXT, title TEXT, seen_at INTEGER,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS legacy_titles (
    chat_id INTEGER, username TEXT, title TEXT, bound_user_id INTEGER,
    PRIMARY KEY (chat_id, username)
);
CREATE TABLE IF NOT EXISTS chronicles (
    chat_id INTEGER, day TEXT, script TEXT, PRIMARY KEY (chat_id, day)
);
CREATE TABLE IF NOT EXISTS relations (
    chat_id INTEGER, first_id INTEGER, second_id INTEGER, description TEXT, evidence TEXT,
    PRIMARY KEY (chat_id, first_id, second_id, evidence)
);
CREATE TABLE IF NOT EXISTS video_artifacts (
    chat_id INTEGER, day TEXT, llm TEXT, path TEXT, sha256 TEXT, telegram_message_id INTEGER,
    PRIMARY KEY (chat_id, day, llm)
);
"""


class Store:
    def __init__(self, path: Path):
        self.path = path
        with self.connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            yield db

    def ingest(self, chat_id: int, day: date, rows: list[Message]):
        with self.connect() as db:
            db.executemany(
                """INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chat_id, message_id) DO UPDATE SET
                    day=excluded.day, ts=excluded.ts, user_id=excluded.user_id,
                    username=excluded.username, text=excluded.text, reply_to=excluded.reply_to""",
                [(chat_id, day.isoformat(), *astuple(row)) for row in rows],
            )
            db.executemany(
                """INSERT INTO characters VALUES (?, ?, ?, NULL, ?)
                ON CONFLICT(chat_id, user_id) DO UPDATE SET
                    username=excluded.username, seen_at=excluded.seen_at
                WHERE excluded.seen_at >= characters.seen_at""",
                [(chat_id, row.user_id, row.username, row.ts) for row in rows
                 if row.user_id is not None],
            )
            self._bind_titles(db, chat_id)

    @staticmethod
    def _bind_titles(db, chat_id):
        matches = db.execute(
            """SELECT lt.username, lt.title, MIN(m.user_id)
            FROM legacy_titles lt JOIN messages m
            ON lt.chat_id=m.chat_id AND lt.username=lower(m.username)
            WHERE lt.chat_id=? AND lt.bound_user_id IS NULL AND m.user_id > 0
            GROUP BY lt.username HAVING COUNT(DISTINCT m.user_id)=1""",
            (chat_id,),
        ).fetchall()
        for username, title, user_id in matches:
            if db.execute(
                "UPDATE characters SET title=? WHERE chat_id=? AND user_id=? AND title IS NULL",
                (title, chat_id, user_id),
            ).rowcount:
                db.execute(
                    "UPDATE legacy_titles SET bound_user_id=? WHERE chat_id=? AND username=?",
                    (user_id, chat_id, username),
                )

    def import_legacy(self, path: Path, chat_id: int):
        uri = path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as source, self.connect() as db:
            summaries = source.execute(
                "SELECT chat_id, date, summary FROM summaries WHERE chat_id=?", (chat_id,),
            )
            db.executemany("INSERT OR IGNORE INTO chronicles VALUES (?, ?, ?)", summaries)
            titles = source.execute(
                "SELECT lower(ltrim(username, '@')), wh40k_title FROM characters "
                "WHERE username IS NOT NULL AND wh40k_title IS NOT NULL",
            )
            db.executemany(
                "INSERT OR IGNORE INTO legacy_titles VALUES (?, ?, ?, NULL)",
                ((chat_id, name, title) for name, title in titles),
            )
            self._bind_titles(db, chat_id)

    def messages(self, chat_id: int, day: date) -> list[Message]:
        with self.connect() as db:
            return [Message(*row) for row in db.execute(
                """SELECT message_id, ts, user_id, username, text, reply_to FROM messages
                WHERE chat_id=? AND day=? ORDER BY ts, message_id""", (chat_id, day.isoformat()),
            )]

    def save_chronicle(self, chat_id: int, day: date, script: str):
        with self.connect() as db:
            db.execute(
                """INSERT INTO chronicles VALUES (?, ?, ?) ON CONFLICT(chat_id, day)
                DO UPDATE SET script=excluded.script""", (chat_id, day.isoformat(), script),
            )

    def save_titles(self, chat_id: int, titles: dict[int, str]):
        with self.connect() as db:
            db.executemany(
                "UPDATE characters SET title=? WHERE chat_id=? AND user_id=? AND title IS NULL",
                [(title, chat_id, user_id) for user_id, title in titles.items()],
            )

    def artifact(self, chat_id, day, llm):
        with self.connect() as db:
            return db.execute(
                """SELECT path, sha256, telegram_message_id FROM video_artifacts
                WHERE chat_id=? AND day=? AND llm=?""", (chat_id, day.isoformat(), llm),
            ).fetchone()

    def record_artifact(self, chat_id, day, llm, path, digest):
        with self.connect() as db:
            db.execute(
                """INSERT INTO video_artifacts VALUES (?, ?, ?, ?, ?, NULL)
                ON CONFLICT(chat_id, day, llm) DO UPDATE SET path=excluded.path, sha256=excluded.sha256""",
                (chat_id, day.isoformat(), llm, str(path), digest),
            )

    def record_publication(self, chat_id, day, llm, message_id):
        with self.connect() as db:
            db.execute(
                """UPDATE video_artifacts SET telegram_message_id=?
                WHERE chat_id=? AND day=? AND llm=?""", (message_id, chat_id, day.isoformat(), llm),
            )

    def save_relation(self, chat_id: int, first: int, second: int,
                      description: str, evidence: list[int]) -> bool:
        ids = sorted(set(evidence))
        if first == second or len(ids) < 2 or not description.strip():
            return False
        with self.connect() as db:
            marks = ",".join("?" for _ in ids)
            rows = db.execute(
                f"SELECT user_id FROM messages WHERE chat_id=? AND message_id IN ({marks})",
                (chat_id, *ids),
            ).fetchall()
            if len(rows) != len(ids) or not {first, second} <= {row[0] for row in rows}:
                return False
            db.execute(
                """INSERT INTO relations VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(chat_id, first_id, second_id, evidence)
                DO UPDATE SET description=excluded.description""",
                (chat_id, min(first, second), max(first, second), description, json.dumps(ids)),
            )
        return True

    def context(self, chat_id: int, day: date, participants: set[int]) -> dict:
        with self.connect() as db:
            chronicles = db.execute(
                """SELECT day, script FROM chronicles WHERE chat_id=? AND day<?
                ORDER BY day DESC LIMIT 3""", (chat_id, day.isoformat()),
            ).fetchall()[::-1]
            characters = [row for row in db.execute(
                "SELECT user_id, username, title FROM characters WHERE chat_id=? ORDER BY user_id",
                (chat_id,),
            ) if row[0] in participants]
            relations = [(first, second, text, json.loads(ids)) for first, second, text, ids in db.execute(
                """SELECT first_id, second_id, description, evidence FROM relations
                WHERE chat_id=? ORDER BY rowid DESC""", (chat_id,),
            ) if first in participants or second in participants][:20]
        return {"chronicles": chronicles, "characters": characters, "relations": relations}
