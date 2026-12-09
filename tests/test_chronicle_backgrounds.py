import json
from datetime import date

from chronicle.story_render import previous_backgrounds, select_background


DAY = date(2026, 11, 25)


def asset(name, *tags):
    return {"file": name, "tags": tags}


def test_opening_avoids_previous_even_when_alternative_is_landscape():
    old = asset("old.jpg", "archive", "portrait-format")
    new = asset("new.jpg", "archive")
    assert select_background([old, new], "archive", DAY, set(), ["old.jpg"]) == new
    assert select_background([old], "archive", DAY, set(), ["old.jpg"]) == old


def test_keeps_theme_and_prefers_unused_then_not_recent():
    used = asset("used.jpg", "lore")
    recent = asset("recent.jpg", "lore")
    fresh = asset("fresh.jpg", "lore")
    unrelated = asset("other.jpg", "archive")
    catalog = [used, recent, fresh, unrelated]
    assert select_background(catalog, "lore", DAY, {"used.jpg"}, ["recent.jpg"]) == fresh
    assert select_background(catalog, "lore", DAY, {"used.jpg", "fresh.jpg"}, ["recent.jpg"]) == recent


def test_varies_by_date_but_not_catalog_order():
    catalog = [asset(f"{i}.jpg", "archive", "portrait-format") for i in range(8)]
    days = [DAY.replace(day=i) for i in range(1, 9)]
    choices = [select_background(catalog, "archive", day, set(), []) for day in days]
    assert len({row["file"] for row in choices}) > 1
    assert choices == [select_background(catalog[::-1], "archive", day, set(), []) for day in days]


def test_history_uses_last_earlier_video_and_supports_legacy(tmp_path):
    for day in ("2026-11-23", "2026-11-25"):
        (tmp_path / f"w40k-{day}-glm-flash-archive.mp4").touch()
    catalog = [asset("landscape.jpg", "archive"), asset("vertical.jpg", "archive", "portrait-format")]
    assert previous_backgrounds(tmp_path, DAY, catalog) == ["vertical.jpg"]
    (tmp_path / "w40k-2026-11-23-glm-flash-archive.backgrounds.json").write_text(
        json.dumps(["landscape.jpg", "second.jpg"]),
    )
    assert previous_backgrounds(tmp_path, DAY, catalog) == ["landscape.jpg", "second.jpg"]
