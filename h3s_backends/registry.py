"""Private backend registry. Never register or resolve another custom pack's nodes."""
from functools import lru_cache
import importlib
import logging

log=logging.getLogger("H3Lab.backends")
_UPSCALERS={
    "PixaromaH3LatentUpscale":(".pixaroma.node_h3_latent_upscale","PixaromaH3LatentUpscale"),
    "MinimaxH3LatentUpscaler3D":(".lbh.minimax_h3_latent_upscaler_3d","MinimaxH3LatentUpscaler3D"),
    "MinimaxH3LatentUpscalerNode2D":(".lbh.minimax_h3_latent_upscaler_2d","MinimaxH3LatentUpscalerNode2D"),
}

@lru_cache(maxsize=None)
def _load(module,cls):
    return getattr(importlib.import_module(module,__package__),cls)

def upscalers():
    result={}
    for name,(module,cls) in _UPSCALERS.items():
        try:
            result[name]=_load(module,cls)
        except Exception as exc:
            log.warning("Bundled %s unavailable: %s",name,exc)
    return result

def tiled_sampler():
    return _load(".deno.deno_minimax_h3_tiled_sampler","DenoMiniMaxH3TiledSampler")
