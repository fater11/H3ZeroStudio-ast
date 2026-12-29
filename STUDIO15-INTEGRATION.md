# Studio 1.5 integration — H3ZeroStudio-Lab

Date: 2026-12-26. Existing projects, models, presets, and default Ref2VA settings are preserved.

## Changes

- AV Tail 39 (`lf_av_tail`): optional native continuation. Decodes previous AV and re-encodes a 39-frame RGB / 65-token audio guide. The native guide path is used for full/draft; the established protected continuation is preserved in refine. Exact extents are checked in the cache. Use 2 overlap blocks on EACH Extend segment. Requires native audio VAE and audio seam lock. Not intended for timeline-locked audio, pi-Flow, UltraFrame, segmented refine, Luna, or independent pass 2. Experimental until real-model comparison.
- Native Bridge: opt-in retry in a region. When either seam fails the hard threshold, generate one alternative with a different seed and keep the result with the lower maximum seam ratio (then sum). A failed retry keeps the original; interruptions remain interruptions. Native two-ended Bridge only; no automatic retry of legacy fallback.
- Script Review: checks explicit timed dialogue and repeated dialogue at overlap boundaries; changes are suggestions, not automatic rewriting of plans.
- Quality Control: AV join observation (RGB motion/drift/freeze, audio level/spectrum/overlap lag), existing speech and visual checks aggregated into an evidence graph. Unchecked modalities are not reported as passed. This is diagnostic, not a new identity/OCR model.
- Selective rerun: inspect the failed segment and its Extend descendants up to the next independent cut; confirm before changing seed and queuing. Locked/pinned/stale dependencies are protected. Other existing valid renders are reused.
- Cache contracts: validate AV dimensions, canvas and expected extents for the new mode, with no change to legacy cache acceptance. Resume remains at persisted draft/final boundaries, not at arbitrary diffusion steps.
- Smart Export: precise cumulative rational durations, video-only packet joining where compatible, one independent continuous audio mux; reject incompatible stream signatures/timestamps/metadata and validate final frames and audio before accepting the packet-copy path.

## Validation and controlled real-model A/B

CPU/unit/JS and synthetic export checks cover logic and integration; they do not prove subjective MiniMax quality. No new dependencies, SOL Attention or SDPA settings are introduced.

After restarting ComfyUI, compare the existing native guide baseline with AV Tail 39 on a duplicate test project:
- Ref2VA only, same model (e.g. DaSiWa INT8 ConvRot or Sulphur3), seed, LoRA, resolution, prompt, sampler and scheduler; normal 8+3 Hi-Res (1–1.2 MP) and a 60-second multi-clip scene.
- Two 39-frame overlap blocks for both variants; audio seam lock on; no locked timeline soundtrack. Preserve the same references and shot transitions.
- Record peak VRAM, wall time, VAE overhead, cache reuse, frame count, final audio duration, intelligibility, face/wardrobe drift and both seam ratios.
- Test an intentionally poor Bridge with retry off/on, compare alternatives, then verify locked scenes remain intact.
- Test cancellation between draft/refine, restart and resume; verify Smart Export on a separate output. Never benchmark by replacing a production project.

Do not change the default continuation until an actual model A/B and a subjective review confirm an improvement.


## 2026-12-27: Guide + Audio Tail (lf_audio_tail)

Real short A/B (RTX 3090, Sulphur3 INT8 ConvRot, 832x1440, 8+3, 124+124 with 39-frame overlap): Native Guide 589.4 s, AV Tail 555.4 s; near-identical peak VRAM (23734 vs 23702 MiB). The first MP4 hash matched exactly. AV Tail improved the diagnostic audio overlap correlation (0.6748 -> 0.9038) and lag (-8 ms -> 0 ms), but worsened the visual join ratio (1.54 -> 2.48, hard jump). Warm model state makes the speed difference non-conclusive.

The third mode keeps the exact native Guide video-prefix path and only decodes/re-encodes the previous audio (39 frames / 65 tokens). It uses the same native audio guard and protected pass 2 as AV Tail. Unique handover key `lf_native_guide_audio_tail_39_v1`; unchanged start segment keys. Optional, no preset migration. Same restrictions as AV Tail. GPU comparison C against a re-run A2 is prepared; do not make it the default before visual/audio comparison and a longer real-model test.
