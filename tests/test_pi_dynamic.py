"""CPU contract tests; no GPU or sampling model needed."""
import pytest
import torch
from h3s import h3s_pi_dynamic as D


@pytest.mark.parametrize("prefix",[7,12])
def test_dynamic_mask_and_model_sync(prefix):
    shape=(1,24,prefix+3,2,2)
    n=24*(prefix+3)*4
    video=torch.ones(shape)
    video[:,:,:prefix]=0
    audio=torch.linspace(0,1,16).reshape(1,1,16)
    packed=torch.cat((video.reshape(1,1,n),audio),dim=-1)
    original=packed.clone()
    state=D.DynamicPrefixMask(shape,prefix,[.96,.72,.48,.24,0])
    for step,sigma in enumerate([.96,.72,.48,.24]):
        out=state.sampler_mask(torch.tensor([sigma]),packed)
        v=out[...,:n].reshape(shape)
        assert torch.equal(out[...,n:],audio)
        assert torch.equal(v[:,:,prefix:],video[:,:,prefix:])
        assert torch.equal(packed,original)
        assert not bool(v[:,:,prefix-1].any())
        assert torch.equal(v[:,:1],state.mask)
        seen=state.model_mask(lambda **kw:kw, denoise_mask=video[:,:1], audio_denoise_mask=audio)
        assert torch.equal(seen["denoise_mask"],v[:,:1])
        assert seen["audio_denoise_mask"] is audio
        if step==3:
            assert not bool(v[:,:,:prefix].any())
        else:
            assert float(v[0,0,0,0,0]) > 0
            assert bool((v*256==(v*256).round()).all())
    state.verify()
    with pytest.raises(RuntimeError,match="unexpected sigma"):
        state.sampler_mask(torch.tensor([.11]),packed)


def test_fail_closed_and_model_clone():
    class Fake:
        def __init__(self):
            self.model_options={}
            self.hooks={}
        def clone(self):
            child=Fake()
            child.model_options=self.model_options.copy()
            return child
        def set_model_denoise_mask_function(self,fn):
            self.model_options["denoise_mask_function"]=fn
        def add_wrapper_with_key(self,kind,key,fn):
            self.hooks[key]=fn
    root=Fake()
    clone,state=D.install(root,(1,24,17,2,2),7,[.9,.5,0],lambda msg:None)
    assert clone is not root and not root.model_options and not root.hooks
    assert clone.model_options["denoise_mask_function"].__self__ is state
    assert clone.hooks["h3zs_pi_dynamic_v1"].__self__ is state
    with pytest.raises(RuntimeError,match="incomplete"):
        state.verify()
    with pytest.raises(RuntimeError,match="before sampler"):
        state.model_mask(lambda **kw:kw)
    with pytest.raises(ValueError,match="conflicts"):
        D.install(clone,(1,24,17,2,2),7,[.9,.5,0],lambda msg:None)
    with pytest.raises(ValueError):
        D.DynamicPrefixMask((1,24,17,2,2),7,[.9,.9,0])
