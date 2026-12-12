import math
import torch
import pytest
from h3s import h3s_experimental as E, h3s_upscale as U, h3s_ultraframe_pilot as P

def test_exact_attention_no_sdpa(monkeypatch):
    def forbidden(*args,**kw):pytest.fail("Unexpected SDPA")
    monkeypatch.setattr(torch.nn.functional,"scaled_dot_product_attention",forbidden)
    q=torch.randn(2,3,7,8)
    k=torch.randn(2,3,11,8)
    v=torch.randn_like(k)
    expect=torch.matmul((q@k.transpose(-1,-2)/math.sqrt(8)).softmax(-1),v)
    assert torch.allclose(E.exact_attention(q,k,v),expect,atol=2e-6)
    assert torch.allclose(E._Functional(torch.nn.functional).scaled_dot_product_attention(q,k,v),expect,atol=2e-6)

def test_opt_in_and_cache_key(monkeypatch):
    monkeypatch.setattr(U,"learned_models",lambda:["ordinary.safetensors"])
    monkeypatch.setattr(U,"compatible_backends",lambda *a:["native"])
    monkeypatch.setattr(E,"ready",lambda n:True)
    assert U.picked_learned_model()== "ordinary.safetensors"
    assert U.picked_learned_model(E.STEPPENAME)==E.STEPPENAME
    assert U.env_tag("learned",E.STEPPENAME)!=U.env_tag("learned",E.STEPPE_DIRECT)
    monkeypatch.setattr(E,"ready",lambda n:False)
    with pytest.raises(RuntimeError,match="not installed"):U.env_tag("learned",E.STEPPENAME)
    assert E.options()==[]

@pytest.mark.real_upscale_backends
def test_explicit_steppe_no_silent_fallback(monkeypatch):
    v=torch.zeros(1,24,7,8,8)
    def fail(*a,**kw):raise RuntimeError("experimental error")
    monkeypatch.setattr(E,"steppe_upscale",fail)
    with pytest.raises(RuntimeError,match="experimental error"):
        U.learned_upscale(v,256,256,E.STEPPENAME)
    with pytest.raises(RuntimeError,match="experimental error"):
        U.upscale_input(None,v,256,256,model=E.STEPPENAME)

def test_steppe_reject_non_double(monkeypatch):
    monkeypatch.setattr(E,"ready",lambda n:True)
    with pytest.raises(ValueError,match="exact spatial 2x"):
        E.steppe_upscale(torch.zeros(1,24,7,8,8),320,256)

class Sampling:
    def percent_to_sigma(self,p):
        t=1-p
        return 12*t/(1+11*t)
class Model:
    model_options={"_h3lab_ultraframe_pilot":True}
    def get_model_object(self,name):return Sampling()

def test_ultra_schedule_and_grid():
    mode="3+1"
    a,b=P.schedules(Model(),mode)
    assert len(a)==4 and len(b)==2 and a[-1]==b[0] and b[-1]==0
    assert torch.all(a[:-1]>a[1:])
    assert P.ZL_H3UltraFramePilotConfig().configure(Model(),mode,384,672,768,1344,124)[:5]==(384,672,768,1344,124)
    with pytest.raises(ValueError,match="grid"):
        P.ZL_H3UltraFramePilotConfig().configure(Model(),mode,384,672,768,1344,120)

def test_retired_ultra_schedule_rejected():
    assert P.ZL_H3UltraFramePilotConfig.INPUT_TYPES()["required"]["mode"][0]==["3+1"]
    with pytest.raises(ValueError,match="only 3"):
        P.schedules(Model(),"2+1")

def test_ultra_refuses_turbo_merge(monkeypatch):
    monkeypatch.setattr(P,"stock_models",lambda:[])
    with pytest.raises(ValueError,match="official"):
        P.ZL_H3UltraFramePilotLoader().load("TurboHybrid.safetensors")
