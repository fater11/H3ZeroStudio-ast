"""Experimental single-pass pi-H3 schedule-matched overlap mask.

Independent implementation of the concept in ethanfel/ComfyUI-MiniMaxH3-Context-Loop
(drift_control.py, contracts_v05.py). Lab's 22-frame overlap has seven latent rows,
not the upstream 39-frame/12-row recipe. Audio and future rows are untouched.
"""
import math
import torch


class DynamicPrefixMask:
    def __init__(self, video_shape, prefix, sigmas, log=lambda _: None):
        self.shape = tuple(int(x) for x in video_shape)
        self.prefix = int(prefix)
        self.sigmas = tuple(float(s) for s in sigmas)
        if (len(self.shape) != 5 or not 1 <= self.prefix < self.shape[2]
                or len(self.sigmas) < 2 or self.sigmas[-1] != 0
                or any(not math.isfinite(s) for s in self.sigmas)
                or any(a <= b for a,b in zip(self.sigmas,self.sigmas[1:]))):
            raise ValueError("Dynamic pi mask: invalid video shape, overlap or sigma schedule")
        self.taper = min(4,self.prefix)
        self.mask = None
        self.sampler_calls = 0
        self.model_calls = 0
        self.seen = set()
        self.log = log

    def ratio(self, sigma):
        current = float(torch.as_tensor(sigma).detach().float().reshape(-1)[0])
        if not math.isfinite(current) or current <= 0:
            raise ValueError("Dynamic pi mask: invalid model sigma")
        idx = min(range(len(self.sigmas)-1),key=lambda i: abs(self.sigmas[i]-current))
        if abs(self.sigmas[idx]-current) > max(1e-6,abs(current)*1e-5):
            raise RuntimeError(f"Dynamic pi mask: unexpected sigma {current:.8g}")
        return idx, self.sigmas[idx+1]/self.sigmas[idx]

    def rows(self, ratio, device, dtype):
        old = self.prefix-self.taper
        weights = [1.0]*old + [(self.taper-i-1)/self.taper for i in range(self.taper)]
        # Quantize BOTH paths identically to native H3's 1/256 token grid.
        return (torch.ceil(torch.tensor(weights, device=device,dtype=torch.float32)*ratio*256)/256).to(dtype)

    def sampler_mask(self, sigma, denoise_mask, extra_options=None):
        idx, ratio = self.ratio(sigma)
        n = math.prod(self.shape[1:])
        if (denoise_mask.ndim != 3 or denoise_mask.shape[:2] != (self.shape[0],1)
                or denoise_mask.shape[-1] <= n):
            raise RuntimeError("Dynamic pi mask: expected packed AV mask [B,1,N]")
        out = denoise_mask.clone()
        video = out[...,:n].reshape(self.shape)
        rows = self.rows(ratio,video.device,video.dtype)
        video[:,:,:self.prefix] = rows.view(1,1,-1,1,1)
        self.mask = video[:,:1].contiguous()
        self.sampler_calls += 1
        if idx not in self.seen:
            self.seen.add(idx)
            self.log(f"  pi Dynamic Mask: step={idx+1} sigma={self.sigmas[idx]:.6f} next={self.sigmas[idx+1]:.6f} ratio={ratio:.4f} rows={rows.tolist()}")
        return out

    def model_mask(self, executor, *args, **kwargs):
        if self.mask is None:
            raise RuntimeError("Dynamic pi mask: model called before sampler mask")
        previous = kwargs.get("denoise_mask")
        mask = self.mask
        if isinstance(previous,torch.Tensor):
            if previous.shape[1:] != mask.shape[1:]:
                raise RuntimeError("Dynamic pi mask: model video mask shape mismatch")
            mask = mask.to(device=previous.device,dtype=previous.dtype).expand_as(previous)
        kwargs["denoise_mask"] = mask
        self.model_calls += 1
        return executor(*args, **kwargs)

    def verify(self):
        if len(self.seen) != len(self.sigmas)-1 or self.model_calls < self.sampler_calls:
            raise RuntimeError(f"Dynamic pi mask hooks incomplete: schedule={len(self.seen)}/{len(self.sigmas)-1}, sampler={self.sampler_calls}, model={self.model_calls}")
        self.log(f"  pi Dynamic Mask verified: sampler={self.sampler_calls}, model={self.model_calls}, schedule={len(self.seen)}")


def install(model, video_shape, prefix, sigmas, log):
    from comfy.patcher_extension import WrappersMP
    model = model.clone()
    if model.model_options.get("denoise_mask_function") is not None:
        raise ValueError("Dynamic pi mask conflicts with an existing denoise-mask patch")
    state = DynamicPrefixMask(video_shape,prefix,sigmas,log)
    model.set_model_denoise_mask_function(state.sampler_mask)
    model.add_wrapper_with_key(WrappersMP.APPLY_MODEL,"h3zs_pi_dynamic_v1",state.model_mask)
    return model,state
