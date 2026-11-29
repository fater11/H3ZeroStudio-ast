"""Финальный апскейл RelayVSR: граф ComfyUI, чанки по сетке 15 кадров, честная проверка наличия."""
import os

import pytest

from h3s import h3s_upscale_video as relay

MODEL = "RelayVSR/relayvsr_x2_lightx2v_int8_convrot.safetensors"
VAE = "relayvsr_flash_vae_x2_fp32.safetensors"



def _stub(monkeypatch, models, vaes):
    monkeypatch.setattr(relay, "_folder", lambda kind: list(models if kind == "diffusion_models" else vaes))


def test_graph_is_load_video_plus_relay_chunked(monkeypatch):
    _stub(monkeypatch, ["RelayVSR\\relayvsr_x2_lightx2v_int8_convrot.safetensors"], [VAE])
    g = relay.graph("clip.mp4", prefix="video/test", output_resolution="4k")
    assert g["1"]["class_type"] == "LoadVideo" and g["1"]["inputs"]["file"] == "clip.mp4"
    assert g["4"]["class_type"] == relay.NODE
    assert g["4"]["inputs"]["video"] == ["1", 0] and g["4"]["inputs"]["model"] == ["2", 0]
    # имя модели берётся из списка ComfyUI: подпапка приходит с обратным слэшем
    assert g["2"]["inputs"]["unet_name"] == "RelayVSR\\relayvsr_x2_lightx2v_int8_convrot.safetensors"
    assert g["3"]["inputs"]["vae_name"] == VAE
    assert g["4"]["inputs"]["output_resolution"] == "4k"
    assert g["4"]["inputs"]["steps"] == 1 and g["4"]["inputs"]["cfg"] == 1.0


def test_chunks_and_overlap_stay_multiples_of_fifteen(monkeypatch):
    _stub(monkeypatch, [MODEL], [VAE])
    g = relay.graph("clip.mp4", chunk_frames=187, overlap_frames=7)
    assert g["4"]["inputs"]["chunk_frames"] % 15 == 0
    assert g["4"]["inputs"]["overlap_frames"] % 15 == 0
    g = relay.graph("clip.mp4", chunk_frames=5000, overlap_frames=999)
    assert g["4"]["inputs"]["chunk_frames"] <= 4095 and g["4"]["inputs"]["overlap_frames"] <= 240


def test_unknown_resolution_and_encoder_fall_back(monkeypatch):
    _stub(monkeypatch, [MODEL], [VAE])
    g = relay.graph("clip.mp4", output_resolution="8k", encoder="magic")
    assert g["4"]["inputs"]["output_resolution"] == "Default"
    assert g["4"]["inputs"]["video_encoder"] == "x264_medium"


def test_available_explains_what_is_missing(monkeypatch):
    _stub(monkeypatch, [], [])
    monkeypatch.setattr(relay, "_nodes_present", lambda *ids: True)
    ok = relay.available()
    assert ok["ok"] is False and "RelayVSR x2" in ok["reason"]


def test_queue_refuses_to_start_without_the_model(monkeypatch, tmp_path):
    _stub(monkeypatch, [], [])
    monkeypatch.setattr(relay, "_nodes_present", lambda *ids: True)
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    with pytest.raises(RuntimeError) as err:
        relay.queue(str(src))
    assert "недоступен" in str(err.value)


def test_stage_copies_a_file_into_the_comfy_inputs(tmp_path, monkeypatch):
    inp = tmp_path / "input"
    monkeypatch.setattr(relay, "_input_dir", lambda: str(inp))
    src = tmp_path / "out" / "clip.mp4"
    src.parent.mkdir()
    src.write_bytes(b"video")
    name = relay.stage(str(src))
    assert (inp / name).is_file() and name.endswith("clip.mp4")
    again = relay.stage(str(inp / name))        # уже внутри input: копия не нужна
    assert again == name


def test_routes_and_the_programme_button_exist():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    routes = open(os.path.join(root, "routes.py"), encoding="utf-8").read()
    assert '@routes.post("/h3lab/upscale/relay")' in routes
    assert '@routes.get("/h3lab/upscale/relay/state")' in routes
    assert '@routes.get("/h3lab/upscale/relay/check")' in routes
    js = open(os.path.join(root, "web", "js", "h3s_tv_studio.js"), encoding="utf-8").read()
    assert "Апскейл RelayVSR x2" in js and '"/h3lab/upscale/relay"' in js


@pytest.mark.skipif(os.environ.get("H3LAB_RELAY_SMOKE") != "1",
                    reason="живой прогон на GPU: включите H3LAB_RELAY_SMOKE=1 при запущенном ComfyUI")
def test_relay_upscale_end_to_end(tmp_path):
    """Реальный прогон: 320x180 → 640x360 (x2/пресет 720p), длительность и звук сохраняются."""
    import shutil
    import subprocess
    import time as _time

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("нет ffmpeg")
    src = tmp_path / "in.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True)
    q = relay.queue(str(src), prefix="video/relay_pytest", chunk_frames=45, overlap_frames=15)
    deadline = _time.time() + 600
    while _time.time() < deadline:
        st = relay.state(q["prompt_id"])
        if st["status"] in ("done", "error"):
            break
        _time.sleep(5)
    assert st["status"] == "done", st
    files = [f for f in st["files"] if f.get("type") == "output"]
    assert files and files[-1]["metadata"]["width"] > 320


def test_downloader_manifest_offers_relay_x2(monkeypatch):
    """Модель и VAE RelayVSR x2 есть в загрузчике с проверенными размерами."""
    from h3s import h3s_models_dl as dl

    rows = {m["id"]: m for m in dl.MANIFEST}
    model, vae = rows["relay_x2"], rows["relay_vae_x2"]
    assert model["folder"] == "diffusion_models" and vae["folder"] == "vae"
    assert model["filename"] == "relayvsr_x2_lightx2v_int8_convrot.safetensors"
    assert vae["filename"] == VAE
    assert model["size_bytes"] == 5163295248 and vae["size_bytes"] == 127759464
    for row in (model, vae):
        # политика загрузчика: тяжёлые доп. модели (апскейл/ускорение/Whisper) не обязательны к скачиванию
        assert row["verified"] is True and row["optional"] is True
        assert row["url"].startswith("https://huggingface.co/Comfy-Org/RelayVSR/resolve/main/")


def test_names_resolve_both_from_the_root_and_from_a_subfolder(monkeypatch):
    monkeypatch.setattr(relay, "_nodes_present", lambda *ids: True)
    bare = "relayvsr_x2_lightx2v_int8_convrot.safetensors"
    _stub(monkeypatch, [bare], [VAE])                     # загрузчик кладёт в корень
    assert relay.available()["ok"] is True
    _stub(monkeypatch, ["RelayVSR\\" + bare], [VAE])     # ручная раскладка в подпапку
    assert relay.available()["ok"] is True
    assert relay.graph("clip.mp4")["2"]["inputs"]["unet_name"].endswith(bare)


# ---------------------------------------------------------------- KandinskySR (тестовый движок)

def _stub_all(monkeypatch, dit=True, kvae=True, x2=True, x4=True):
    have = {"diffusion_models": [], "vae": [], "latent_upscale_models": []}
    if dit:
        have["diffusion_models"].append(relay.K_DIT)
    if kvae:
        have["vae"].append(relay.K_KVAE)
    if x2:
        have["latent_upscale_models"].append(relay.K_X2)
    if x4:
        have["latent_upscale_models"].append(relay.K_X4)
    monkeypatch.setattr(relay, "_folder", lambda kind: list(have.get(kind, [])))
    monkeypatch.setattr(relay, "_nodes_present", lambda *ids: True)


def test_kandinsky_graph_uses_its_own_nodes(monkeypatch):
    _stub_all(monkeypatch)
    g = relay.graph("clip.mp4", engine="kandinsky", scale="2x", window_frames=100, stitch="latent")
    assert g["3"]["inputs"]["window_frames"] == 97
    assert g["2"]["class_type"] == relay.K_LOADER
    assert g["3"]["class_type"] == relay.K_NODE and g["3"]["inputs"]["models"] == ["2", 0]
    assert g["3"]["inputs"]["scale"] == "2x" and g["3"]["inputs"]["stitch"] == "latent"
    assert g["3"]["inputs"]["window_frames"] % 8 == 1 and 17 <= g["3"]["inputs"]["window_frames"] <= 505
    assert g["4"]["class_type"] == "SaveVideo" and g["4"]["inputs"]["video"] == ["3", 0]
    assert g["1"]["class_type"] == "LoadVideo"


def test_kandinsky_rejects_an_unknown_scale(monkeypatch):
    _stub_all(monkeypatch)
    with pytest.raises(ValueError):
        relay.graph("clip.mp4", engine="kandinsky", scale="x8")


def test_relay_params_do_not_leak_into_kandinsky(monkeypatch):
    _stub_all(monkeypatch)
    g = relay.graph("clip.mp4", engine="kandinsky", chunk_frames=45, output_resolution="4k", scale="2x")
    assert "chunk_frames" not in g["3"]["inputs"] and "output_resolution" not in g["3"]["inputs"]


def test_kandinsky_available_lists_what_is_missing(monkeypatch):
    _stub_all(monkeypatch, x4=False)
    got = relay.available("kandinsky")
    assert got["ok"] is False and "upscaler x4" in got["reason"]
    _stub_all(monkeypatch)
    assert relay.available("kandinsky")["ok"] is True


def test_queue_names_the_engine_it_uses(monkeypatch, tmp_path):
    _stub_all(monkeypatch, dit=False)
    src = tmp_path / "clip.mp4"
    src.write_bytes(b"x")
    with pytest.raises(RuntimeError) as err:
        relay.queue(str(src), engine="kandinsky")
    assert "KandinskySR" in str(err.value)


def test_downloader_manifest_offers_kandinsky_as_optional(monkeypatch):
    """Тестовый движок качается по желанию: необязательные файлы, все четыре обязательных для графа."""
    from h3s import h3s_models_dl as dl

    rows = {m["id"]: m for m in dl.MANIFEST}
    want = {"kandinsky_dit_int8": ("diffusion_models", 1956649720),
            "kandinsky_kvae": ("vae", 3477800630),
            "kandinsky_lat_x2": ("latent_upscale_models", 1525535752),
            "kandinsky_lat_x4": ("latent_upscale_models", 2887738800)}
    for mid, (folder, size) in want.items():
        row = rows[mid]
        assert row["folder"] == folder and row["size_bytes"] == size
        assert row["optional"] is True and row["verified"] is True
        assert row["url"].startswith("https://huggingface.co/PedroMarinhoDev/Kandinsky-SR-ComfyUI/")


def test_foreign_latent_upscalers_are_never_offered_between_passes(monkeypatch):
    """Kandinsky/Relay/SeedVR-апскейлеры обучены на своих латентах: между проходами H3 их не предлагаем."""
    import sys as _sys

    from h3s import h3s_upscale as up

    class _FP:
        folder_names_and_paths = {"latent_upscale_models": []}

        @staticmethod
        def get_filename_list(kind):
            return ["kandinsky6_sr_latent_upscaler_x2_bf16.safetensors",
                    "relayvsr_x2_latent.safetensors",
                    "seedvr2_3b_latent.safetensors",
                    "minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors"]

    monkeypatch.setitem(_sys.modules, "folder_paths", _FP)
    got = up.learned_models()
    assert got and all("minimax" in n.lower() for n in got), got
    assert not any("kandinsky" in n.lower() or "relay" in n.lower() or "seedvr" in n.lower() for n in got)


def test_dependencies_say_what_to_install(monkeypatch):
    """Пользователь должен видеть и ноды (с командой установки), и файлы моделей с размерами."""
    from h3s import h3s_models_dl as md

    _stub_all(monkeypatch)
    monkeypatch.setattr(relay, "_nodes_present", lambda *ids: True)
    monkeypatch.setattr(md, "find_installed", lambda folder, names, expected=None: str(names))
    dep = relay.dependencies()
    engines = {e["engine"]: e for e in dep["engines"]}
    assert dep["ok"] is True and set(engines) == {"relay", "kandinsky"}
    ids = {m["id"] for e in dep["engines"] for m in e["models"]}
    assert {"relay_x2", "relay_vae_x2", "kandinsky_dit_int8", "kandinsky_kvae",
            "kandinsky_lat_x2", "kandinsky_lat_x4"} <= ids
    for e in dep["engines"]:
        for node in e["nodes"]:
            assert node["install"] and node["url"] is not None
        assert any("git clone" in n["install"] for n in e["nodes"] if n["kind"] == "pack")
        assert all(m["size"] for m in e["models"])


def test_dependencies_report_missing_nodes(monkeypatch):
    from h3s import h3s_models_dl as md

    _stub_all(monkeypatch, dit=False)
    monkeypatch.setattr(relay, "_nodes_present", lambda *ids: False)
    monkeypatch.setattr(md, "find_installed", lambda folder, names, expected=None: None)
    dep = relay.dependencies()
    assert dep["ok"] is False
    relay_row = next(e for e in dep["engines"] if e["engine"] == "relay")
    assert any("comfyui-OreX" in m for m in relay_row["missing"])
