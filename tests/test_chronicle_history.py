from datetime import date, datetime, timezone
from types import SimpleNamespace

from chronicle.history import read_day


async def test_read_day():
    def message(id, stamp, **data):
        fields = {
            "id": id, "date": datetime.fromisoformat(stamp), "text": None, "caption": None,
            "from_user": None, "sender_chat": None, "reply_to_message_id": None,
        }
        fields.update(data)
        return SimpleNamespace(**fields)

    class Client:
        async def get_chat_history(self, chat_id, *, offset_date):
            assert chat_id == -100
            assert offset_date == datetime(2026, 11, 16, 21, tzinfo=timezone.utc)
            yield message(105, "2026-11-16T21:00:00+00:00")
            for id in range(104, 2, -1):
                yield message(id, "2026-11-16T20:00:00+00:00")
            yield message(
                2, "2026-11-15T21:00:00+00:00", caption="Картинка",
                from_user=SimpleNamespace(id=7, username="sister"), reply_to_message_id=1,
            )
            yield message(1, "2026-11-15T20:59:59+00:00")
            raise AssertionError("Should stop at previous day")

    rows = await read_day(Client(), -100, date(2026, 11, 16))
    assert [row.message_id for row in rows] == list(range(2, 105))
    assert (rows[0].text, rows[0].user_id, rows[0].reply_to) == ("Картинка", 7, 1)
    assert rows[-1].text is None
