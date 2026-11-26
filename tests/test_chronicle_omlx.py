from unittest.mock import Mock

import httpx
import pytest

from chronicle import omlx

URL = "http://127.0.0.1:8000/v1"


@pytest.mark.parametrize("already_running", [False, True])
@pytest.mark.parametrize("generation_fails", [False, True])
def test_local_server_only_stops_its_own_process(monkeypatch, already_running, generation_fails):
    process = Mock()
    process.poll.return_value = None
    start = Mock(return_value=process)
    monkeypatch.setattr(omlx, "_listening", lambda *_: already_running)
    monkeypatch.setattr(omlx, "_start", start)
    client = Mock()
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    client.get.return_value = httpx.Response(200, json={"data": [{"id": "model"}]})
    monkeypatch.setattr(omlx.httpx, "Client", Mock(return_value=client))

    def generate():
        with omlx.local_server(URL, "model", "test-key"):
            process.terminate.assert_not_called()
            if generation_fails:
                raise ValueError("generation failure")

    if generation_fails:
        with pytest.raises(ValueError, match="generation failure"):
            generate()
    else:
        generate()
    if already_running:
        start.assert_not_called()
        process.terminate.assert_not_called()
    else:
        start.assert_called_once_with("127.0.0.1", 8000)
        process.terminate.assert_called_once()


def test_invalid_o_mlx_address_never_starts_process(monkeypatch):
    start = Mock()
    monkeypatch.setattr(omlx, "_start", start)
    with pytest.raises(ValueError, match="loopback"), omlx.local_server("https://example.com/v1", "model", None):
        pytest.fail("Unexpected server")
    start.assert_not_called()
