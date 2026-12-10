from datetime import date

from chronicle.story_render import compose_text

DAY = date(2026, 12, 9)


def test_compose_text_renders_turns_with_guest_lines():
    data = {"title": "Запись", "scenes": [], "turns": [
        {"voice": "narrator", "speaker": "Архивариус", "text": "Начинаю запись."},
        {"voice": "narrator", "speaker": "Архивариус", "text": "По воксу Магос передал:"},
        {"voice": "character", "speaker": "Магос", "text": "Принято."},
        {"voice": "narrator", "speaker": "Архивариус", "text": "Так день и закончился."},
    ]}
    post = compose_text(data, DAY)
    assert post.startswith("Хроника W40K · 09.12.2026\n\n«Запись»\n\n")
    lines = post.splitlines()
    assert lines[0] == "Хроника W40K · 09.12.2026"
    assert lines[2] == "«Запись»"
    assert "— Магос: Принято." in post


def test_compose_text_falls_back_to_scenes():
    data = {"title": "Запись", "scenes": [
        {"narration": "Первая сцена."},
        {"narration": "Вторая сцена."},
    ]}
    post = compose_text(data, DAY)
    assert "Первая сцена.\n\nВторая сцена." in post
