# UltraFrame in H3ZeroStudio Lab

UltraFrame is an optional Ref2VA sampling mode. The tested checkpoint is
`MiniMax-H3-Pruned-Ref-Delta-Fused-r1024-comfy-int8-convrot.safetensors`.
The original pruned Ref2VA models and Singularity Pruned candidate are accepted
only after a tensor-shape compatibility check. Quality of other accepted
checkpoints is not established by that check.

## Install

Use the Python interpreter belonging to your ComfyUI installation. From the
Lab node directory, run:

```text
python h3s_experimental.py --install UltraFrame
```

This explicitly downloads the pinned upstream source and verifies the adapter
against the expected SHA-256 and size. Git and network access are required.
No upstream code or model weights are included in this repository. A fresh
installation on a different machine has not yet been end-to-end tested.
The installer requires the pinned revision to be available from upstream.

Upstream:
- https://github.com/Relic-Studios/ComfyUI-DWD-UltraFrame
- https://huggingface.co/Relic-Studios/DWD-UltraFrame

Install a compatible pruned checkpoint, MiniMax H3 text encoder, video VAE
(for reference images), audio VAE and
`h3_upscaler_lms_v0.1.safetensors` in the corresponding ComfyUI model folders.
Use a recent ComfyUI build with native H3 and Kitchen INT8 attention.

Restart ComfyUI and refresh the browser. Create a model preset with the above
components and no extra LoRA stack. Disconnect wired MODEL and SAMPLER
overrides. Select UltraFrame 3+1 in Settings > Generation, then Apply.
The retired 2+1 setting is migrated to 3+1. Select a compatible spatial H3 latent upscaler; LMS remains the default. Temporal and Steppe upscalers are excluded. Changing the upscaler invalidates only the refine cache, not the draft. The mode is stored per project. It does not silently change the model preset.

## Scope and evidence

- Image-reference Ref2VA with optional locked timeline soundtrack (Audio Lock).
  Audio/video references, FLF, region/Bridge, face/audio refinement and
  pinned/frozen takes are not supported by this integration.
- Kitchen INT8 attention, with native sub-quadratic attention for the FP32
  exception; no SOL or PyTorch SDPA fallback in the UltraFrame attention hook.
- Clean Stage 1 AV latents are carried across the timeline. Native Lab
  continuation uses a 22-frame overlap. DWD masters are required for cached
  export; ordinary VAE decode is not an equivalent substitute.
- Separate generation and explicit Save Video remain supported.

On RTX 3090, the standalone Ref-Delta-Fused UltraFrame 3+1 benchmark generated
719 frames at 1088x1920 (24 fps, 3 segments, about 30 s) in 25 min 36 s.
The benchmark used a different upstream seam convention (17-frame overlap
plus 5-frame trim); this timing is not a measurement of the native Lab path.
The native integration completed a two-segment 512x512 smoke test with
56 final frames and audio, then assembled the cached movie in 1.48 s.
Long-form visual quality with the native 22-frame seam remains to be checked.

## Audio Lock update

The existing timeline audio encoder supplies frame-aligned soundtrack latents
and coverage masks to both sampling stages. Covered soundtrack tokens override
the previous clip's audio overlap and are restored exactly after sampling.
Unavailable soundtrack sources fail explicitly rather than generating unlocked
audio. The normal timeline audio mix and export settings still apply.

RTX 3090 smoke test: two linked 39-frame segments at 512x512, 22-frame overlap,
56 final frames with audio. All four sampling passes received the expected
65/65 locked audio tokens. Generation completed in 106.22 s; cached assembly
completed in 1.33 s. The regression selection passed 116 tests. Long-form
lip synchronization and subjective visual quality have not yet been assessed.

## 12 December update

The spatial upscaler selector is unlocked. Five short RTX 3090 tests completed at 1088x1920, and LMS, 2D Conv v1 and 3D Conv v2 completed 719-frame native timeline tests. Visual preference was LMS and 3D Conv v2; this is a subjective assessment, not a general quality guarantee. Experimental K3/Capstone and VEDA combinations are not enabled in the production UltraFrame mode.
