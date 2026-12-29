from h3s import h3s_upscale as up, h3s_library as lib
import types,sys
import pytest
pytestmark=pytest.mark.real_upscale_backends

def test_temporal_checkpoint_excluded(monkeypatch):
    temporal="minimax_h3_temporal_upscaler_4x_desmear_v2_bf16.safetensors"
    spatial="minimax_h3_latent_upscaler_3d_v2_temporal_bf16.safetensors"
    monkeypatch.setitem(sys.modules,"folder_paths",types.SimpleNamespace(folder_names_and_paths={up.LEARNED_FOLDER:None},get_filename_list=lambda _: [temporal,spatial]))
    monkeypatch.setattr(up,"available_backends",lambda:["native","lbh"])
    assert up.learned_models()==[spatial]
    assert up.compatible_backends(temporal)==[]
    assert up.compatible_backends(spatial)==["lbh"]
    assert up.picked_learned_model(temporal)==""
    assert up.picked_learned_model()==spatial
    assert up.is_temporal_checkpoint("h3_temporal_v2_bf16.safetensors")

def test_lora_not_media():
    lora={"file":"slider.safetensors","on":False,"sm":-3,"sc":-3}
    media={"file":"real.png","type":"input","subfolder":""}
    assert lib._refs({"model_presets":{"x":{"loras":[lora,dict(lora,on=True)]}},"assets":[media]},set())=={("input","","real.png")}
    assert lib._refs(dict(lora,type="input",subfolder="x"),set())=={("input","x","slider.safetensors")}
