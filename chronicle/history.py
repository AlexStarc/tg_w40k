from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

MOSCOW = ZoneInfo("Europe/Moscow")


@dataclass(frozen=True)
class Message:
    message_id: int
    ts: int
    user_id: int | None
    username: str | None
    text: str | None
    reply_to: int | None


async def read_day(client, chat_id: int, day: date) -> list[Message]:
    start = datetime.combine(day, time.min, MOSCOW)
    end = datetime.combine(day + timedelta(days=1), time.min, MOSCOW)
    rows = []
    async for item in client.get_chat_history(chat_id, offset_date=end.astimezone(timezone.utc)):
        if item.date is None:
            continue
        # Pyrofork's naive datetime is host-local, as is datetime.timestamp().
        ts = int(item.date.timestamp())
        if ts < start.timestamp():
            break
        if ts >= end.timestamp():
            continue
        user = item.from_user or item.sender_chat
        rows.append(Message(
            item.id, ts, user.id if user else None, user.username if user else None,
            item.text or item.caption, item.reply_to_message_id,
        ))
    return sorted(rows, key=lambda row: (row.ts, row.message_id))


async def read_telethon_day(client, chat_id: int, day: date) -> list[Message]:
    start = datetime.combine(day, time.min, MOSCOW)
    end = datetime.combine(day + timedelta(days=1), time.min, MOSCOW)
    try:
        peer = await client.get_input_entity(chat_id)
    except ValueError:
        async for dialog in client.iter_dialogs():
            if dialog.id == chat_id:
                peer = dialog.input_entity
                break
        else:
            raise ValueError("Configured chat is inaccessible") from None
    rows = []
    async for item in client.iter_messages(peer, offset_date=end.astimezone(timezone.utc)):
        if item.date is None:
            continue
        if item.date < start:
            break
        if item.date >= end:
            continue
        rows.append(Message(
            item.id, int(item.date.timestamp()), item.sender_id,
            getattr(item.sender, "username", None), item.message or None, item.reply_to_msg_id,
        ))
    return sorted(rows, key=lambda row: (row.ts, row.message_id))
