"""Experimental RGB -> VAE overlap for DWD continuation.

Inspired by WanGP's frame recycling, but using Lab's own 17n+5 overlap
and native keyframe/lock contract, not WanGP's 17n+1 history/anchor layout.
Never decode a DWD latent through the ordinary video VAE.
"""
from pathlib import Path
import torch
from . import h3s_core as core, h3s_atomic as atomic


def active(settings, kind="full"):
    return kind=="full" and settings.get("piflow_steps") in (2,4) and settings.get("piflow_reencode_overlap") is True


def overlap_shape(video, count):
    if count<5 or (count-5)%17 or core.latent_t(count)>=video.shape[2]:
        raise ValueError("pi-H3 RGB overlap: invalid H3 frame grid or overlap length")
    return (int(video.shape[0]),int(video.shape[1]),core.latent_t(count),int(video.shape[-2]),int(video.shape[-1]))


def validate_tail(tail, shape):
    if not isinstance(tail,torch.Tensor) or tuple(tail.shape)!=shape or not tail.is_floating_point() or not bool(torch.isfinite(tail).all()):
        raise ValueError("pi-H3 RGB overlap: invalid VAE-encoded tail shape or values")
    return tail.detach().float().cpu().contiguous()


def clean_tail(vae, frames, video, count):
    shape=overlap_shape(video,count)
    if not isinstance(frames,torch.Tensor) or frames.ndim!=4 or frames.shape[0]<count or tuple(frames.shape[1:])!=(shape[-2]*16,shape[-1]*16,3):
        raise ValueError("pi-H3 RGB overlap: DWD frame count/canvas mismatch")
    pixels=frames[-count:].detach().float().cpu().contiguous()
    if not bool(torch.isfinite(pixels).all()):
        raise ValueError("pi-H3 RGB overlap: nonfinite pixels")
    # Keep one aligned 17n+5 window, not a series of independent images.
    # Quantize like WanGP's uint8 input; do not retain all decoded frames.
    pixels=(pixels.clamp(0,1)*255).round().div_(255)
    return validate_tail(vae.encode(pixels),shape)


def cached_tail(directory,key,vae,video,count,frames=None,load_frames=None,log=lambda msg:None):
    """Cache only the encoded overlap. A freshly generated raw DWD take wins.
    When an existing master is the only surviving source (e.g. new overlap),
    disclose the encoded-video roundtrip. Never fall back to noisy DWD rows.
    """
    shape=overlap_shape(video,count)
    path=Path(directory)/"cache"/"pi_rgb_overlap_v1"/str(key)/(str(count)+".pt")
    if frames is None and path.is_file():
        try:
            data=torch.load(path,map_location="cpu",weights_only=True)
            tail=validate_tail(data["tail"],shape)
            log(f"  pi-H3 RGB overlap: cache HIT {count} frames ({shape[2]} latent rows)")
            return tail
        except (OSError,ValueError,RuntimeError,KeyError,EOFError):
            log("  pi-H3 RGB overlap: invalid cached tail; restore from DWD master")
    source="raw DWD frames"
    if frames is None:
        frames=load_frames() if load_frames else None
        if frames is None:
            raise RuntimeError("pi-H3 RGB overlap: previous DWD master missing; regenerate previous take")
        source="saved DWD master (video decode, not VAE decode)"
    tail=clean_tail(vae,frames,video,count)
    atomic.save_torch({"tail":tail},str(path))
    log(f"  pi-H3 RGB overlap: {source} -> VAE encode {count} frames / {shape[2]} latent rows")
    return tail
