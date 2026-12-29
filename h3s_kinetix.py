"""Native KinetiX Combat Bridge v1.1 for MiniMax-H3 Ref2VA.

Fixed, checksum-pinned weights from kinetixfx/Kinetix_Combat_Bridge.
Implements the Ref2VA tail / per-token preset documented by
https://github.com/luluka-code/ComfyUI-KinetiX-Bridge . CPU only.
"""
import hashlib
import math
from functools import lru_cache
from pathlib import Path

import torch
import torch.nn.functional as F

FILENAME = "kinetix_combat_bridge_v1.1.safetensors"
SHA256 = "a59866d360819c369c3e82017151ab879aa314cb11058c5858fa6a054e371a9c"


def weights_path():
    import folder_paths
    return Path(folder_paths.models_dir) / "kinetix_bridge" / FILENAME


@lru_cache(maxsize=1)
def _load(path, size, mtime_ns):
    from safetensors.torch import load
    if size != 16832816:
        raise ValueError(f"KinetiX v1.1: unexpected file size: {path}")
    blob = path.read_bytes()
    if hashlib.sha256(blob).hexdigest() != SHA256:
        raise ValueError(f"KinetiX v1.1: SHA-256 mismatch: {path}")
    return load(blob)


def weights():
    path = weights_path()
    if not path.is_file():
        raise FileNotFoundError(f"KinetiX Bridge v1.1: {path}")
    st = path.stat()
    return _load(path, st.st_size, st.st_mtime_ns)


def _predict(x, state):
    def linear(z, name):
        return F.linear(z, state[name + ".weight"], state[name + ".bias"])

    def norm(z, name):
        return F.layer_norm(z, (256,), state[name + ".weight"], state[name + ".bias"])

    h = linear(x, "net.in_proj")
    count = h.size(1)
    freq = torch.exp(torch.arange(0, 256, 2, dtype=torch.float32) * (-math.log(10000) / 256))
    phase = torch.outer(torch.arange(count, dtype=torch.float32), freq)
    h = h + torch.stack((phase.sin(), phase.cos()), dim=-1).flatten(1)
    for layer in range(2):
        prefix = f"net.encoder.layers.{layer}."
        attn = prefix + "self_attn."
        proj = F.linear(norm(h, prefix + "norm1"), state[attn + "in_proj_weight"], state[attn + "in_proj_bias"])
        q, k, v = proj.view(h.size(0), count, 3, 4, 64).permute(2, 0, 3, 1, 4)
        # Bound temporary CPU memory without truncating keys or values.
        kt = k.transpose(-2, -1)
        context = torch.cat([((block * 0.125) @ kt).softmax(-1) @ v for block in q.split(128, dim=2)], 2)
        h = h + linear(context.transpose(1, 2).reshape_as(h), attn + "out_proj")
        h = h + linear(F.gelu(linear(norm(h, prefix + "norm2"), prefix + "linear1")), prefix + "linear2")
    return linear(norm(h, "net.norm"), "net.out_proj")


@torch.inference_mode()
def apply(positive, alpha, log=print):
    if not alpha:
        return positive
    if not 0 < alpha <= 0.25:
        raise ValueError("KinetiX alpha must be between 0 and 0.25")
    state = weights()
    out = []
    for tensor, meta in positive:
        if tensor.ndim != 3 or tensor.shape[-1] != 5120 or not tensor.size(1):
            raise ValueError(f"KinetiX requires [B,T,5120] MiniMax-H3 conditioning, got {tuple(tensor.shape)}")
        n = tensor.size(1)
        start = min(n - 1, round(n * 0.5))
        x = tensor[:, start:].to(device="cpu", dtype=torch.float32)
        power = x.square().mean(-1, keepdim=True)
        pred = _predict(x * (power + 1e-6).rsqrt(), state)
        ratio = ((power + 1e-8) / (pred.square().mean(-1, keepdim=True) + 1e-8)).sqrt()
        tail = x + alpha * (pred * ratio - x)
        if not torch.isfinite(tail).all():
            raise ValueError("KinetiX produced non-finite conditioning")
        result = tensor.clone()
        result[:, start:] = tail.to(tensor)
        out.append([result, dict(meta)])
        log(f"KinetiX Bridge v1.1 CPU: alpha={alpha:g}, tail={n-start}/{n}, per_token")
    if not out:
        raise ValueError("KinetiX: empty positive conditioning")
    return out
