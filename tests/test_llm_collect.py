"""collect_chat: the answer text, with the reasoning as a fallback when a model writes its answer there."""
import pytest

from h3s import h3s_llm


def _fake(events):
    def gen(*_a, **_kw):
        for kind, text in events:
            yield kind, text
    return gen


def test_content_wins_when_the_model_sends_it(monkeypatch):
    monkeypatch.setattr(h3s_llm, "stream_chat", _fake([("reasoning", "думаю…"), ("token", '{"a": 1}'),
                                                      ("stats", {})]))
    assert h3s_llm.collect_chat([{"role": "user", "content": "x"}]) == '{"a": 1}'


def test_reasoning_is_used_when_content_stays_empty(monkeypatch):
    """Так отвечает дешёвая модель за прокси: content пустой, весь JSON уходит в reasoning."""
    monkeypatch.setattr(h3s_llm, "stream_chat", _fake([("reasoning", "Пишу JSON: "),
                                                      ("reasoning", '{"segments": [{"prompt": "p"}]}'),
                                                      ("stats", {})]))
    got = h3s_llm.collect_chat([{"role": "user", "content": "x"}])
    assert got.endswith('{"segments": [{"prompt": "p"}]}') and got.startswith("Пишу JSON")
    assert h3s_llm.collect_chat([{"role": "user", "content": "x"}], reasoning_fallback=False) == ""


def test_an_error_event_still_raises(monkeypatch):
    monkeypatch.setattr(h3s_llm, "stream_chat", _fake([("reasoning", "…"), ("error", "Fetch timeout")]))
    with pytest.raises(ValueError, match="Fetch timeout"):
        h3s_llm.collect_chat([{"role": "user", "content": "x"}])


def test_service_output_limit_closes_stream(monkeypatch):
    closed=[]
    def gen(*a,**kw):
        try:
            yield "token","x"*12001
        finally:
            closed.append(True)
    monkeypatch.setattr(h3s_llm,"stream_chat",gen)
    with pytest.raises(h3s_llm.WriterResponseTooLong):
        h3s_llm.collect_chat([{"role":"user","content":"x"}],max_output_chars=12000)
    assert closed


def test_director_partial_answer_on_disconnect(monkeypatch):
    def gen(*a,**kw):
        yield "reasoning","private thought"
        yield "token",'{"beats":['
        raise OSError("disconnected")
    monkeypatch.setattr(h3s_llm,"stream_chat",gen)
    with pytest.raises(OSError) as err:
        h3s_llm.collect_chat([{"role":"user","content":"x"}],preserve_partial=True)
    assert err.value.partial_answer=='{"beats":['


@pytest.mark.parametrize("base,thinking,expected", [
    ("https://openrouter.ai/api/v1", False, {"enabled": False}),
    ("https://openrouter.ai/api/v1", True, None),
    ("http://127.0.0.1:1234/v1", False, None),
])
def test_openrouter_explicitly_disables_reasoning_for_service_requests(monkeypatch, base, thinking, expected):
    bodies = []
    def stream(_base, _key, body, _timeout):
        bodies.append(dict(body))
        yield "token", "OK"
    monkeypatch.setattr(h3s_llm, "_stream_once", stream)
    assert list(h3s_llm.stream_chat([{"role": "user", "content": "x"}],
                                    api_base_url=base, api_model="test", thinking=thinking)) == [("token", "OK")]
    assert bodies[0].get("reasoning") == expected
    assert bodies[0]["think"] is thinking
