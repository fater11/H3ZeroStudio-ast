"""Local video-SR node registry; no third-party custom node imports."""
import logging

log = logging.getLogger("H3Lab.video_sr")
NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

try:
    from .h3s_relay_native import ZL_H3RelayChunked
except Exception as exc:
    log.warning("Native RelayVSR unavailable (ComfyUI core compatibility): %s", exc)
else:
    NODE_CLASS_MAPPINGS["ZL_H3RelayChunked"] = ZL_H3RelayChunked
    NODE_DISPLAY_NAME_MAPPINGS["ZL_H3RelayChunked"] = "H3Lab RelayVSR Auto Chunked"

try:
    from .h3s_kandinsky.video import nodes as K
except Exception as exc:
    log.warning("Native KandinskySR unavailable: %s", exc)
else:
    class ZL_H3KandinskyVideoSRLoader:
        @classmethod
        def INPUT_TYPES(cls):
            return {"required": {
                "dit": (K._files("diffusion_models", "kandinsky6_vsr"),),
                "kvae": (K._files("vae", "kandinsky_kvae"),),
                "upscaler_x2": (K._files("latent_upscale_models", "kandinsky6_sr_latent_upscaler_x2"),),
                "upscaler_x4": (K._files("latent_upscale_models", "kandinsky6_sr_latent_upscaler_x4"),),
                "second_gpu": (["none"] + K._other_gpus(),),
            }}
        RETURN_TYPES = ("H3LAB_KANDINSKY_VIDEO_SR",)
        FUNCTION = "run"
        CATEGORY = "MiniMax H3/H3ZeroStudio Lab"
        def run(self, **kwargs):
            return tuple(K.LoadKandinskyVideoSRModels.execute(**kwargs).args)

    class ZL_H3KandinskyVideoSRUpscale:
        @classmethod
        def INPUT_TYPES(cls):
            return {"required": {
                "models": ("H3LAB_KANDINSKY_VIDEO_SR",),
                "video": ("VIDEO",),
                "scale": (list(K.SCALES),),
                "seed": ("INT", {"default": 42, "min": 0, "max": 0xffffffffffffffff}),
                "overlap": ("FLOAT", {"default": 0.2, "min": 0.0, "max": 0.9}),
                "encoder": (["auto"] + list(K.ENCODERS),),
                "kernels": (["fast", "exact"],),
                "window_frames": ("INT", {"default": 361, "min": 17, "max": 505, "step": 8}),
                "stitch": (["pixels", "latent"],),
            }}
        RETURN_TYPES = ("VIDEO",)
        FUNCTION = "run"
        CATEGORY = "MiniMax H3/H3ZeroStudio Lab"
        def run(self, **kwargs):
            return tuple(K.KandinskyVideoSRUpscale.execute(**kwargs).args)

    NODE_CLASS_MAPPINGS.update({
        "ZL_H3KandinskyVideoSRLoader": ZL_H3KandinskyVideoSRLoader,
        "ZL_H3KandinskyVideoSRUpscale": ZL_H3KandinskyVideoSRUpscale,
    })
    NODE_DISPLAY_NAME_MAPPINGS.update({
        "ZL_H3KandinskyVideoSRLoader": "H3Lab Kandinsky Video SR Loader",
        "ZL_H3KandinskyVideoSRUpscale": "H3Lab Kandinsky Video SR Upscale",
    })
