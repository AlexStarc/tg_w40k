import json

import httpx
import pytest

from chronicle.history import Message
from chronicle.script import generate_script


def test_script_uses_final_chunk_and_validates_evidence():
    requests = []

    def handle(request):
        body = json.loads(request.content)
        requests.append(body["messages"][-1]["content"])
        if "Финальный сценарий" in requests[-1]:
            fmt = body["response_format"]
            assert fmt["type"] == "json_schema"
            assert set(fmt["json_schema"]["schema"]["required"]) == {
                "title", "scenes", "relations", "characters",
            }
        payload = {"title": "Архив", "scenes": [{"narration": "Хроника началась."}],
                       "characters": [{"user_id": 7, "title": "Канонисса"}, {"user_id": 99, "title": "Нет"}],
                       "relations": [{"first": 7, "second": 9, "description": "Спор", "evidence": [1, 2]},
                                  {"first": 7, "second": 9, "description": "Нет", "evidence": [1, 999]}]}
        content = json.dumps(payload) if "Финальный сценарий" in requests[-1] else "События"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    rows = [Message(1, 0, 7, None, "А" * 1000, None),
            Message(2, 1, 9, None, "КОНЕЦ", 1)]
    result = generate_script(rows, {}, "http://127.0.0.1:8000/v1", "local",
                             transport=httpx.MockTransport(handle), budget=1200)
    assert any("КОНЕЦ" in request for request in requests[:-1])
    assert result["title"] == "Архив"
    assert len(result["relations"]) == 1
    assert result["characters"] == {7: "Канонисса"}


@pytest.mark.parametrize("url", ["https://example.com", "http://127.0.0.1@example.com/v1",
                                 "http://localhost/v1"])
def test_refuses_non_literal_loopback(url):
    with pytest.raises(ValueError, match="loopback"):
        generate_script([], {}, url, "local")
