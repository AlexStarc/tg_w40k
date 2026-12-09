from datetime import date

import pytest
from PIL import Image

from chronicle.story_render import overlay, select_portrait


@pytest.mark.parametrize(("speaker", "role"), [
    ("Инквизитор Ордоса", "inquisitor"),
    ("Комиссар Астра Милитарум", "commissar"),
    ("Серый рыцарь Астартес", "grey-knight"),
    ("Канонисса Сороритас", "sororitas"),
    ("Техножрец", "mechanicus"),
    ("Ассасин Виндикар", "assassin"),
    ("Сержант", None),
    ("Космодесантник Хаоса", None),
    ("Инквизитор и техножрец", None),
])
def test_selects_exact_role_or_safe_fallback(speaker, role):
    roles = ["inquisitor", "commissar", "astra-militarum", "grey-knight",
             "astartes", "sororitas", "mechanicus", "assassin"]
    rows = [{"file": f"{tag}.jpg", "tags": ["portrait", f"role:{tag}"]} for tag in roles]
    selected = select_portrait(speaker, rows)
    assert (selected["file"] if selected else None) == (f"{role}.jpg" if role else None)


def test_portrait_does_not_cover_speaker_caption(tmp_path):
    portrait = tmp_path / "source.png"
    plain, framed = tmp_path / "plain.png", tmp_path / "framed.png"
    Image.new("RGB", (300, 450), "#cc7744").save(portrait)
    args = ("Архив", "Инквизитор", "Принято.", "character", "W40K", date(2026, 11, 18))
    overlay(plain, *args, username="actual_nick")
    overlay(framed, *args, username="actual_nick", portrait=portrait)
    with Image.open(plain) as base, Image.open(framed) as with_portrait:
        assert with_portrait.getpixel((500, 350)) != base.getpixel((500, 350))
        assert with_portrait.crop((0, 0, 720, 230)).tobytes() == base.crop((0, 0, 720, 230)).tobytes()
