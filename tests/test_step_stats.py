import json
from unittest.mock import Mock
from h3s.h3s_step_stats import Performance, remote_model


def test_remote_unload():
    assert remote_model(dict(api_base="https://openrouter.ai/api/v1"))
    assert not remote_model(dict(api_base="http://localhost:1234/v1"))
    assert not remote_model(dict(api_base="https://openrouter.ai", unload_endpoint="/custom"))


def test_slow_steps(tmp_path):
    p = Performance(tmp_path, print, None, None)
    for index, seconds in [(4, 150), (9, 1204), (11, 510), (15, 141)]:
        p.begin(index, 260, "draft")
        assert not p.step("draft", 1, 42000)
        warnings = [p.step("refine", i, seconds*1000) for i in range(9,12)]
        assert sum(bool(w) for w in warnings) == int(index in (9,11))
    rows = [json.loads(line) for line in p.path.read_text().splitlines()]
    assert [r["segment"] for r in rows if r.get("slow")] == [10]*3 + [12]*3


def test_guard(tmp_path):
    mm, torch = Mock(), Mock()
    mm.get_torch_device.return_value.type = "cuda"
    cuda = torch.cuda
    cuda.memory_allocated.return_value = cuda.memory_reserved.return_value = 0
    p = Performance(tmp_path, print, torch, mm)
    cuda.mem_get_info.return_value = (4*1024**3, 24*1024**3)
    p.begin(0, 260, "draft")
    p.prepare()
    mm.soft_empty_cache.assert_not_called()
    cuda.mem_get_info.return_value = (0, 24*1024**3)
    p.prepare()
    mm.soft_empty_cache.assert_called_once()
    mm.free_memory.assert_called_once()
