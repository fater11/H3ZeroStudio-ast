import asyncio
import json
from types import SimpleNamespace

import pytest
from aiohttp import web
from h3s import routes
from h3s import h3s_upscale_video as R
from h3s import h3s_video_sr_nodes as N


@pytest.mark.parametrize("endpoint,fn,body", [
    ("/h3lab/upscale/relay/final", "queue_project_final",
     {"project": "p1", "source": {"filename": "source.mp4"}, "output_resolution": "2k",
      "chunk_frames": 60, "overlap_frames": 0}),
    ("/h3lab/upscale/relay", "queue",
     {"path": "source.mp4", "engine": "relay", "output_resolution": "2k",
      "chunk_frames": 60, "overlap_frames": 0, "seed": 0}),
    ("/h3lab/upscale/relay", "queue",
     {"path": "source.mp4", "engine": "kandinsky", "output_resolution": "2k",
      "chunk_frames": 60, "overlap_frames": 0, "scale": "4x"}),
])
def test_actual_route_forwards_keyword_args(monkeypatch, endpoint, fn, body):
    from server import PromptServer
    table = web.RouteTableDef()
    monkeypatch.setattr(PromptServer, "instance", SimpleNamespace(routes=table), raising=False)
    calls = []
    def fake(*args, **kwargs):
        calls.append((args, kwargs))
        return {"prompt_id": "test"}
    monkeypatch.setattr(R, fn, fake)
    routes.register()
    handler = next(r.handler for r in table if r.path == endpoint and r.method == "POST")
    class Request:
        async def json(self):
            return body
    response = asyncio.run(handler(Request()))
    assert response.status == 200
    assert json.loads(response.body)["data"]["prompt_id"] == "test"
    assert len(calls) == 1
    assert calls[0][1]["output_resolution"] == "2k"
    assert calls[0][1]["overlap_frames"] == 0
    if "seed" in body:
        assert calls[0][1]["seed"] == 0
    if body.get("engine") == "kandinsky":
        assert calls[0][1]["scale"] == "4x"


def test_local_nodes_and_no_external_pack_ids(monkeypatch):
    from h3s import nodes
    ids = {R.NODE, R.K_NODE, R.K_LOADER, R.FINAL_NODE}
    assert ids <= set(nodes.NODE_CLASS_MAPPINGS)
    for key in ids:
        cls = nodes.NODE_CLASS_MAPPINGS[key]
        assert cls.__module__.startswith("h3s.")
        assert cls.INPUT_TYPES()["required"]
    assert R.NODE == "ZL_H3RelayChunked"
    assert all(r["kind"] != "pack" for rows in R.NODE_DEPS.values() for r in rows)
    # Simulate the registry of only core + H3Lab nodes, without any other custom packs.
    core = {"LoadVideo", "SaveVideo", "UNETLoader", "VAELoader", "RelayVSRConditioning", "VSRDecode"}
    monkeypatch.setattr(R, "_nodes_present", lambda *names: set(names) <= core | ids)
    files = {"diffusion_models": [R.MODEL_NAME, R.K_DIT], "vae": [R.VAE_NAME, R.K_KVAE],
             "latent_upscale_models": [R.K_X2, R.K_X4]}
    monkeypatch.setattr(R, "_folder", lambda folder: files.get(folder, []))
    assert R.available()["ok"] and R.available("kandinsky")["ok"]
    for engine in ("relay", "kandinsky"):
        g = R.graph("source.mp4", engine=engine)
        assert {node["class_type"] for node in g.values()} <= core | ids
        for node in g.values():
            if node["class_type"] in N.NODE_CLASS_MAPPINGS:
                required = N.NODE_CLASS_MAPPINGS[node["class_type"]].INPUT_TYPES()["required"]
                assert set(node["inputs"]) == set(required)
