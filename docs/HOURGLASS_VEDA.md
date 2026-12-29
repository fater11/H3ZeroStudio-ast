# Opt-in Kitchen + VEDA + Hourglass (Ref2VA)

Requires installed ComfyUI-H3-Hourglass (tested v1.2.1), Kitchen INT8 attention,
and minimax_h3_r2va_veda_preview_fp8.safetensors for the combined profile.
In Settings > Acceleration, select either trial button. This switches only the
current project to project settings, disables competing acceleration patches,
and leaves timing, model, steps, and all old presets untouched. Set CFG=1
for both passes; the measured profile used regular 8+3. Each pass must be
64-pixel aligned; the optional tile suggestion searches 256-pixel spatial
multiples with bounded area and aspect changes, using valid draft scales.
The separate FFN memory saver is suspended only for this run.

Standalone benchmark: RTX 3090, Singularity V3 TurboFusion INT8 ConvRot,
243 frames, 768x512 draft, 1536x1024 final, same seed/prompt/reference.
Kitchen 648 s; Hourglass 451.9 s; Hourglass audio protection 2 477.4 s;
VEDA 500.4 s; VEDA+Hourglass audio protection 2 398.3 s (38.5% less time).
Grow+Hourglass 715.3 s; Grow+VEDA+Hourglass 479.1 s. Grow not enabled by
this profile. All variants recognized the two target phrases in Whisper;
sampled frames are not proof of motion quality.

The installed Hourglass node is attached fresh after VEDA per sampling stage.
The old VEDA-only path retains the Studio outer guard. The combined profile
uses VEDA native fallback for compressed layouts, not an unsafe forced tile
mapping (308 such fallbacks in the standalone benchmark). Kitchen remains
the selected dense backend; the profile fails rather than implicitly selecting
PyTorch SDPA. Actual speed and quality may vary with duration, canvas, references,
and continuations. The measured timings were standalone, not production Studio.

## Studio mask compatibility (v2)
The 28.75-second four-segment Studio A/B exposed a real incompatibility:
Hourglass refuses tensor video modulation. Studio's audio lock creates a
nested A/V noise mask even when all video values are one. Keep the existing
mask and locked continuation exactly as before; bypass Hourglass on masked
or prefix-locked stages while keeping Kitchen and optional VEDA. Only
unmasked stages use Hourglass. This changes the opt-in cache identity to
hourglass_v2; legacy presets remain untouched. Re-run the long A/B before
making any default changes. The standalone benchmark is not a measurement
of this hybrid profile.


## Automatic default for new projects (2026-12-29)

After the long Ref2VA A/B/C benchmark on RTX 3090 (28.75 s, 690 frames, four segments, 1536x1024, 8+3), use the tested hybrid profile for compatible new projects. Kitchen: 1950 s; Kitchen + VEDA: 1761.7 s; Kitchen + VEDA + Hourglass V2: 1623 s. The hybrid reduced elapsed time by 16.8% and 7.9% respectively. Audio protection=2. The manual profiles remain available.

New projects snapshot the current global settings into project-local settings only if the tested capabilities are installed and no conflicting manual mode is selected. Existing project IDs, global settings and presets are not rewritten. In auto mode, use Kitchen + VEDA without Hourglass if the primary sampling canvas is not aligned to 64 or CFG is not 1; skip the stage-local Hourglass wrapper for masked/locked or incompatible passes. Conflicting special modes disable both accelerators. Runtime absence of VEDA/predictor falls back to Kitchen; absent Hourglass falls back to Kitchen + VEDA. Kitchen must be installed. No automatic canvas, CFG, duration or step changes.
