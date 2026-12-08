import torch
from h3s import h3s_gen as gen, h3s_preview as preview, h3s_upscale as up

def test_full_vae_decode_does_not_run_diagnostic_by_default(monkeypatch):
    x=torch.rand(1,3,16,24,3)
    class V:
        def decode(self,v):return x
    monkeypatch.delenv("H3ZS_CLIP_STATS",raising=False)
    monkeypatch.setattr(gen,"_clip_stats",lambda _: (_ for _ in ()).throw(AssertionError("diagnostic")))
    assert torch.equal(gen.decode_video(V(),None),x.reshape(3,16,24,3))

def test_tae_preview_decodes_only_required_resolution():
    class D:
        device="cpu";dtype=torch.float32;scale=16
        def __init__(self):self.inputs=[]
        def __call__(self,z):
            self.inputs.append(z.shape[-2:])
            return torch.nn.functional.interpolate(z[:,:3],scale_factor=16,mode="nearest")
    d=D();v=torch.rand(24,5,84,48);before=v.clone()
    out=preview.tiny_decode(d,v,[0,4],512)
    assert out.shape==(2,512,292,3)
    assert d.inputs==[(32,18),(32,18)]
    assert torch.equal(v,before)

def test_native_upscaler_cache_is_file_versioned(tmp_path,monkeypatch):
    import folder_paths
    p=tmp_path/"up.safetensors";p.write_bytes(b"a")
    monkeypatch.setattr(folder_paths,"get_full_path",lambda *a:str(p))
    class Model:offload_device="cpu"
    class Loader:
        calls=0
        @classmethod
        def execute(cls,name):
            cls.calls+=1
            return (Model(),)
    up._NATIVE_UPSCALE_CACHE.clear()
    try:
        a=up._native_cached_model(Loader,"up.safetensors")
        assert a is up._native_cached_model(Loader,"up.safetensors")
        p.write_bytes(b"bb")
        assert a is not up._native_cached_model(Loader,"up.safetensors")
        assert Loader.calls==2
    finally:
        up._NATIVE_UPSCALE_CACHE.clear()
