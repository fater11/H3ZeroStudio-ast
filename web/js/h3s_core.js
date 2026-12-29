import { T } from "./h3s_i18n.js";
// H3ZeroStudio: pure project/timeline logic. Mirror of h3s_core.py (tests/test_core_parity.py compares both).
export const FPS = 24;
export const AUDIO_LATENT_FPS = 40;
export const CANVAS_MULTIPLE = 32;
export const MAX_REF_IMAGES = 9;
export const TRAINED_MIN_FRAMES = 124;
export const TRAINED_MAX_FRAMES = 362;
export const MIN_FRAMES = 22;
export const MAX_FRAMES = 17 * 56 + 5;
export const CATEGORY_ORDER = ["character", "location", "other"]; // image references, in <Picture N> order
export const ASSET_CATEGORIES = [...CATEGORY_ORDER, "audio", "video"];
export const AUDIO_INPUT_ID = "input";
export const MAX_REF_AUDIOS = 3;
export const MAX_REF_VIDEOS = 3;
export const REF_VIDEO_MAX_SEC = 15;
export const ASPECTS = { "16:9": [16, 9], "9:16": [9, 16], "1:1": [1, 1], "4:3": [4, 3], "3:4": [3, 4], "21:9": [21, 9] };
export const SCHEMA_VERSION = 1;
export const DEFAULT_CONTINUITY = "Continuity: <Picture {n}> is the last frame of the previous shot of this video; " +
  "continue seamlessly from it and keep characters, faces, clothing, lighting and details consistent with <Picture {n}>.";
export const AUDIO_REF_PHRASE = "Use {tags} as the sound reference of this shot.";
export const VIDEO_REF_PHRASE = "Use {tags} as the motion reference of this shot.";
export const DEFAULT_SETTINGS = {
  model_preset: "", kf_preset: "", prompt: "", negative: "", aspect: "16:9", res_mode: "mp", ratio: "2.39:1", image_ratio: 0, kf_fit: "crop", kf_pad: "blur", megapixels: 0.5, width: 960, height: 544,
  steps: 20, cfg: 1.0, sampler: "res_multistep", scheduler: "simple", shift_video: 12.0, shift_audio: 3.0,
  seed: 0, fps: FPS, denoise: 1.0, overlap_blocks: 1, audio_context_sec: 1.0, self_anchor_voice: false, lock_overlap: true, anchor: 0, continuation_method: "h3studio", continuity_ref: true,
  continuity_phrase: DEFAULT_CONTINUITY, ref_size: "match", cache: true,
  audio_seam_lock: true, audio_xfade: true, audio_xfade_sec: 0.4, audio_match: true, audio_declick: true, audio_normalize: "off", audio_gate: false, audio_gate_threshold: -45, audio_gate_depth: 20, audio_limiter: true, audio_denoise: "off", level_lock: true, level_lock_frames: 12, magnet: false, vram_headroom_gb: 0,
  preview_tiny_vae: "auto", preview_max_res: 512, preview_quality: 80, preview_frames: 48,
  swap_expand: 16, swap_feather: 12, swap_fill_holes: true, swap_temporal_expand: 2,
  refine_prompt: "", export_grain: 0, export_preset: "", auto_assemble: true,
  preview_fps: 0, preview_suppress: true, preview_audio: true,
  verbose_log: true,
  // draft mode (see h3s_core.py): quality "final" | "draft"; final_mode "full" | "refine" (final from the draft)
  quality: "final", ultraframe_mode: "", final_mode: "full", piflow_reencode_overlap: false, context_carry: "both", legacy_continuation: false, ld_context:"off", ld_audio_frames:96, ld_shift_blocks:1, ld_anchor_strength:0, ld_refine_independent:false, latent_norm: "off", pi_masked_hold: false, pi_hold_denoise: 0, pi_dynamic_mask: false, pi_context_prepare: "off", pi_audio_guide_only: false, pi_nondwd: false, pi_scene_ref: false, piflow_max_t: 0, piflow_final_scale: 0, piflow_steps: 0, piflow_lora2: "", piflow_lora4: "", motion_drop:false, motion_masked_hold:false, motion_decode_context:0, chain_tiled:false, motion_tile_vram:0, motion_sparse_after:0, motion_disk_decode:false, video_ramp_frames: 0, segmented_refine:false, segmented_draft_mp:.25, segmented_window_sec:5, segmented_overlap_frames:5, codecopsd_enabled:false, codecopsd_drop:66, codecopsd_veda_experiment:false, scene_palette_anchor:true, scene_palette_strength:1, segmented_palette_anchor:true, segmented_palette_strength:.5, segmented_tone_strength:.25, segmented_vram_gb:16, segmented_vae_tiled:false, segmented_vae_overlap:8, draft_scale: 0.5, draft_steps: 0, draft_from_final: false, save_drafts: false, lowhigh_low_steps: 0, lowhigh_scale: 0.60, lowhigh_denoise: 0.65, high_sigma_schedule: "default", high_mode:"split", tile_width:896, tile_height:704, tile_overlap_x:256, tile_overlap_y:320, unload_text_encoder:false, refine_sigma: 0.4, refine_schedule_mode: "sigma", refine_denoise: 0.30, refine_identity_images: false, refine_steps: 0, refine_seed: -1, upscale_method: "learned", upscale_rev: 5, seg_upscale: { method: "latent", scale: 2 }, upscale_chunk_sec: 5.0, upscale_chunk_overlap: 1, upscale_profiles: null,
  draft_sampler: "", draft_scheduler: "", draft_cfg: 0, refine_sampler: "", refine_scheduler: "", refine_cfg: 0, settings_scope: "project",
  // «custom SIGMAS» schedules (with the scheduler of the same level): "1.0, 0.5, 0.0" — the exact list
  // replaces the model's curve, the step count is len − 1
  sigmas: "", draft_sigmas: "", refine_sigmas: "",
  // «Настройки → Апскейл» → «Модель доработки»: the refine after the upscale runs on the project / clip presets
  // ("project") or on the user's own model + LoRA ("custom"), see upscaleGen
  upscale_gen: { mode: "project", model: "", loras: [], lora_strength: 1 },
  // the learned H3 latent upscaler model (models/latent_upscale_models); "" = the first found (auto)
  upscale_model: "",
  accel: { attention: "kitchen", sparse: false, sparse_keep: 10, sparse_method: "vsa", sparse_start: 0.0,
           veda: false, veda_predictor: "", veda_generated_sparsity: "32", veda_reference_sparsity: "32", veda_full_attention_layers: "0,1,49", veda_full_attention_steps: "", veda_verbose: false, hourglass: false, hourglass_auto: false, hourglass_audio: 2, teacache: false, teacache_thresh: 0.15, forecastcache: false, forecast_threshold: 0.15, forecast_max_skip: 1, forecast_scope: "low",
           compile: false, compile_backend: "inductor" },
  memsave: { mode: "auto", chunks: 2, threshold: 4096 },   // v6m «Экономия памяти» (h3s_memory)
};
export const DRAFT_SCALES = [0.45, 0.5, 0.55, 0.60, 0.67, 0.75];
export const REFINE_SIGMA_RANGE = [0.15, 0.8];
export const UPSCALE_METHODS = ["learned"];   // nearest-exact / VAE-Lanczos / RTX removed
// «Апскейл отрезка» (see h3s_upscale.py)
export const SEG_UPSCALE_METHODS = ["latent", "tiles"];
export const SEG_UPSCALE_SCALES = [1.5, 2.0];   // legacy multipliers (migrated to "mp")
export const SEG_UPSCALE_MP_PRESETS = [1.0, 1.5, 2.0, 2.5, 3.0, 4.0];
export const SEG_UPSCALE_MP_RANGE = [0.01, 8.5];
export const UPSCALE_CHUNK_SEC_RANGE = [2.0, 30.0];
export const UPSCALE_CHUNK_OVERLAP_RANGE = [1, 3];
/** Half-up rounding (mirror of h3s_core._round). */
export const roundHalf = (x, d) => Math.floor(Number(x) * 10 ** d + 0.5) / 10 ** d;
export const SEG_UPSCALE_SIGMA = { latent: 0.4, tiles: 0.6 };
export const SEG_UPSCALE_SIGMA_RANGE = [0.1, 1.0];
export const SEG_UPSCALE_SIGMA_OLD_TILES = 0.35;   // the tiles default before upscale_rev 4
export const UPSCALE_REV = 5;

/** v6m «Экономия памяти»: chunked feed-forward (mirror of h3s_memory.normalize). */
export const MEMSAVE_MODES = ["off", "auto", "on"];
export function normalizeMemsave(v) {
  v = v && typeof v === "object" ? v : {};
  const n = (x, d, lo, hi) => { const y = Math.trunc(Number(x)); return Number.isFinite(y) ? Math.max(lo, Math.min(hi, y)) : d; };
  return { mode: MEMSAVE_MODES.includes(v.mode) ? v.mode : "auto", chunks: n(v.chunks ?? 2, 2, 1, 16), threshold: n(v.threshold ?? 4096, 4096, 256, 262144) };
}
export function normalizeAccel(raw) {
  const d = { attention: "kitchen", sparse: false, sparse_keep: 10, sparse_method: "vsa", sparse_start: 0.0,
              veda: false, veda_predictor: "", veda_generated_sparsity: "32", veda_reference_sparsity: "32", veda_full_attention_layers: "0,1,49", veda_full_attention_steps: "", veda_verbose: false, hourglass: false, hourglass_auto: false, hourglass_audio: 2, teacache: false, teacache_thresh: 0.15, forecastcache: false, forecast_threshold: 0.15, forecast_max_skip: 1, forecast_scope: "low", compile: false, compile_backend: "inductor" };
  raw = raw && typeof raw === "object" ? raw : {};
  const att = String(raw.attention || d.attention).toLowerCase();
  d.attention = ["kitchen", "sage", "flash", "pytorch"].includes(att) ? att : "kitchen";
  d.sparse = !!raw.sparse;
  const keep = Math.trunc(Number(raw.sparse_keep));
  d.sparse_keep = Math.max(2, Math.min(50, Number.isFinite(keep) ? keep : 10));
  d.sparse_method = String(raw.sparse_method || "vsa").trim().toLowerCase() === "sla" ? "sla" : "vsa";
  const sstart = Number(raw.sparse_start);
  d.sparse_start = Math.round(Math.max(0, Math.min(1, Number.isFinite(sstart) ? sstart : 0)) * 1000) / 1000;
  d.veda = !!raw.veda; d.veda_predictor = String(raw.veda_predictor || "").slice(0, 300);
  for(const k of ["veda_generated_sparsity","veda_reference_sparsity","veda_full_attention_layers","veda_full_attention_steps"])d[k]=String(raw[k]??d[k]).trim().slice(0,300);
  d.veda_verbose=!!raw.veda_verbose;
  d.hourglass=!!raw.hourglass;
  d.hourglass_auto=raw.hourglass_auto===true;
  d.hourglass_audio=(raw.hourglass_audio===0 || raw.hourglass_audio==="0" || raw.hourglass_audio==="0.0") ? 0 : 2;
  if(d.hourglass && d.veda && !d.veda_predictor)d.veda_predictor="minimax_h3_r2va_veda_preview_fp8.safetensors";
  d.teacache = !!raw.teacache;
  const thr = Number(raw.teacache_thresh); d.teacache_thresh = Math.round(Math.min(0.5, Math.max(0.05, Number.isFinite(thr) ? thr : 0.15)) * 1000) / 1000;
  d.forecastcache = !!raw.forecastcache;
  const ft=Number(raw.forecast_threshold ?? 0.15);
  d.forecast_threshold = Math.round(Math.max(0.05, Math.min(0.30, Number.isFinite(ft) ? ft : 0.15)) * 1000) / 1000;
  const fskip=Math.trunc(Number(raw.forecast_max_skip ?? 1));
  d.forecast_max_skip=Math.max(1, Math.min(2, Number.isFinite(fskip) ? fskip : 1));
  d.forecast_scope=raw.forecast_scope === "single" ? "single" : "low";
  d.compile = !!raw.compile; d.compile_backend = raw.compile_backend === "cudagraphs" ? "cudagraphs" : "inductor";
  // Spark-H3: replaces the attention core, so VSA/Veda are not stacked on it
  const pick = (x, list, dflt) => { const v = String(x || "").toLowerCase().trim(); return list.includes(v) ? v : dflt; };
  d.spark = !!raw.spark;
  d.spark_mode = pick(raw.spark_mode, ["fidelity", "speed", "custom", "dense"], "fidelity");
  d.spark_scope = pick(raw.spark_scope, ["target-video", "joint-video"], "target-video");
  d.spark_dense_backend = pick(raw.spark_dense_backend, ["inherit", "kitchen", "sage", "sdpa"], "inherit");
  d.spark_strict = !!raw.spark_strict;
  const r3 = (x, dflt, lo) => { const y = Number(x); return Math.round(Math.min(1, Math.max(lo, Number.isFinite(y) ? y : dflt)) * 1000) / 1000; };
  d.spark_topk = r3(raw.spark_topk, 0.2, 0.05);
  d.spark_warmup = r3(raw.spark_warmup, 0.1, 0);
  return d;
}

// «Сила доработки» choices of the upscale profiles; RECOMMENDED marks the user-tested value of a method
export const SEG_UPSCALE_SIGMA_CHOICES = [0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 1.0];
export const SEG_UPSCALE_SIGMA_RECOMMENDED = { latent: 0.4, tiles: 0.6 };
// Рекомендуемый профиль апскейла отрезка (зеркало h3s_core.RECOMMENDED_UPSCALE)
export const RECOMMENDED_UPSCALE = {
  latent: { mp: 2.0, sigma: 0.4, steps: 0, chunk: true, chunk_sec: 5.0, chunk_overlap: 1 },
  tiles: { mp: 2.0, sigma: 0.6, steps: 0, chunk: false, chunk_sec: 5.0, chunk_overlap: 1 },
};
export const UPSCALE_LABELS = { latent: T("Окна (латент + доработка)"), tiles: T("Плитки (SyncTile)") };
export function normalizeUpscale(u) {
  if (!u || typeof u !== "object") return null;
  // rev 5: RTX removed — migrate saved projects to tiles at σ 0.60
  if (u.method === "rtx") { u = { ...u, method: "tiles", sigma: SEG_UPSCALE_SIGMA.tiles }; delete u.quality; }
  if (!SEG_UPSCALE_METHODS.includes(u.method)) return null;
  const m = u.method;
  const sg = Math.round(Math.min(SEG_UPSCALE_SIGMA_RANGE[1], Math.max(SEG_UPSCALE_SIGMA_RANGE[0], num(u.sigma, SEG_UPSCALE_SIGMA[m]))) * 1000) / 1000;
  const mp = num(u.mp, 0);
  let out;
  if (mp > 0) out = { method: m, mp: roundHalf(Math.min(SEG_UPSCALE_MP_RANGE[1], Math.max(SEG_UPSCALE_MP_RANGE[0], mp)), 4), sigma: sg };
  else { const sc0 = num(u.scale, 2.0); out = { method: m, scale: SEG_UPSCALE_SCALES.reduce((a, b) => (Math.abs(b - sc0) < Math.abs(a - sc0) ? b : a)), sigma: sg }; }
  if (m === "tiles") {
    const t = u.tile;
    if (Array.isArray(t) && t.length === 2 && num(t[0], 0) > 0 && num(t[1], 0) > 0) out.tile = t.map((x) => Math.trunc(Math.min(TILE_PX_RANGE[1], Math.max(TILE_PX_RANGE[0], snap32(num(x, 0))))));
    let ov = Math.trunc(num(u.tile_ov, 0));
    if (ov > 0) { ov = Math.min(TILE_OV_RANGE[1], Math.max(TILE_OV_RANGE[0], ov)); out.tile_ov = ov - (ov % 2); }
  }
  return out;
}
export const TILE_PX_RANGE = [256, 2048], TILE_OV_RANGE = [2, 32];
/** Tile starts (cells) covering `length` (mirror of h3s_upscale.tile_positions). */
export function tilePositions(length, tile, minOv) {
  if (tile >= length) return [0];
  minOv = Math.max(0, Math.min(minOv, tile - 2));
  const n = Math.max(2, Math.ceil((length - minOv) / (tile - minOv))), out = new Set();
  for (let i = 0; i < n; i++) { const s = Math.round(i * (length - tile) / (n - 1)); out.add(Math.min(length - tile, s - (s % 2))); }
  return [...out].sort((a, b) => a - b);
}
/** Tile grid of a tiled upscale (mirror of h3s_upscale.plan_crops): base canvas bw×bh px → target W×H px. */
export function tileGrid(bw, bh, W, H, up) {
  const lh = H / 16, lw = W / 16, t = up?.tile || [bw, bh];
  const th = Math.min(lh, Math.floor(t[1] / 16) - (Math.floor(t[1] / 16) % 2)), tw = Math.min(lw, Math.floor(t[0] / 16) - (Math.floor(t[0] / 16) % 2));
  const ovy = up?.tile_ov || Math.max(4, Math.min(16, Math.floor(th / 3))), ovx = up?.tile_ov || Math.max(4, Math.min(16, Math.floor(tw / 3)));
  const ys = tilePositions(lh, th, ovy), xs = tilePositions(lw, tw, ovx);
  return { rows: ys.length, cols: xs.length, tw: tw * 16, th: th * 16, ov: Math.min(ovx, ovy) * 16, ys, xs, lh, lw };
}
/** Target canvas of an upscale (mirror of h3s_core.upscale_canvas): {mp} megapixel target, legacy {scale} or a number. */
export function upscaleCanvas(w, h, up) {
  if (up && typeof up === "object") {
    if (num(up.mp, 0) > 0) { const k = Math.sqrt(Number(up.mp) * 1e6 / (w * h)); return [snap32(w * k), snap32(h * k)]; }
    up = num(up.scale, 2.0);
  }
  return [snap32(w * up), snap32(h * up)];
}
export function mpForScale(w, h, scale) {
  const t = upscaleCanvas(w, h, scale);
  for (const d of [2, 3, 4]) { const mp = roundHalf(w * h * scale * scale / 1e6, d), c = upscaleCanvas(w, h, { mp }); if (c[0] === t[0] && c[1] === t[1]) return mp; }
  return roundHalf(t[0] * t[1] / 1e6, 4);
}
export function migrateUpscale(u, w, h) {
  if (!u || "mp" in u || !("scale" in u)) return u;
  const out = {}; for (const [k, v] of Object.entries(u)) { if (k === "scale") out.mp = mpForScale(w, h, v); else out[k] = v; }
  return out;
}
/** Key / signature form: an mp reproducing an old ×1.5 / ×2 canvas hashes as that multiplier (mirror of upscale_key_form). */
export function upscaleKeyForm(up, w, h) {
  if (up && "mp" in up) {
    const c = upscaleCanvas(w, h, up);
    for (const sc of SEG_UPSCALE_SCALES) { const o = upscaleCanvas(w, h, sc); if (o[0] === c[0] && o[1] === c[1]) { const out = {}; for (const [k, v] of Object.entries(up)) { if (k === "mp") out.scale = sc; else out[k] = v; } return out; } }
  }
  return up;
}
/** Window starts (blocks) — plan_windows of ComfyUI-H3-WindowedRefine (mirror of h3s_core.chunk_starts). */
export function chunkStarts(k, m, o) {
  m = Math.max(1, Math.min(Math.trunc(m), k)); o = Math.max(0, Math.min(Math.trunc(o), m - 1));
  const last = k - m; if (last <= 0) return [0];
  const n = Math.max(2, Math.min(Math.ceil(last / (m - o)) + 1, last + 1)), out = new Set();
  for (let i = 0; i < n; i++) out.add(roundHalf(i * last / (n - 1), 0));
  return [...out].sort((a, b) => a - b);
}
/** Temporal chunks of a clip's upscale: [count, chunk frames (0 = off), overlap blocks] (mirror of upscale_chunking). */
export function upscaleChunking(s, frames, method = null) {
  let sec, ov;
  if (method) { const pr = upscaleProfile(s, method); sec = pr.chunk ? num(pr.chunk_sec, 5) : 0; ov = pr.chunk_overlap; }
  else { sec = num(s.upscale_chunk_sec, 0); ov = s.upscale_chunk_overlap; }
  if (sec <= 0) return [1, 0, 0];
  const cf = snapFrames(sec * FPS), m = (latentT(cf) - 2) / 5;
  const o = Math.max(1, Math.min(Math.trunc(num(ov, 1)), m - 1)), k = (latentT(frames) - 2) / 5;
  return [frames > cf + 34 ? chunkStarts(k, m, o).length : 1, cf, o];
}
// every upscale method keeps its own profile (mirror of h3s_core.normalize_upscale_profile & co)
export const UPSCALE_CHUNK_DEFAULT = { latent: true, tiles: false };
export const UPSCALE_UP_FIELDS = ["mp", "scale", "sigma", "tile", "tile_ov"];
const pick = (o, keys) => { const r = {}; for (const k of keys) if (o && k in o) r[k] = o[k]; return r; };
export function normalizeUpscaleProfile(m, p) {
  p = p && typeof p === "object" ? p : {};
  const u = normalizeUpscale({ ...pick(p, UPSCALE_UP_FIELDS), method: m }) || normalizeUpscale({ method: m, scale: 2 });
  const out = {}; for (const [k, v] of Object.entries(u)) if (k !== "method") out[k] = v;
  out.steps = Math.trunc(Math.max(0, Math.min(200, num(p.steps, 0))));
  out.sampler = String(p.sampler || "").slice(0, 64);
  out.scheduler = String(p.scheduler || "").slice(0, 64);
  out.sigmas = String(p.sigmas || "").slice(0, SIGMAS_TEXT_MAX);
  out.chunk = "chunk" in p ? !!p.chunk : UPSCALE_CHUNK_DEFAULT[m];
  const cs = num(p.chunk_sec, 5.0);
  out.chunk_sec = roundHalf(Math.min(UPSCALE_CHUNK_SEC_RANGE[1], Math.max(UPSCALE_CHUNK_SEC_RANGE[0], cs > 0 ? cs : 5.0)), 1);
  out.chunk_overlap = Math.trunc(Math.min(UPSCALE_CHUNK_OVERLAP_RANGE[1], Math.max(UPSCALE_CHUNK_OVERLAP_RANGE[0], num(p.chunk_overlap, 1))));
  return out;
}
export function normalizeUpscaleProfiles(st) {
  const seg_upscale = st.seg_upscale;
  let raw = st.upscale_profiles;
  if (!raw || typeof raw !== "object" || !SEG_UPSCALE_METHODS.some((m) => raw[m] && typeof raw[m] === "object")) {
    const cs = num(st.upscale_chunk_sec, 5.0), co = st.upscale_chunk_overlap ?? 1, size = pick(seg_upscale, ["mp", "scale"]);
    raw = {};
    for (const m of SEG_UPSCALE_METHODS) {
      const base = m === seg_upscale.method ? pick(seg_upscale, UPSCALE_UP_FIELDS) : { ...size, sigma: SEG_UPSCALE_SIGMA[m] };
      raw[m] = { ...base, chunk: m === seg_upscale.method ? cs > 0 : UPSCALE_CHUNK_DEFAULT[m], chunk_sec: cs > 0 ? cs : 5.0, chunk_overlap: co };
    }
  }
  const out = {}; for (const m of SEG_UPSCALE_METHODS) out[m] = normalizeUpscaleProfile(m, raw[m]);
  st.upscale_profiles = out;
  st.seg_upscale = profileUpscale(st, seg_upscale.method);
}
export function upscaleProfile(s, method) { const pr = (s.upscale_profiles || {})[method]; return pr && typeof pr === "object" ? pr : normalizeUpscaleProfile(method, null); }
export function profileUpscale(s, method) { return normalizeUpscale({ ...pick(upscaleProfile(s, method), UPSCALE_UP_FIELDS), method }); }
export function normalizeUpscaleGen(ug) {
  ug = ug && typeof ug === "object" ? ug : {};
  const raw = Array.isArray(ug.loras) ? ug.loras : ug.lora ? [ug.lora] : [];
  const st0 = roundHalf(Math.min(10, Math.max(-10, num(ug.lora_strength, 1))), 2);
  const one = (x) => {
    if (typeof x === "number") x = String(x);
    if (typeof x === "string") { const f = x.trim().slice(0, 300); return f ? { file: f, on: true, sm: st0, sc: st0 } : null; }
    if (x && typeof x === "object") {
      const f = String(x.file || "").trim().slice(0, 300);
      if (!f) return null;
      return { file: f, on: x.on !== false,
               sm: roundHalf(Math.min(10, Math.max(-10, num(x.sm, st0))), 2),
               sc: roundHalf(Math.min(10, Math.max(-10, num(x.sc, st0))), 2) };
    }
    return null;
  };
  return { mode: ug.mode === "custom" ? "custom" : "project",
           model: String(ug.model || "").slice(0, 300),
           loras: raw.map(one).filter(Boolean).slice(0, 8) };
}
/** The refine's own model + LoRAs (settings.upscale_gen): null = the project / clip presets (mirror of core.upscale_gen). */
export function upscaleGen(s) {
  const ug = (s && s.upscale_gen) || {};
  if (ug.mode !== "custom" || !ug.model) return null;
  return { model: ug.model, loras: (ug.loras || []).filter((l) => l && l.file) };
}
export function upscalePassParams(project, index, method) {
  const p = passParams(project, index, "refine"), pr = upscaleProfile(project.settings, method);
  if (pr.steps) p.steps = pr.steps;
  if (pr.sampler) p.sampler = pr.sampler;
  if (pr.scheduler) p.scheduler = pr.scheduler;
  if (p.scheduler === SIGMAS_SCHEDULER) {   // the profile's own «custom SIGMAS» win over the refine stage's ones
    const sg = parseSigmas(pr.sigmas);
    if (sg) { p.sigmas = sg; p.steps = sg.length - 1; }
  }
  return p;
}
/** The segment's upscale applies: set and not a take frozen after its upscale (freeze.up). Footage as is too:
 *  its VAE-encoded frames go through the same latent/tiles mode + refine. */
export const upscalable = (seg) => !!seg.upscale && !(seg.freeze && seg.freeze.up);
export const STAGE_KEYS = ["draft_sampler", "draft_scheduler", "draft_cfg", "refine_sampler", "refine_scheduler", "refine_cfg"];
export const RUN_KINDS = ["draft", "refine", "full"];
/** «Настройки»: set-once settings shared by all projects (mirror of h3s_core.GLOBAL_KEYS). */
export const GLOBAL_KEYS = ["ultraframe_mode", "final_mode", "piflow_reencode_overlap", "piflow_steps", "piflow_lora2", "piflow_lora4", "steps", "cfg", "denoise", "sampler", "scheduler", "shift_video", "shift_audio",
               "lowhigh_low_steps", "lowhigh_scale", "lowhigh_denoise", "high_sigma_schedule",
               "high_mode", "tile_width", "tile_height", "tile_overlap_x", "tile_overlap_y", "unload_text_encoder",
               "motion_masked_hold", "motion_decode_context", "chain_tiled", "motion_tile_vram", "motion_sparse_after", "motion_disk_decode",
               "codecopsd_enabled", "codecopsd_drop", "scene_palette_anchor", "scene_palette_strength", "segmented_palette_anchor", "segmented_palette_strength", "segmented_refine", "segmented_draft_mp", "segmented_window_sec", "segmented_overlap_frames", "segmented_tone_strength", "segmented_vram_gb", "segmented_vae_tiled", "segmented_vae_overlap",
               "draft_scale", "draft_steps", "draft_sampler", "draft_scheduler", "draft_cfg", "draft_from_final", "save_drafts",
               "refine_sigma", "refine_schedule_mode", "refine_denoise", "refine_identity_images", "refine_steps", "refine_seed", "refine_sampler", "refine_scheduler", "refine_cfg",
               "sigmas", "draft_sigmas", "refine_sigmas",
               "upscale_method", "upscale_rev", "seg_upscale", "upscale_profiles", "upscale_chunk_sec", "upscale_chunk_overlap", "upscale_gen", "upscale_model", "overlap_blocks", "audio_context_sec", "self_anchor_voice", "lock_overlap", "continuation_method", "continuity_ref",
               "ld_context","ld_audio_frames","ld_shift_blocks","ld_anchor_strength","ld_refine_independent", "latent_norm", "latent_norm_alpha", "context_carry", "legacy_continuation", "piflow_max_t", "piflow_final_scale", "pi_masked_hold", "pi_hold_denoise", "pi_dynamic_mask", "pi_context_prepare", "pi_audio_guide_only", "pi_nondwd", "pi_scene_ref",
               "continuity_phrase", "ref_size", "cache", "audio_seam_lock", "audio_xfade", "audio_xfade_sec", "audio_match", "audio_declick", "audio_normalize", "audio_gate", "audio_gate_threshold",
               "audio_gate_depth", "audio_limiter", "audio_denoise", "level_lock", "level_lock_frames", "magnet", "vram_headroom_gb",
               "preview_tiny_vae", "preview_max_res", "preview_quality", "preview_frames", "preview_fps", "preview_suppress",
               "refine_prompt", "export_grain", "export_preset", "auto_assemble",
               "swap_expand", "swap_feather", "swap_fill_holes", "swap_temporal_expand",
               "verbose_log", "accel", "memsave"];
/** Refine-stage sampler / scheduler / cfg in the sigs — only when set (mirror of h3s_core.refine_extra). */
export function refineExtra(s) { const x = [s.refine_sampler || "", s.refine_scheduler || "", Number(s.refine_cfg || 0)]; return x.some(Boolean) ? [["rx", ...x]] : []; }
export const runKind = (s) => (s.quality === "draft" ? "draft" : s.final_mode === "refine" ? "refine" : "full");
export function workResolution(s, kind = null) {
  const [w, h] = resolution(s);
  if ((kind || runKind(s)) !== "draft") return [w, h];
  const k = s.segmented_refine && s.final_mode === "refine" ? Math.min(1,Math.sqrt(Number(s.segmented_draft_mp ?? .25)*1e6/(w*h))) : Number(s.draft_scale || 0.5);
  return [snap32(w * k), snap32(h * k)];
}
export function passSteps(s, steps, kind) {
  if(s.final_mode==="refine" && s.ultraframe_mode==="3+1") return kind==="draft"?3:kind==="refine"?1:steps;
  if (kind === "draft") return Math.trunc(Number(s.draft_steps || 0)) || steps;
  if (kind === "refine") return Math.trunc(Number(s.refine_steps || 0)) || Math.max(4, Math.floor(steps / 2));
  return steps;
}
/** Effective Low Res steps, linear scale, High Res denoise. Mirrors h3s_core.lowhigh_params. */
export function lowhighParams(s, totalSteps) {
  const n = Math.max(2, Math.trunc(Number(totalSteps) || 2));
  const requested = Math.max(0, Math.trunc(Number(s.lowhigh_low_steps) || 0));
  const automatic = Math.max(1, Math.min(n - 1, Math.floor(n * 2 / 3 + 0.5)));
  const low = requested ? Math.min(n - 1, requested) : automatic;
  const scale = Math.round(Math.max(0.25, Math.min(1, Number(s.lowhigh_scale ?? 0.60))) * 1000) / 1000;
  const denoise = Math.round(Math.max(0.10, Math.min(1, Number(s.lowhigh_denoise ?? 0.65))) * 1000) / 1000;
  return [low, scale, denoise];
}
export const AUDIO_XFADE_RANGE = [0.1, 1.0];
export const DEFAULT_SEGMENT = {
  id: "", name: "", color: 0, frames: 124, prompt: "", refs: [], refs_manual_order: false, voice_bindings: {}, cards: [], link: "extend", gap: 0, overlap_blocks: -1, overrides: {},
  upscale: null, approved: false,
  takes: [], active_take: null, locked: false, freeze: null, pin: null, model_preset: "",
  kf: null,   // v6h «Кадры»: {on, first, last} — image-to-video / first+last frame (fl2va)
  ar: null,   // v6h: «Улучшить звук» params of the active take (later runs keep the enhanced sound)
};
export const MAX_TAKES = 12;
// «Участок»: regenerate a time range in the middle of the video (mirror of h3s_core.DEFAULT_REGION)
export const DEFAULT_REGION = { id: "", name: "", start: 0, end: 0, head: -1, tail: -1, prompt: "", refs: [], cards: [], seed: 0, takes: [], active_take: null, upscale: null, keep_audio: false, native_edit: false, bridge_retry: false };
export const MAX_REGIONS = 16;
export const MARKER_EFFECTS = ["note", "prompt", "boost"];
export const DEFAULT_MARKER = { id: "", frame: 0, label: "", color: 0, effect: "note", text: "", asset: "" };
export const MARKER_PROMPT = "At {t}s: {text}";
export const BOOST_PHRASE = "Strictly preserve the identity of {pics} exactly as in the reference image: " +
  "same face, hairstyle, body proportions and clothing in every frame.";
export const DEFAULT_AUDIO = { clips: [], video_volume: 1.0, input_ref: null };
export const DEFAULT_AUDIO_CLIP = { id: "", asset: AUDIO_INPUT_ID, lane: 0, start: 0.0, in: 0.0, length: 0.0, volume: 1.0, fade_in: 0.0, fade_out: 0.0 };
export const MUSIC_LANE = 2;
export const OVERRIDE_KEYS = ["seed", "refine_seed", "steps", "cfg", "denoise", "sampler", "scheduler", "sigmas", "shift_video", "shift_audio"];
// «custom SIGMAS» (a scheduler select item): the companion text field holds the exact schedule
export const SIGMAS_SCHEDULER = "custom";
export const SIGMAS_TEXT_MAX = 2000;
/** "1.0, 0.5, 0.0" -> [1.0, 0.5, 0.0] (n steps = n+1 values, any curve); null when empty / unparsable (mirror of core.parse_sigmas). */
export function parseSigmas(text) {
  if (typeof text !== "string" || !text.trim()) return null;
  let vals;
  try { vals = text.trim().split(/[,\s]+/).filter(Boolean).map((x) => Math.round(Number(x) * 1e6) / 1e6); }
  catch (e) { return null; }
  return vals.length >= 2 && vals.length <= 1000 && vals.every((x) => Number.isFinite(x)) ? vals : null;
}

let LEGACY_WIN = false;   // v6l hotfix: the old whole-clip key forms (migrateLegacyPins)
const clone = (o) => (o === undefined ? undefined : JSON.parse(JSON.stringify(o)));

// «✦ Ассистент»: chats and API-only prompt-mode presets (mirror of core.normalize_assistant).
export const MAX_ASSIST_CHATS = 20, MAX_ASSIST_MSGS = 200, MAX_ASSIST_PRESETS = 20;
export const ASSIST_BUILTIN_PRESETS = new Set(["chat", "t2va", "ref2va", "i2va", "fl2va", "l2va", "lipsync"]);
function assistSampling(rc, thinking) {
  const defaults = { temperature: thinking ? 1 : 0.7, top_p: thinking ? 0.95 : 0.8, top_k: 20,
    min_p: thinking ? 0.05 : 0, presence_penalty: thinking ? 0 : 1.5, repetition_penalty: 1 };
  const sampling = rc.sampling && typeof rc.sampling === "object" ? rc.sampling : {};
  const profile = sampling[thinking ? "thinking" : "plain"] || {};
  const legacy = !Object.keys(sampling).length && (rc.thinking === undefined || (rc.thinking !== false) === thinking);
  const limits = { temperature: [0, 2], top_p: [0, 1], top_k: [0, 200], min_p: [0, 1], presence_penalty: [-2, 2], repetition_penalty: [0, 2] };
  const out = {};
  for (const [key, fallback] of Object.entries(defaults)) {
    const old = legacy && (key === "temperature" || key === "top_p") ? rc[key] : undefined;
    const [lo, hi] = limits[key], value = Math.max(lo, Math.min(hi, num(profile[key], num(old, fallback))));
    out[key] = key === "top_k" ? Math.trunc(value) : roundHalf(value, 3);
  }
  return out;
}
export function normalizeAssistCfg(rc) {
  rc = rc && typeof rc === "object" ? rc : {};
  return { mode: String(rc.mode || "chat").slice(0, 30),
    temperature: roundHalf(Math.min(2, Math.max(0, num(rc.temperature, 0.7))), 2),
    top_p: roundHalf(Math.min(1, Math.max(0, num(rc.top_p, 0.9))), 2),
    thinking: rc.thinking !== false,
    sampling: { thinking: assistSampling(rc, true), plain: assistSampling(rc, false) },
    max_tokens: (() => { const mt = num(rc.max_tokens, 32768); return Math.trunc(Math.min(32768, Math.max(16, mt === 16000 ? 32768 : mt))); })(),
    sys: String(rc.sys || "").slice(0, 8000),
    ctx_refs: rc.ctx_refs !== false,
    ctx_neighbours: rc.ctx_neighbours === true,
    styles: Array.isArray(rc.styles) ? [...new Set(rc.styles.filter((x) => String(x).trim()).map((x) => String(x).slice(0, 80)))].slice(0, 156) : [],
    engine_defaults: rc.engine_defaults === true,
    show_reasoning: rc.show_reasoning !== false,
    stream_timeout: Math.trunc(Math.min(3600, Math.max(30, num(rc.stream_timeout, 600)))),
    unload_on_generate: rc.unload_on_generate !== false,
    unload_endpoint: String(rc.unload_endpoint || "").slice(0, 500),
    auto_unload: rc.auto_unload === true,
    auto_unload_delay: Math.trunc(Math.min(86400, Math.max(0, num(rc.auto_unload_delay, 300)))),
    backend: rc.backend === "comfy" ? "comfy" : "api",
    comfy_encoder: String(rc.comfy_encoder || "").slice(0, 200),
    api_base: String(rc.api_base || "http://127.0.0.1:1234/v1").slice(0, 300),
    api_key: String(rc.api_key || "").slice(0, 500),
    api_model: String(rc.api_model || "").slice(0, 200) };
}
function normalizeAssistStyleDefs(rows) {
  const out = [], seen = new Set();
  for (const style of (Array.isArray(rows) ? rows : [])) {
    if (!style || typeof style !== "object" || !String(style.name || "").trim()) continue;
    let sid = String(style.id || "").slice(0, 80) || "style" + (out.length + 1);
    while (seen.has(sid)) sid += "_2";
    seen.add(sid);
    const instructions = Array.isArray(style.instructions) ? style.instructions : String(style.instructions || "").split("\n");
    out.push({ id: sid, name: String(style.name).trim().slice(0, 100), description: String(style.description || "").slice(0, 500),
      instructions: instructions.map((x) => String(x).trim()).filter(Boolean).slice(0, 80).map((x) => x.slice(0, 2000)),
      priority: Math.trunc(Math.min(100, Math.max(0, num(style.priority, 50)))), enabled: style.enabled === true,
      category: String(style.category || "Custom").slice(0, 80), icon: String(style.icon || "sparkles").slice(0, 30),
      tone: String(style.tone || "violet").slice(0, 30), custom: style.custom === true });
    if (out.length >= 100) break;
  }
  return out;
}
export function normalizeAssistant(a) {
  a = a && typeof a === "object" ? a : {};
  const chats = [];
  for (const c of (Array.isArray(a.chats) ? a.chats : [])) {
    if (!c || typeof c !== "object") continue;
    const msgs = [];
    for (const m of (Array.isArray(c.msgs) ? c.msgs : [])) {
      if (m && typeof m === "object" && (m.role === "user" || m.role === "assistant")) {
        const msg = { role: m.role, text: String(m.text || "").slice(0, 120000) };
        if (m.reasoning) msg.reasoning = String(m.reasoning).slice(0, 200000);
        if (m.stats && typeof m.stats === "object") msg.stats = {
          prompt: Math.trunc(Math.min(1000000000, Math.max(0, num(m.stats.prompt, 0)))),
          completion: Math.trunc(Math.min(1000000000, Math.max(0, num(m.stats.completion, 0)))),
          tps: roundHalf(Math.min(10000000, Math.max(0, num(m.stats.tps, 0))), 2),
          elapsed: roundHalf(Math.min(10000000, Math.max(0, num(m.stats.elapsed, 0))), 2),
          finish: String(m.stats.finish || "").slice(0, 30) };
        msgs.push(msg);
      }
    }
    if (msgs.length || String(c.id || "") === String(a.active || "")) chats.push({ id: String(c.id || "").slice(0, 40) || "c1", title: String(c.title || "").slice(0, 120),
      created: Math.max(0, Math.trunc(num(c.created, 0))), msgs: msgs.slice(0, MAX_ASSIST_MSGS) });
    if (chats.length >= MAX_ASSIST_CHATS) break;
  }
  const seen = new Set(), uniq = [];
  for (const c of chats) {
    let cid = c.id, n = 2;
    while (seen.has(cid)) { cid = c.id + "_" + n; n++; }
    seen.add(cid); c.id = cid; uniq.push(c);
  }
  let active = String(a.active || "").slice(0, 40);
  if (active && !seen.has(active)) active = "";
  const presets = [];
  for (const pr of (Array.isArray(a.presets) ? a.presets : [])) {
    if (!pr || typeof pr !== "object" || !String(pr.name || "").trim()) continue;
    presets.push({ id: String(pr.id || "").slice(0, 40) || "p" + (presets.length + 1),
      name: String(pr.name || "").trim().slice(0, 80),
      cfg: normalizeAssistCfg(pr.cfg) });
    if (presets.length >= MAX_ASSIST_PRESETS) break;
  }
  const pseen = new Set(), puniq = [];
  for (const pr of presets) {
    let pid = pr.id, n = 2;
    while (pseen.has(pid)) { pid = pr.id + "_" + n; n++; }
    pseen.add(pid); pr.id = pid; puniq.push(pr);
  }
  let preset = String(a.preset || "").slice(0, 40);
  if (preset && !pseen.has(preset) && !ASSIST_BUILTIN_PRESETS.has(preset)) preset = "";
  const styleDeleted = Array.isArray(a.style_deleted) ? [...new Set(a.style_deleted.filter((x) => String(x).trim()).map((x) => String(x).slice(0, 80)))].slice(0, 56) : [];
  return { chats: uniq, active, presets: puniq, preset, style_defs: normalizeAssistStyleDefs(a.style_defs), style_deleted: styleDeleted, cfg: normalizeAssistCfg(a.cfg) };
}

export function snapFrames(n, mode = "nearest") {
  n = Number(n);
  let k = (n - 5) / 17;
  k = mode === "down" ? Math.floor(k) : mode === "up" ? Math.ceil(k) : Math.floor(k + 0.5);
  k = Math.max(Math.floor((MIN_FRAMES - 5) / 17), Math.min(Math.floor((MAX_FRAMES - 5) / 17), k | 0));
  return 17 * k + 5;
}
export const latentT = (f) => (f <= 5 ? 2 : Math.floor((f - 5) / 17) * 5 + 2);
export const audioLen = (f) => Math.round(f / FPS * AUDIO_LATENT_FPS);
export const overlapFrames = (o) => 17 * (o | 0) + 5;
export const MAX_OVERLAP_BLOCKS = 8;
export const LF_NATIVE_FIVE = -4;
export const FIVE_FRAME_ANCHOR = -3;
// UI visibility only. Retain the Python backend, timeline math and serialized fields.
export const SHOW_PI_EXPERIMENTS = false;
export const MAX_GAP = 24 * 600;   // mirror of h3s_core.MAX_GAP
export const AUDIO_CONTEXT_MAX = 4.0;
/** Requested overlap blocks of a segment: own override or the global setting. */
export function wantedOverlap(project, index) {
  const s = project.settings, seg = project.segments[index];
  let o = seg.overlap_blocks ?? -1;
  if (o === LF_NATIVE_FIVE || o === FIVE_FRAME_ANCHOR || o === -2) return 0; // explicit five-frame case is handled by plan
  if (o < 0) o = s.overlap_blocks | 0;
  return Math.max(0, Math.min(MAX_OVERLAP_BLOCKS, o | 0));
}
export const snap32 = (x) => Math.max(CANVAS_MULTIPLE, Math.floor(Number(x) / CANVAS_MULTIPLE + 0.5) * CANVAS_MULTIPLE);

export const RATIO_RANGE = [0.25, 4.0];   // v6m: 1:4 .. 4:1
export const KF_FITS = ["crop", "pad", "stretch", "legacy"];
export const KF_PADS = ["blur", "black"];
/** v6m «Своё соотношение»: '2.39:1' / '5:4' / '16x9' / '16/9' / '1.85' -> W/H; null when not a ratio in 1:4..4:1 (mirror of parse_ratio). */
export function parseRatio(v) {
  let r;
  if (typeof v === "boolean") return null;
  if (typeof v === "number") r = v;
  else {
    const m = /^\s*(\d+(?:[.,]\d+)?)\s*(?:[:x×/]\s*(\d+(?:[.,]\d+)?))?\s*$/.exec(String(v ?? ""));
    if (!m) return null;
    const a = Number(m[1].replace(",", ".")), b = Number((m[2] || "1").replace(",", "."));
    if (!(b > 0)) return null;
    r = a / b;
  }
  return Number.isFinite(r) && r >= RATIO_RANGE[0] - 1e-9 && r <= RATIO_RANGE[1] + 1e-9 ? r : null;
}
export function aspectRatio(s) {
  if (s.res_mode === "ratio") return parseRatio(s.ratio) || 16 / 9;
  if (s.aspect === "image") return parseRatio(num(s.image_ratio, 0)) || 16 / 9;
  const a = ASPECTS[s.aspect] || [16, 9];
  return a[0] / a[1];
}
/** v6m «Вписать кадр»: [fit, pad] of the FLF frames (mirror of kf_fit). */
export function kfFit(project) {
  const st = project.settings || {}, fit = KF_FITS.includes(st.kf_fit) ? st.kf_fit : "crop";
  return [fit, fit === "pad" ? (KF_PADS.includes(st.kf_pad) ? st.kf_pad : "blur") : ""];
}
export function kfFitKey(project) {
  const [fit, pad] = kfFit(project);
  return fit === "legacy" ? [] : [["fit", fit, ...(pad ? [pad] : [])]];
}

// Conservative spatial tile suggestion. Never change duration or silently resize.
export function suggestVedaCanvas(s) {
  const [w,h]=resolution(s), area=w*h, ratio=w/h;
  const two=s.final_mode==="refine", scale=Number(s.draft_scale)||.5;
  const scales=two?DRAFT_SCALES:[scale];
  let best=null, score=Infinity;
  for(let x=256;x<=2048;x+=256)for(let y=256;y<=2048;y+=256){
    if(x*y>area*1.35 || x*y<area*.65 || Math.abs((x/y)/ratio-1)>.15)continue;
    for(const k of scales){
      const [dw,dh]=workResolution({...s,res_mode:"custom",width:x,height:y,draft_scale:k},"draft");
      if(two && (dw%256 || dh%256))continue;
      const n=Math.abs(Math.log(x*y/area))+3*Math.abs(Math.log((x/y)/ratio))+(two ? .3*Math.abs(k-scale):0);
      if(n<score){score=n;best={width:x,height:y,draft_scale:k,draftWidth:dw,draftHeight:dh};}
    }
  }
  return best;
}

export function resolution(s) {
  if (s.res_mode === "custom") return [snap32(s.width ?? 960), snap32(s.height ?? 544)];
  const a = s.res_mode === "ratio" || s.aspect === "image" ? [aspectRatio(s), 1] : ASPECTS[s.aspect] || [16, 9];
  const mp = Math.max(0.05, Math.min(4.0, Number(s.megapixels ?? 0.5)));
  const px = mp * 1024 * 1024;
  const w = Math.sqrt(px * a[0] / a[1]);
  const h = w * a[1] / a[0];
  return [snap32(w), snap32(h)];
}

const num = (v, d) => { const f = typeof v === "boolean" || v === null || v === "" || v === undefined ? NaN : Number(v); return Number.isFinite(f) ? f : d; };

function merge(defaults, value) {
  const out = clone(defaults);
  if (value && typeof value === "object" && !Array.isArray(value)) for (const k of Object.keys(value)) out[k] = clone(value[k]);
  return out;
}

// ------------------------------------------------------------------ model & LoRA presets (mirror of h3s_core.py)
export const PRESET_DTYPES = ["default", "fp8_e4m3fn", "fp8_e4m3fn_fast", "fp8_e5m2"];
export const MAX_PRESET_LORAS = 16, MAX_PRESETS = 64;
export const presetId = (x) => (typeof x === "string" ? x : "").replace(/[^A-Za-z0-9_-]/g, "").slice(0, 40);
const r3 = (x) => Math.floor(x * 1000 + 0.5) / 1000;
/** Clean model preset (null = not one): base "unet" | "checkpoint", model, dtype, clip, vae, audio_vae, loras [{file, on, sm, sc}]. */
export function normalizePreset(p, pid) {
  if (!p || typeof p !== "object" || Array.isArray(p)) return null;
  pid = presetId(pid !== undefined && pid !== null ? pid : p.id);
  if (!pid) return null;
  const sv = (k) => (typeof p[k] === "string" ? p[k].slice(0, 300) : "");
  const loras = [];
  for (const l of (Array.isArray(p.loras) ? p.loras : []).slice(0, MAX_PRESET_LORAS)) {
    if (!l || typeof l !== "object" || Array.isArray(l) || typeof l.file !== "string" || !l.file) continue;
    const sm = r3(Math.max(-10, Math.min(10, num(l.sm, 1.0)))), sc = r3(Math.max(-10, Math.min(10, num(l.sc, sm))));
    const sm2 = num(l.sm2, null);
    const second = {};
    if (sm2 !== null) {
      second.sm2 = r3(Math.max(-10, Math.min(10, sm2)));
      second.sc2 = r3(Math.max(-10, Math.min(10, num(l.sc2, sm === sc ? second.sm2 : sc))));
    }
    loras.push({ file: l.file.slice(0, 300), on: l.on !== false, sm, sc, ...second, auto_trigger: l.auto_trigger === true, trigger_words: String(l.trigger_words || "").slice(0, 1000) });
  }
  const alpha = r3(Math.max(0, Math.min(0.25, num(p.kinetix_alpha, 0))));
  return { ...(alpha ? { kinetix_alpha: alpha } : {}), id: pid, name: (sv("name") || pid).slice(0, 80), base: p.base === "checkpoint" ? "checkpoint" : "unet", model: sv("model"),
    dtype: PRESET_DTYPES.includes(p.dtype) ? p.dtype : "default", clip: sv("clip"), vae: sv("vae"), audio_vae: sv("audio_vae"), loras, note: sv("note").slice(0, 500),
    flf_model: sv("flf_model"), flf_dtype: PRESET_DTYPES.includes(p.flf_dtype) ? p.flf_dtype : "default" };   // v6m «Модель для FLF»
}
/** Effective preset of segment i (its own if it exists, else the project's); null = wired inputs. */
export function segmentPreset(project, i) {
  const pr = project.model_presets || {}, seg = project.segments[i], own = seg?.model_preset || "";
  const flf = !!seg && kfMode(project, seg) !== "t2v";
  const kp = flf ? project.settings?.kf_preset || "" : "";   // v6h: frames model
  const p = (own && pr[own]) || (kp && pr[kp]) || pr[project.settings?.model_preset || ""] || null;
  return flf && p ? flfView(p) : p;
}
export const isFl2va = (name) => /fl2va/i.test(String(name || ""));
/** v6m: a preset as a frame clip uses it (mirror of h3s_core.flf_view; the backend's fl2va auto-pick is not known here). */
export function flfView(p) {
  if (!p) return p;
  if (p.flf_model) return { ...p, base: "unet", model: p.flf_model, dtype: p.flf_dtype || "default" };
  return p;
}
/** The preset a clip kind uses in the UI: "ref" — the project's; "flf" — the frames preset, else the project's. */
export function kindPreset(project, kind) {
  const pr = project.model_presets || {}, st = project.settings || {};
  if (kind === "flf") { const k = pr[st.kf_preset || ""]; return k || pr[st.model_preset || ""] || null; }
  return pr[st.model_preset || ""] || null;
}
/** «Улучшить звук» parameters (mirror of h3s_core.normalize_ar). */
export function normalizeAr(a) {
  const r3 = (x) => Math.round(x * 1000) / 1000;
  return { steps: Math.max(1, Math.min(50, Math.trunc(num(a.steps, 6)))), denoise: r3(Math.max(0.05, Math.min(1, num(a.denoise, 0.45)))), video_denoise: r3(Math.max(0, Math.min(1, num(a.video_denoise, 0)))) };
}
/** v6k «Рефайн лица» parameters (mirror of h3s_core.normalize_fr): null without a picked face. */
export function normalizeFr(f) {
  if (!f || typeof f !== "object") return null;
  const b = f.face && Array.isArray(f.face.box) && f.face.box.length === 4 ? f.face.box.map((x) => Math.round(Math.max(0, Math.min(1, num(x, 0))) * 1e4) / 1e4) : null;
  if (!b || b[2] <= 0 || b[3] <= 0) return null;
  const r = (x, d) => Math.round(x * 10 ** d) / 10 ** d;
  return { face: { frame: Math.max(0, Math.trunc(num(f.face.frame, 0))), box: b },
    steps: Math.max(2, Math.min(4, Math.round(num(f.steps, 3)))), denoise: r(Math.max(0.05, Math.min(0.2, num(f.denoise, 0.1))), 3),
    feather: Math.max(2, Math.min(48, Math.round(num(f.feather, 6)))), crop: r(Math.max(1.5, Math.min(4, num(f.crop, 2.5))), 2),
    colour: r(Math.max(0, Math.min(1, num(f.colour, 1))), 2), auto: f.auto !== false };
}
// ---- v6h «Кадры»: image-to-video / first+last frame (mirror of h3s_core.normalize_kf / kf_assets / kf_mode)
export const KF_MODES = ["t2v", "i2v", "flf"];
export function normalizeKf(kf) {
  if (!kf || typeof kf !== "object") return null;
  const id = (x) => (x == null ? "" : String(x).slice(0, 80));
  const mode = kf.mode === "ref" || kf.mode === "flf" ? kf.mode : kf.on ? "flf" : "ref";   // v6i: REF | FLF (v6h stored only `on`)
  const out = { mode, on: mode === "flf", first: id(kf.first), last: id(kf.last) };
  return out.on || out.first || out.last ? out : null;
}
/** [first, last] picture assets of a clip in frames mode (null when unset / off / footage). */
export function kfAssets(project, seg) {
  const kf = seg?.kf;
  const on = kf && (kf.mode === "ref" || kf.mode === "flf" ? kf.mode === "flf" : !!kf.on);   // v6i REF | FLF (v6h: on)
  if (!on || seg.source) return [null, null];   // footage / vid2vid clips keep their own path
  const pick = (aid) => (aid ? project.assets.find((a) => a.id === aid && CATEGORY_ORDER.includes(a.category)) || null : null);
  return [pick(kf.first), pick(kf.last)];
}
/** The mode picks itself: first+last (or last only) = "flf", first only = "i2v", none = "t2v". */
export function kfMode(project, seg) {
  const [f, l] = kfAssets(project, seg);
  return l ? "flf" : f ? "i2v" : "t2v";
}
/** How a clip is generated (mirror of h3s_core.gen_mode; the take records it as result.gen): null = footage as is. */
export function genMode(project, seg) {
  if (!seg) return null;
  if (seg.source) return seg.source.swap ? "swap" : isFootage(seg) ? null : "v2v";
  const [f, l] = kfAssets(project, seg);
  if (f || l) return f && l ? "flf" : l ? "l2v" : "i2v";
  return orderedRefs(project, seg).length || videoRefs(project, seg).length || audioRefs(project, seg).length || cardKey(project, seg).length ? "ref" : "t2v";
}
/** What of a preset decides a clip's result (mirror of h3s_core.preset_fingerprint, separators without spaces). */
function refineLoraKey(p) {
  const rows = p?.loras || [];
  if (!rows.some(l => l.on && l.sm2 != null && (l.sm2 !== l.sm || l.sc2 !== l.sc))) return [];
  const active = rows.filter(l => l.on && ((l.sm2 ?? l.sm) || (l.sc2 ?? l.sc)))
    .map(l => [l.file, l.sm2 ?? l.sm, l.sc2 ?? l.sc, l.auto_trigger ? l.trigger_words || "" : ""]);
  return active.length ? active : [["off"]];
}
export function presetFingerprint(p, includeRefine = true) {
  if (!p) return "";
  const key = [p.base, p.model, p.dtype, p.clip, p.loras.filter((l) => l.on && (l.sm || l.sc)).map((l) => [l.file, l.sm, l.sc])];
  if (p.kinetix_alpha) key.push(["kinetix_v11", p.kinetix_alpha]);
  const pass2 = includeRefine ? refineLoraKey(p) : [];
  if (pass2.length) key.push(["refine_loras", pass2]);
  return JSON.stringify(key);
}

/** (file, subfolder) of an asset as the cache keys know it (mirror of h3s_core.asset_kf): a moved asset keeps the old pair. */
export function normalizePin(v) {
  if (!v || typeof v !== "object" || typeof v.sig !== "string" || typeof v.at !== "string" || typeof v.key !== "string" || !/^[0-9a-f]{8,64}$/i.test(v.key)) return null;
  const out = { take: String(v.take || ""), key: v.key, kind: RUN_KINDS.includes(v.kind) ? v.kind : "", sig: v.sig, at: v.at, bat: typeof v.bat === "string" ? v.bat : "" };
  if (typeof v.ukey === "string" && /^[0-9a-f]{8,64}$/i.test(v.ukey)) out.ukey = v.ukey;
  return out;
}
export const assetKf = (a) => (Array.isArray(a?.kf) && a.kf.length === 2 && a.kf.every((x) => typeof x === "string") ? a.kf : [a?.file, a?.subfolder]);

export function normalizeFilmGrain(value){
  if(!value||typeof value!=="object"||value.enabled!==true)return null;
  const n=(k,d,lo,hi)=>{const x=value[k]==null?d:Number(value[k]);return Math.max(lo,Math.min(hi,Number.isFinite(x)?x:d));};
  const r=x=>Math.round(x*1000)/1000,amount=r(n("amount",6,0,100));
  if(!amount)return null;
  return {enabled:true,amount,grain_size:r(n("grain_size",1,.25,4)),roughness:r(n("roughness",.25,0,1)),
    tone_weighted:value.tone_weighted!==false,temporal_mode:value.temporal_mode==="fixed"?"fixed":"changing",
    seed:Math.trunc(n("seed",2026100701,0,2147483647)),grain_scale_mode:value.grain_scale_mode==="resolution"?"resolution":"pixels"};
}

export function normalizeProject(p) {
  if (typeof p === "string") { try { p = p.trim() ? JSON.parse(p) : {}; } catch (e) { p = {}; } }
  if (!p || typeof p !== "object" || Array.isArray(p)) p = {};
  const out = {
    version: SCHEMA_VERSION,
    id: String(p.id || "").replace(/[^A-Za-z0-9_-]/g, "") || "project",
    name: String(p.name || T("H3 проект")),
    settings: merge(DEFAULT_SETTINGS, p.settings),
    assets: [],
    segments: [],
    audio: merge(DEFAULT_AUDIO, p.audio),
    markers: [],
    end: Math.max(0, Math.trunc(num(p.end, 0))),
    end_mode: p.end_mode === "auto" ? "auto" : "fixed",
    run: { upto: -1, only: -1, kind: "", region: "" },
    regions: [],
    stats: p.stats && typeof p.stats === "object" && !Array.isArray(p.stats) ? clone(p.stats) : null,
    result: p.result && typeof p.result === "object" && !Array.isArray(p.result) ? clone(p.result) : null,
    assistant: normalizeAssistant(p.assistant),
  };
  if (out.end_mode === "auto") out.end = 0;
  if(p.story_bible&&typeof p.story_bible==="object"&&!Array.isArray(p.story_bible)){
    const b=p.story_bible;
    out.story_bible={text:typeof b.text==="string"?b.text.slice(0,8000):"",states:Object.fromEntries(Object.entries(b.states&&typeof b.states==="object"&&!Array.isArray(b.states)?b.states:{}).slice(0,120).filter(([k,v])=>/^[A-Za-z0-9_-]{1,100}$/.test(k)&&!["__proto__","constructor","prototype"].includes(k)&&typeof v==="string").map(([k,v])=>[k,v.slice(0,2000)]))};
  }
  out.cards = normalizeCardSnaps(p.cards);
  out.model_presets = {};
  if (p.model_presets && typeof p.model_presets === "object" && !Array.isArray(p.model_presets))
    for (const [k, v] of Object.entries(p.model_presets).slice(0, MAX_PRESETS)) { const q = normalizePreset(v, k); if (q) out.model_presets[q.id] = q; }
  out.settings.model_preset = presetId(out.settings.model_preset);
  out.settings.kf_preset = presetId(out.settings.kf_preset);
  { const st = out.settings;   // v6m: size modes, «Своё соотношение», «Как у изображения», «Вписать кадр»
    st.res_mode = ["mp", "custom", "ratio"].includes(st.res_mode) ? st.res_mode : "mp";
    st.aspect = ASPECTS[st.aspect] || st.aspect === "image" ? st.aspect : "16:9";
    st.ratio = String(st.ratio || "").slice(0, 20);
    const ir = parseRatio(num(st.image_ratio, 0)); st.image_ratio = ir ? Math.round(ir * 1e5) / 1e5 : 0;
    st.kf_fit = KF_FITS.includes(st.kf_fit) ? st.kf_fit : "crop";
    st.kf_pad = KF_PADS.includes(st.kf_pad) ? st.kf_pad : "blur"; }
  { const st = out.settings;
    delete st.resume_only; // discard retired setting on load
    for(const retired of Object.keys(st))if(retired.startsWith("geiru_"))delete st[retired];
    st.quality = st.quality === "draft" ? "draft" : "final";
    st.final_mode = ["full", "refine", "luna"].includes(st.final_mode) ? st.final_mode : "full";
    // Migrate old projects; keep Python/JS cache identity in sync.
    st.ultraframe_mode = st.final_mode==="refine" && ["2+1","3+1"].includes(st.ultraframe_mode) ? "3+1" : "";
    st.piflow_steps = st.final_mode === "full" && [2, 4].includes(Math.trunc(num(st.piflow_steps, 0))) ? Math.trunc(num(st.piflow_steps, 0)) : 0;
    st.piflow_reencode_overlap = st.piflow_reencode_overlap === true;
    st.context_carry = ["both", "latent", "keyframe"].includes(st.context_carry) ? st.context_carry : "both";
    st.ld_context=["native","shifted"].includes(st.ld_context)?st.ld_context:"off";
    st.ld_audio_frames=Math.max(0,Math.min(192,Math.trunc(num(st.ld_audio_frames,96))));
    st.ld_shift_blocks=Math.max(1,Math.min(4,Math.trunc(num(st.ld_shift_blocks,1))));
    st.ld_anchor_strength=Math.max(0,Math.min(1,num(st.ld_anchor_strength,0)));
    st.ld_refine_independent=st.ld_refine_independent===true;
    st.latent_norm = ["off", "mean", "mean_std", "full_mean_std", "channel"].includes(st.latent_norm) ? st.latent_norm : "off";
    st.pi_masked_hold = st.pi_masked_hold === true;
    st.pi_hold_denoise = piHoldDenoise(st);
    st.pi_dynamic_mask = st.pi_dynamic_mask === true;
    st.pi_context_prepare = ["taper_noise","color_anchor","history_anchor","history_first","freq_anchor_h25","freq_anchor_h50","freq_anchor_midhigh","freq_anchor_midhigh_color","local_anchor_luma","local_anchor_chroma","local_anchor_hotspot","local_anchor_protect","wangp_history_window"].includes(st.pi_context_prepare) ? st.pi_context_prepare : "off";
    st.pi_audio_guide_only = st.pi_audio_guide_only === true;
    st.pi_nondwd = st.pi_nondwd === true;
    st.pi_scene_ref = st.pi_scene_ref === true && [2,4].includes(st.piflow_steps);
    if(st.pi_scene_ref)st.continuity_ref=false;
    const mt = num(st.piflow_max_t, 0), fs = num(st.piflow_final_scale, 0);
    st.piflow_max_t = mt > 0 && mt <= 1 ? mt : 0;
    st.piflow_final_scale = fs >= 0.01 && fs <= 10 ? fs : 0;
  st.piflow_lora2 = String(st.piflow_lora2 || "").trim().slice(0, 200);
    st.piflow_lora4 = String(st.piflow_lora4 || "").trim().slice(0, 200);
    // one-off: the former single field became the binding of the step count it was picked for
    const legacyLora = String(st.piflow_lora || "").trim().slice(0, 200);
    if (legacyLora) {
      const lkey = Math.trunc(num(st.piflow_steps, 0)) === 4 ? "piflow_lora4" : "piflow_lora2";
      if (!st[lkey]) st[lkey] = legacyLora;
    }
    delete st.piflow_lora;
    st.lowhigh_low_steps = Math.max(0, Math.min(199, Math.trunc(num(st.lowhigh_low_steps, 0))));
    st.lowhigh_scale = Math.round(Math.max(0.25, Math.min(1, num(st.lowhigh_scale, 0.60))) * 1000) / 1000;
    st.lowhigh_denoise = Math.round(Math.max(0.10, Math.min(1, num(st.lowhigh_denoise, 0.65))) * 1000) / 1000;
    st.high_sigma_schedule = st.high_sigma_schedule === "karras7" ? "karras7" : "default";
    st.high_mode=["clean","tiled"].includes(st.high_mode)?st.high_mode:"split";
    for(const [key,d] of [["tile_width",896],["tile_height",704]])st[key]=Math.max(256,Math.min(8192,Math.floor(num(st[key],d)/32)*32));
    for(const [key,dim,d] of [["tile_overlap_x","tile_width",256],["tile_overlap_y","tile_height",320]])st[key]=Math.max(32,Math.min(4096,st[dim]-32,Math.floor(num(st[key],d)/32)*32));
    st.unload_text_encoder=st.unload_text_encoder===true;
    st.motion_drop=false;
    for(const k of ["motion_masked_hold","chain_tiled"])st[k]=st[k]===true;
    st.motion_decode_context=Math.max(0,Math.min(2,Math.trunc(num(st.motion_decode_context,0))));
    st.motion_tile_vram=[16,24,32].includes(Math.trunc(num(st.motion_tile_vram,0)))?Math.trunc(num(st.motion_tile_vram,0)):0;
    st.motion_sparse_after=Math.max(0,Math.min(120,Math.trunc(num(st.motion_sparse_after,0))));
    st.motion_disk_decode=st.motion_disk_decode===true;
    st.continuation_method = ["protected", "overlap", "h3studio", "lf_protected", "lf_guide", "lf_av_tail", "lf_audio_tail", "lf_pi_protected", "lf_pi_guide"].includes(st.continuation_method) ? st.continuation_method : "h3studio";
    if (["protected", "h3studio", "lf_protected", "lf_guide", "lf_av_tail", "lf_audio_tail", "lf_pi_protected", "lf_pi_guide"].includes(st.continuation_method)) st.lock_overlap = true;
    if (["lf_protected","lf_guide","lf_av_tail","lf_audio_tail","lf_pi_protected","lf_pi_guide"].includes(st.continuation_method)) st.context_carry="latent";
    st.codecopsd_enabled=st.codecopsd_enabled===true;
    st.codecopsd_veda_experiment=st.codecopsd_veda_experiment===true;
    {const drop=Math.trunc(num(st.codecopsd_drop,66));st.codecopsd_drop=[50,66,70].includes(drop)?drop:66;}
    st.scene_palette_anchor=st.scene_palette_anchor!==false;
    st.scene_palette_strength=roundHalf(Math.max(0,Math.min(1,num(st.scene_palette_strength,1))),2);
    st.segmented_palette_anchor=st.segmented_palette_anchor!==false;
    st.segmented_palette_strength=roundHalf(Math.max(0,Math.min(1,num(st.segmented_palette_strength,.5))),2);
    st.segmented_refine=st.segmented_refine===true;
    st.segmented_draft_mp=roundHalf(Math.max(.05,Math.min(4,num(st.segmented_draft_mp,.25))),2);
    for(const [k,options,d] of [["segmented_window_sec",[2,3,5],5],["segmented_overlap_frames",[5,22],5],["segmented_vram_gb",[8,12,16,24,32,48],16],["segmented_vae_overlap",[4,8,16],8]]) {
      const v=Math.trunc(num(st[k],d));st[k]=options.includes(v)?v:d;
    }
    st.segmented_tone_strength=roundHalf(Math.max(0,Math.min(1,num(st.segmented_tone_strength,.25))),2);
    st.segmented_vae_tiled=st.segmented_vae_tiled===true;
    const ds = num(st.draft_scale, 0.5); st.draft_scale = DRAFT_SCALES.reduce((b, x) => (Math.abs(x - ds) < Math.abs(b - ds) ? x : b), DRAFT_SCALES[0]);
    st.draft_steps = Math.max(0, Math.min(200, Math.trunc(num(st.draft_steps, 0))));
    st.refine_steps = Math.max(0, Math.min(200, Math.trunc(num(st.refine_steps, 0))));
    st.refine_seed = Math.max(-1, Math.min(Number.MAX_SAFE_INTEGER, Math.trunc(num(st.refine_seed, -1))));
    st.refine_sigma = Math.round(Math.max(REFINE_SIGMA_RANGE[0], Math.min(REFINE_SIGMA_RANGE[1], num(st.refine_sigma, 0.4))) * 100) / 100;
    st.refine_schedule_mode = st.refine_schedule_mode === "basic" ? "basic" : "sigma";
    st.refine_denoise = roundHalf(Math.max(0.10, Math.min(1.0, num(st.refine_denoise, 0.30))), 3);
    st.refine_identity_images = st.refine_identity_images === true;
    st.self_anchor_voice = st.self_anchor_voice === true;
    st.upscale_method = UPSCALE_METHODS.includes(st.upscale_method) ? st.upscale_method : "learned";
    const oldRev = num(p.settings && typeof p.settings === "object" ? p.settings.upscale_rev : 0, 0);   // as stored (the merged defaults already say 5)
    st.upscale_rev = UPSCALE_REV;
    st.seg_upscale = normalizeUpscale(st.seg_upscale) || normalizeUpscale({ method: "latent", scale: 2 });
    { const cs = num(st.upscale_chunk_sec, 5.0); st.upscale_chunk_sec = cs <= 0 ? 0 : roundHalf(Math.min(UPSCALE_CHUNK_SEC_RANGE[1], Math.max(UPSCALE_CHUNK_SEC_RANGE[0], cs)), 1);
      st.upscale_chunk_overlap = Math.trunc(Math.min(UPSCALE_CHUNK_OVERLAP_RANGE[1], Math.max(UPSCALE_CHUNK_OVERLAP_RANGE[0], num(st.upscale_chunk_overlap, 1)))); }
    normalizeUpscaleProfiles(st);
    st.upscale_gen = normalizeUpscaleGen(st.upscale_gen);
    st.upscale_model = String(st.upscale_model || "").slice(0, 300);
    st.accel = normalizeAccel(st.accel);
    st.memsave = normalizeMemsave(st.memsave);
    if (oldRev < 4) {   // rev 4: tiles default σ 0.35 -> 0.60; a profile still at the old default follows (picked values stay)
      const tp = st.upscale_profiles.tiles;
      if (Math.abs(tp.sigma - SEG_UPSCALE_SIGMA_OLD_TILES) < 1e-6) { tp.sigma = SEG_UPSCALE_SIGMA.tiles; st.seg_upscale = profileUpscale(st, st.seg_upscale.method); }
    }
    for (const k of ["draft", "refine"]) {
      st[k + "_sampler"] = String(st[k + "_sampler"] || "").slice(0, 64);
      st[k + "_scheduler"] = String(st[k + "_scheduler"] || "").slice(0, 64);
      st[k + "_cfg"] = Math.round(Math.max(0, Math.min(30, num(st[k + "_cfg"], 0))) * 100) / 100;
    }
    for (const k of ["sigmas", "draft_sigmas", "refine_sigmas"]) st[k] = String(st[k] || "").slice(0, SIGMAS_TEXT_MAX);
    st.settings_scope = st.settings_scope === "global" ? "global" : "project"; st.accel=resolveAutoProfile(st); }   // older "vae" / "latent" (nearest-exact) → "learned"
  { const u = Math.trunc(num(p.run?.upto, -1)); out.run.upto = u; out.run.only = Math.trunc(num(p.run?.only, -1)); out.run.kind = RUN_KINDS.includes(p.run?.kind) ? p.run.kind : "";
    if (["generate", "colour", "assemble", "full"].includes(p.run?.operation)) out.run.operation = p.run.operation;
    if (p.run?.operation === "full" && p.run?.export_full === true) out.run.export_full = true;
    if(["colour","assemble","full"].includes(p.run?.operation)){const gr=normalizeFilmGrain(p.run?.export_film_grain);if(gr)out.run.export_film_grain=gr;}
    if (["colour", "assemble", "full"].includes(p.run?.operation) && typeof p.run?.export_colour === "boolean") out.run.export_colour = p.run.export_colour;
    if (["colour", "assemble", "full"].includes(p.run?.operation) && typeof p.run?.export_stream === "boolean") out.run.export_stream = p.run.export_stream;
    if (["colour", "assemble", "full"].includes(p.run?.operation) && ["cpu", "nvenc"].includes(p.run?.export_encoder)) out.run.export_encoder = p.run.export_encoder;
    if (["colour", "assemble", "full"].includes(p.run?.operation) && typeof p.run?.export_concat === "boolean") out.run.export_concat = p.run.export_concat;
    if (["colour", "assemble", "full"].includes(p.run?.operation) && typeof p.run?.export_pipe === "boolean") out.run.export_pipe = p.run.export_pipe;
    out.run.region = typeof p.run?.region === "string" ? p.run.region : "";
    if (p.run?.audio && typeof p.run.audio === "object") out.run.audio = normalizeAr(p.run.audio);   // «Улучшить звук»
    { const rf = normalizeFr(p.run?.face); if (rf) out.run.face = rf; }   // v6k «Рефайн лица»
    (Array.isArray(p.regions) ? p.regions : []).forEach((r, i) => {
      if (!r || typeof r !== "object" || Array.isArray(r)) return;
      const rg = normalizeRegion(r, i); if (rg && out.regions.length < MAX_REGIONS) out.regions.push(rg);
    }); }
  (Array.isArray(p.markers) ? p.markers : []).forEach((m, i) => {
    if (!m || typeof m !== "object" || Array.isArray(m)) return;
    const src = {}; for (const k of Object.keys(DEFAULT_MARKER)) if (k in m) src[k] = m[k];
    const mk = merge(DEFAULT_MARKER, src);
    mk.id = String(mk.id || `m${i + 1}`);
    mk.frame = Math.max(0, Math.trunc(num(mk.frame, 0)));
    mk.color = Math.max(0, Math.trunc(num(mk.color, 0)));
    mk.effect = MARKER_EFFECTS.includes(mk.effect) ? mk.effect : "note";
    for (const k of ["label", "text", "asset"]) mk[k] = String(mk[k] || "");
    out.markers.push(mk);
  });
  out.markers.sort((a, b) => a.frame - b.frame);
  for (const a of p.assets || []) {
    if (!a || typeof a !== "object" || !a.id || !a.file) continue;
    const cat = ASSET_CATEGORIES.includes(a.category) ? a.category : "other";
    const asset = { id: String(a.id), name: String(a.name || a.file), file: String(a.file), subfolder: String(a.subfolder || ""), type: String(a.type || "input"), category: cat };
    if (cat === "audio") asset.duration = Math.max(0, num(a.duration, 0));
    // content signature (sha256 + the size:mtime first seen for it): the cache key of a copied/re-saved file stays
    if (Array.isArray(a.kf) && a.kf.length === 2 && a.kf.every((x) => typeof x === "string")) asset.kf = [a.kf[0].slice(0, 300), a.kf[1].slice(0, 300)];
    if (a.fsig && typeof a.fsig === "object" && typeof a.fsig.sha === "string" && typeof a.fsig.sig === "string") {
      asset.fsig = { sha: a.fsig.sha.slice(0, 64), sig: a.fsig.sig.slice(0, 64) };
    }
    // asset editor: the original file and the ops of the processed derivative now in file/subfolder
    if (a.orig && typeof a.orig === "object" && a.orig.filename && a.edit && typeof a.edit === "object" && !Array.isArray(a.edit)) {
      asset.orig = { filename: String(a.orig.filename), subfolder: String(a.orig.subfolder || ""), type: String(a.orig.type || "input") };
      asset.edit = clone(a.edit);
    }
    if (cat === "video") {
      asset.duration = Math.max(0, num(a.duration, 0));
      for (const k of ["frames", "width", "height"]) asset[k] = Math.max(0, Math.trunc(num(a[k], 0)));
      asset.has_audio = !!a.has_audio;
      asset.poster = a.poster && typeof a.poster === "object" && a.poster.filename ? clone(a.poster) : null;
      asset.strip = a.strip && typeof a.strip === "object" && a.strip.filename ? clone(a.strip) : null;
      asset.strip_n = asset.strip ? Math.max(0, Math.trunc(Number(a.strip_n)) || 0) : 0;
      asset.frozen = String(a.frozen || "");
    }
    const mem=a.memory;
    if(CATEGORY_ORDER.includes(cat)&&mem&&["identity","wardrobe","location","prop","style"].includes(mem.role))
      asset.memory={role:mem.role,note:String(mem.note||"").slice(0,400),segment:String(mem.segment||"").slice(0,100),key:String(mem.key||"").slice(0,200),time:Math.max(0,Math.min(120,num(mem.time,0)))};
    out.assets.push(asset);
  }
  out.audio = normalizeAudio(p, out.assets);
  const videoIds = new Set(out.assets.filter((a) => a.category === "video").map((a) => a.id));
  out.control = normalizeControl(p.control, videoIds);
  (p.segments || []).forEach((s, i) => {
    if (!s || typeof s !== "object") return;
    const seg = merge(DEFAULT_SEGMENT, s);
    seg.id = String(seg.id || `s${i + 1}`);
    seg.frames = snapFrames(seg.frames || 124);
    seg.link = seg.link === "cut" ? "cut" : "extend";
    seg.gap = Math.max(0, Math.min(MAX_GAP, Math.round(Number(seg.gap) || 0)));
    { const o = seg.overlap_blocks == null ? NaN : Math.trunc(Number(seg.overlap_blocks)); seg.overlap_blocks = Number.isFinite(o) ? Math.max(LF_NATIVE_FIVE, Math.min(MAX_OVERLAP_BLOCKS, o)) : -1; }
    seg.color = Math.max(0, Math.trunc(Number(seg.color)) || 0);
    seg.refs = (seg.refs || []).map(String);
    seg.refs_manual_order = seg.refs_manual_order === true;
    seg.voice_bindings = normalizeVoiceBindings(seg.voice_bindings,seg.refs);
    seg.cards = normalizeCardRefs(seg.cards);
    const ov = {};
    for (const [k, v] of Object.entries(seg.overrides || {})) if (OVERRIDE_KEYS.includes(k) && v !== null && v !== "" && v !== undefined) ov[k] = v;
    seg.overrides = ov;
    seg.takes = (Array.isArray(seg.takes) ? seg.takes : []).filter((t) => t && typeof t === "object" && t.key).slice(-MAX_TAKES);
    if (seg.active_take !== null && seg.active_take !== undefined) seg.active_take = String(seg.active_take);
    seg.freeze = normalizeFreeze(seg.freeze);
    seg.source = normalizeSource(seg.source, videoIds);
    seg.upscale = normalizeUpscale(seg.upscale);
    seg.approved = !!seg.approved;
    seg.model_preset = presetId(seg.model_preset);
    seg.kf = normalizeKf(seg.kf);
    seg.ar = seg.ar && typeof seg.ar === "object" ? normalizeAr(seg.ar) : null;
    seg.pin = normalizePin(seg.pin);   // v6l hotfix: the chosen take is used as is
    seg.fr = normalizeFr(seg.fr);   // v6k: the active take is the face-refined copy (later runs keep it)
    if (seg.freeze) seg.frames = seg.freeze.frames;
    out.segments.push(seg);
  });
  { // legacy upscale multipliers -> megapixel targets with the same canvas (keys unchanged: upscaleKeyForm)
    const [rw, rh] = resolution(out.settings);
    for (const [m, pr] of Object.entries(out.settings.upscale_profiles)) {
      const mu = migrateUpscale(profileUpscale(out.settings, m), rw, rh);
      delete pr.mp; delete pr.scale; for (const k of ["mp", "scale"]) if (k in mu) pr[k] = mu[k];
    }
    out.settings.seg_upscale = profileUpscale(out.settings, out.settings.seg_upscale.method);
    for (const seg of out.segments) seg.upscale = migrateUpscale(seg.upscale, rw, rh);
  }
  if(out.settings.ultraframe_mode==="3+1"){
    Object.assign(out.settings,{steps:4,draft_steps:3,refine_steps:1,draft_scale:.5,
      upscale_model:out.settings.upscale_model || "h3_upscaler_lms_v0.1.safetensors",upscale_method:"learned",
      sampler:"euler",scheduler:"simple",cfg:1,denoise:1,shift_video:12,shift_audio:6,
      scene_palette_anchor:false,anchor:0,latent_norm:"off",ld_context:"off",
      ld_refine_independent:false,save_drafts:false,
      accel:normalizeAccel({attention:"kitchen",veda:false}),cache:true});
  }
  // v6m «Вписать кадр»: a project from before keeps the old fit of its frame clips (keys unchanged)
  if (!(p.settings && typeof p.settings === "object" && "kf_fit" in p.settings) && out.segments.some((sg) => kfMode(out, sg) !== "t2v")) out.settings.kf_fit = "legacy";
  try { migrateLegacyPins(out); dropStalePins(out); } catch (e) { /* never block loading a project */ }
  return out;
}

/** v6l hotfix: takes made before the windowed track / control keys (whole-clip geometry in the key) stay usable: a
 *  clip whose result matches its OLD sig is pinned to that take (the backend keeps using its cached latent). */
/** The sigs as versions before the windowed keys made them (tests, migration). */
export function legacySegmentSigs(project, kind = null) {
  const free = clone(project); free.segments.forEach((s) => { s.pin = null; });
  LEGACY_WIN = true; try { return segmentSigs(free, kind); } finally { LEGACY_WIN = false; }
}
export function migrateLegacyPins(project) {
  const segs = project.segments || [];
  if (!segs.some((s) => s.result?.sig && !s.pin && !s.freeze)) return 0;
  if (!(project.audio?.clips || []).length && !(project.control?.clips || []).length) return 0;
  const free = clone(project); free.segments.forEach((s) => { s.pin = null; });
  const now = {}, old = {};
  const sigsOf = (k) => { if (!now[k]) { now[k] = segmentSigs(project, k); LEGACY_WIN = true; try { old[k] = segmentSigs(free, k); } finally { LEGACY_WIN = false; } } };
  let n = 0;
  segs.forEach((s, i) => {
    if (!s.result?.sig || s.pin || s.freeze) return;
    const k = RUN_KINDS.includes(s.result.kind) ? s.result.kind : runKind(project.settings);
    sigsOf(k);
    if (now[k][i] === s.result.sig || old[k][i] !== s.result.sig) return;
    const t = (s.takes || []).find((x) => x.id === s.active_take && x.sig === s.result.sig) || { id: s.active_take || "", sig: s.result.sig, result: s.result };
    const pin = makePin(project, i, t, k);
    if (pin) { s.pin = pin; n++; delete now[k]; }   // the chain of the clips after it changed
  });
  return n;
}

function normalizeSource(src, videoIds) {
  if (!src || typeof src !== "object" || !videoIds.has(String(src.asset || ""))) return null;
  const out = { asset: String(src.asset), in: Math.max(0, Math.trunc(num(src.in, 0))), denoise: Math.min(1, Math.max(0, num(src.denoise, 0))) };
  if (src.swap) {
    Object.assign(out, { swap: true, keep_audio: src.keep_audio !== false, swap_lora: String(src.swap_lora || "minimax/minimax_h3_character_swap_v1.1_ref2va_fro.safetensors").slice(0, 256),
      swap_lora_strength: Math.round(Math.max(0.5, Math.min(1.5, num(src.swap_lora_strength, 1))) * 100) / 100 });
    const mask = src.swap_mask, rawBox = Array.isArray(mask?.box) && mask.box.length === 4 ? mask.box.map((v) => Math.round(Math.max(0, Math.min(1, num(v, 0))) * 1e4) / 1e4) : null;
    const box = rawBox && rawBox[2] > 0 && rawBox[3] > 0 && rawBox[0] + rawBox[2] <= 1.001 && rawBox[1] + rawBox[3] <= 1.001 ? rawBox : null;
    const point = Array.isArray(mask?.point) && mask.point.length === 2 ? mask.point :
      (box ? [box[0] + box[2] / 2, box[1] + box[3] / 2] : null);
    if (point) {
      const shots = (Array.isArray(mask.shots) ? mask.shots : []).slice(0, 200)
        .filter((x) => x && Array.isArray(x.point) && x.point.length === 2 && Number.isFinite(Number(x.frame)) && Number(x.frame) >= 1)
        .map((x) => {
          const p = x.point.map((v) => Math.round(Math.max(0, Math.min(1, num(v, 0))) * 1e5) / 1e5);
          const bb = Array.isArray(x.box) && x.box.length === 4 ? x.box.map((v) => Math.round(Math.max(0, Math.min(1, num(v, 0))) * 1e5) / 1e5) : null;
          const valid = bb && bb[2] > 0 && bb[3] > 0 && bb[0] + bb[2] <= 1.001 && bb[1] + bb[3] <= 1.001;
          return { frame: Math.trunc(Number(x.frame)), point: p, ...(valid ? { box: bb } : {}) };
        });
      out.swap_mask = { ...(box ? { box } : {}), point: point.map((v) => Math.round(Math.max(0, Math.min(1, num(v, 0))) * 1e5) / 1e5),
        at: Math.max(0, Math.trunc(num(mask.at, 0))), model: "sam3.1",
        ...(mask.guard === true ? { guard: true } : {}),
        ...(shots.length ? { shots } : {}) };
    }
  }
  return out;
}

/** Footage used as is (no sampling). */
export const isFootage = (seg) => !!seg?.source && !seg.source.swap && !seg.source.denoise;

/** Video references of a segment (<Video k> order = chip order). */
export function videoRefs(project, seg) {
  const byId = Object.fromEntries(project.assets.filter((a) => a.category === "video").map((a) => [a.id, a]));
  const out = [], seen = new Set();
  for (const r of seg.refs || []) if (byId[r] && !seen.has(r)) { seen.add(r); out.push(byId[r]); }
  return out;
}

export function hourglassModeConflict(s) {
  return !!(s.final_mode==="luna" || ["piflow_steps","codecopsd_enabled","ultraframe_mode",
    "segmented_refine","chain_tiled","motion_sparse_after","_pass2_external"].some(k=>s[k]));
}
export function resolveAutoProfile(s) {
  const a=normalizeAccel(s.accel);
  if(!a.hourglass_auto)return a;
  Object.assign(a,{attention:"kitchen",sparse:false,spark:false,teacache:false,forecastcache:false,
    compile:false,veda:false,hourglass:false,hourglass_audio:2,
    veda_predictor:"minimax_h3_r2va_veda_preview_fp8.safetensors",veda_generated_sparsity:"32",
    veda_reference_sparsity:"32",veda_full_attention_layers:"0,1,49",veda_full_attention_steps:"",veda_verbose:true});
  if(hourglassModeConflict(s))return a;
  const kind=s.quality==="draft"||s.final_mode==="refine"?"draft":"full";
  const [w,h]=workResolution(s,kind);
  const cfg=(kind==="draft"?Number(s.draft_cfg):0)||Number(s.cfg??1);
  a.veda=true;
  a.hourglass=w%64===0&&h%64===0&&Math.abs(cfg-1)<=1e-6;
  return a;
}
// A new project snapshots the existing globals only when the verified stack
// is available. Old IDs, old presets and the shared global settings stay intact.
export function newProjectAcceleration(settings,caps) {
  const a=normalizeAccel({...settings.accel,hourglass_auto:false});
  const ready=!!(caps?.kitchen&&caps?.veda&&caps?.hourglass&&
    caps.veda_predictors?.includes("minimax_h3_r2va_veda_preview_fp8.safetensors"));
  if(!ready||hourglassModeConflict(settings)||a.attention!=="kitchen"||
      a.spark||a.sparse||a.teacache||a.forecastcache||a.compile)
    return {settings_scope:"global",accel:a};
  return {settings_scope:"project",accel:resolveAutoProfile({...settings,accel:{...a,hourglass_auto:true}})};
}

export function accelKey(settings) {
  const s=settings||{}, a=resolveAutoProfile(s), key=[];
  if(a.attention!=="kitchen")key.push(["attention",a.attention]);
  if(a.spark){
    const warm=a.spark_mode==="fidelity"?0.2:a.spark_mode==="speed"?0:a.spark_warmup;
    key.push(["spark",a.spark_mode,a.spark_topk,warm,a.spark_scope,a.spark_dense_backend,a.spark_strict,Math.max(1,Math.trunc(Number(s.steps)||20))]);
  }else{
    if(a.sparse)key.push(["sparse",a.sparse_method,a.sparse_keep,a.sparse_start]);
    if(a.veda)key.push(["veda",a.veda_predictor,a.veda_generated_sparsity,a.veda_reference_sparsity,a.veda_full_attention_layers,a.veda_full_attention_steps,a.veda_verbose]);
  }
  if(a.hourglass)key.push(["hourglass_v2",a.hourglass_audio]);
  if(a.teacache)key.push(["teacache",a.teacache_thresh]);
  if(a.forecastcache)key.push(["forecastcache_v1",a.forecast_threshold,a.forecast_max_skip,a.forecast_scope]);
  if(a.compile)key.push(["compile",a.compile_backend]);
  return key;
}

export function piHoldDenoise(s) {
  const v=num(s?.pi_hold_denoise,0);
  return v>=0.01&&v<=0.95?Math.round(v*1000)/1000:0;
}
export function piflowSchedule(s, steps) {
  const mt = num(s?.piflow_max_t, 0), fs = num(s?.piflow_final_scale, 0);
  return [mt > 0 && mt <= 1 ? mt : (steps === 2 ? 0.93 : 0.96), fs >= 0.01 && fs <= 10 ? fs : 0.6];
}

export function passParams(project, index, kind = null) {
  const s = project.settings; kind = kind || runKind(s);
  const p = effectiveParams(project, index);
  p.steps = passSteps(s, p.steps, kind);
  if(s.final_mode==="refine" && s.ultraframe_mode==="3+1" && ["draft","refine"].includes(kind)){
    Object.assign(p,{cfg:1,denoise:1,sampler:"euler",scheduler:"simple",shift_video:12,shift_audio:6,
      ultraframe:["ultraframe-native-v1",s.ultraframe_mode,"f3eab37914d54842536843c2c4f509633d6dffcd"]});
    if(kind==="refine"){p.seed+=1;if(s.upscale_model!=="h3_upscaler_lms_v0.1.safetensors")p.ultraframe_upscaler=s.upscale_model;}
    return p;
  }
  if (kind === "full" && [2, 4].includes(s.piflow_steps)) {
    const n = s.piflow_steps;
    Object.assign(p, { steps: n, cfg: 1, denoise: 1, sampler: "euler", scheduler: "simple", piflow: [n, ...piflowSchedule(s, n), ...(s.pi_nondwd ? ["nondwd"] : [])] });
  }
  if (kind === "draft" || kind === "refine") {   // stage parameters (empty = the main ones)
    if (s[kind + "_sampler"]) p.sampler = s[kind + "_sampler"];
    if (s[kind + "_scheduler"]) p.scheduler = s[kind + "_scheduler"];
    if (Number(s[kind + "_cfg"] || 0) > 0) p.cfg = Number(s[kind + "_cfg"]);
  }
  if (kind === "refine") {
    const ov = (project.segments[index] || {}).overrides || {};
    const stageSeed = ov.refine_seed ?? s.refine_seed ?? -1;
    if (Number(stageSeed) >= 0) p.seed = Math.trunc(Number(stageSeed));
    p.denoise = 1.0; p.sigma0 = Number(s.refine_sigma || 0.4);
    p.schedule_mode = s.refine_schedule_mode || "sigma"; p.schedule_denoise = Number(s.refine_denoise ?? 0.30);
  }
  if (p.scheduler === SIGMAS_SCHEDULER) {   // «custom SIGMAS»: the exact list replaces the curve, steps = len − 1
    const ov = (project.segments[index] || {}).overrides || {};
    const src = ov.scheduler === SIGMAS_SCHEDULER ? ov.sigmas
      : (kind === "draft" || kind === "refine") && s[kind + "_scheduler"] === SIGMAS_SCHEDULER ? s[kind + "_sigmas"]
      : s.scheduler === SIGMAS_SCHEDULER ? s.sigmas : null;
    const sg = parseSigmas(src);
    if (sg) { p.sigmas = sg; p.steps = sg.length - 1; }
  }
  return p;
}
export function segmentedWindowCount(s,frames) {
  const k=Math.max(0,Math.floor((frames-5)/17)),m=Math.min(k,({2:3,3:4,5:7})[s.segmented_window_sec||5]),o=s.segmented_overlap_frames===22?1:0;
  return 1+Math.ceil(Math.max(0,k-m)/Math.max(1,m-o));
}
export function segSteps(project, index) {
  if (isFootage(project.segments[index])) return 0;
  const s = project.settings, kind = runKind(s), n = effectiveParams(project, index).steps;
  if (kind === "full" && [2, 4].includes(s.piflow_steps)) return s.piflow_steps;
  if(kind==="refine"&&s.segmented_refine)return passParams(project,index,"draft").steps+passParams(project,index,"refine").steps*segmentedWindowCount(s,project.segments[index].frames);
  return kind === "refine" ? passSteps(s, n, "draft") + passSteps(s, n, "refine") : passSteps(s, n, kind);
}

function normalizeFreeze(f) {
  if (!f || typeof f !== "object" || !f.key) return null;
  return { ...f, key: String(f.key), sig: String(f.sig || ""), frames: snapFrames(f.frames || 124) };
}

export function segParam(project, seg, index, key) {
  const ov = seg.overrides || {};
  if (key in ov) return ov[key];
  // One seed for the whole film: the noise field is shared by all segments (positioned on the absolute
  // frames), so a continued clip continues its predecessor's noise. Segments differ by their frames.
  if (key === "seed") return Number(project.settings.seed) || 0;
  return project.settings[key];
}

export function effectiveParams(project, index) {
  const seg = project.segments[index] || {};
  const p = {};
  for (const k of ["seed", "steps", "cfg", "denoise", "sampler", "scheduler", "shift_video", "shift_audio"]) p[k] = segParam(project, seg, index, k);
  p.seed = Math.trunc(Number(p.seed)); p.steps = Math.trunc(Number(p.steps));
  for (const k of ["cfg", "denoise", "shift_video", "shift_audio"]) p[k] = Number(p[k]);
  return p;
}

function normalizeAudio(p, assets) {
  const pa = p.audio && typeof p.audio === "object" && !Array.isArray(p.audio) ? p.audio : {};
  const au = { clips: [], video_volume: Math.min(2, Math.max(0, num(pa.video_volume, 1))), input_ref: pa.input_ref && typeof pa.input_ref === "object" && pa.input_ref.filename ? clone(pa.input_ref) : null };
  let src = pa.clips;
  if (!Array.isArray(src)) {
    // projects before the audio track redesign: one source (input or an uploaded file) and a mode
    const f = pa.file;
    let assetId = AUDIO_INPUT_ID;
    if (pa.source === "file" && f && typeof f === "object" && f.filename) {
      assetId = ("au_" + String(f.filename).replace(/[^A-Za-z0-9]/g, "_")).slice(0, 51);
      if (!assets.some((a) => a.id === assetId))
        assets.push({ id: assetId, name: String(f.name || f.filename), file: String(f.filename), subfolder: String(f.subfolder || ""), type: String(f.type || "input"), category: "audio", duration: Math.max(0, num(pa.duration, 0)) });
    }
    src = pa.mode === "locked" ? [{ id: "a1", asset: assetId, start: pa.start, length: pa.length, in: "in" in pa ? pa.in : pa.offset }] : [];
  }
  const ids = new Set([...assets.filter((a) => a.category === "audio").map((a) => a.id), AUDIO_INPUT_ID]);
  src.forEach((c, i) => {
    if (!c || typeof c !== "object" || Array.isArray(c)) return;
    const o = {}; for (const k of Object.keys(DEFAULT_AUDIO_CLIP)) if (k in c) o[k] = c[k];
    const cl = merge(DEFAULT_AUDIO_CLIP, o);
    cl.id = String(cl.id || `a${i + 1}`);
    cl.asset = String(cl.asset || AUDIO_INPUT_ID);
    if (!ids.has(cl.asset)) return;
    const ln = num(cl.lane, 0);
    cl.lane = ln >= MUSIC_LANE ? MUSIC_LANE : ln >= 1 ? 1 : 0;
    for (const k of ["start", "in", "length", "fade_in", "fade_out"]) cl[k] = Math.max(0, num(cl[k], 0));
    cl.volume = Math.min(2, Math.max(0, num(cl.volume, 1)));
    au.clips.push(cl);
  });
  au.clips.sort((a, b) => a.start - b.start || a.lane - b.lane);
  return au;
}

/** Audio references of a segment (<Audio j> order = chip order): audio assets and/or the node input. */
export function audioRefs(project, seg) {
  const byId = Object.fromEntries(project.assets.filter((a) => a.category === "audio").map((a) => [a.id, a]));
  const out = [], seen = new Set();
  for (const r of seg.refs || []) {
    if (seen.has(r)) continue;
    if (byId[r]) out.push(byId[r]);
    else if (r === AUDIO_INPUT_ID) out.push({ id: AUDIO_INPUT_ID, name: T("Вход audio ноды"), category: "audio" });
    else continue;
    seen.add(r);
  }
  return out;
}

export function orderedRefs(project, seg) {
  const byId = Object.fromEntries(project.assets.filter((a) => CATEGORY_ORDER.includes(a.category)).map((a) => [a.id, a]));
  const seen = new Set(), uniq = [];
  for (const r of seg.refs || []) { const a = byId[r]; if (a && !seen.has(a.id)) { seen.add(a.id); uniq.push(a); } }
  // stable sort by category (Array.prototype.sort is stable)
  return seg.refs_manual_order === true ? uniq : uniq.slice().sort((x, y) => CATEGORY_ORDER.indexOf(x.category) - CATEGORY_ORDER.indexOf(y.category));
}

// an explicit first frame («Кадры») starts the clip from that picture: it replaces the continuation (a last frame
// alone keeps it — the clip continues the previous one and arrives at its last frame)
export const usesContinuity = (project, index) => index > 0 && project.segments[index].link === "extend" && !isFootage(project.segments[index]) && !project.segments[index].gap
  && !kfAssets(project, project.segments[index])[0];

export function continuityPicture(project, index) {
  if (!usesContinuity(project, index) || ["protected", "h3studio", "lf_protected", "lf_guide", "lf_av_tail", "lf_audio_tail", "lf_pi_protected", "lf_pi_guide"].includes(project.settings.continuation_method) || project.settings.continuity_ref === false) return 0;
  if (kfMode(project, project.segments[index]) !== "t2v") return 0;   // fl2va: the tail keyframe carries it
  return orderedRefs(project, project.segments[index]).length + 1;
}

export function fmtSec10(frames) {
  const f = Math.max(0, Math.trunc(frames)), t10 = Math.floor((f * 20 + FPS) / (2 * FPS));
  return `${Math.floor(t10 / 10)}.${t10 % 10}`;
}

export function markerSegment(items, frame) {
  for (const it of items) if (frame < it.end) return it.index;
  return -1;
}

export function segmentMarkers(project, index, items = null) {
  items = items || plan(project);
  return (project.markers || []).filter((m) => markerSegment(items, m.frame) === index);
}

/** Clips on the lock lanes (main composition) / on the music lane (overlay at export/playback only). */
export const lockClips = (project) => { const own = (project.audio.clips || []).filter((c) => (c.lane | 0) < MUSIC_LANE); return own.concat(controlAudioClips(project, own)); };
/** v6l: ControlNet clips with «Звук в H3» as virtual lock clips (lane 0): the clip's source audio (its trim and timeline
 *  position) goes the same lock / seam / crossfade path as an audio-track clip; only while the ControlNet track is on.
 *  Where a lock clip of an audio track overlaps, the audio track wins (the CN sound is cut out there). Mirrors h3s_core.py. */
export function controlAudioClips(project, own = null) {
  const ct = project.control || {};
  if (!ct.on) return [];
  own = own || (project.audio.clips || []).filter((c) => (c.lane | 0) < MUSIC_LANE);
  const busy = own.map((c) => { const st = Number(c.start || 0), ln = Number(c.length || 0); return [st, ln > 0 ? st + ln : Infinity]; });
  const out = [];
  for (const c of ct.clips || []) {
    if (!c.audio) continue;
    const st = Number(c.start || 0), tin = Number(c.in || 0), ln = Number(c.length || 0);
    let pieces = [[st, ln > 0 ? st + ln : Infinity]];
    for (const [a, b] of busy) {
      const nxt = [];
      for (const [p0, p1] of pieces) {
        if (b <= p0 || a >= p1) { nxt.push([p0, p1]); continue; }
        if (a > p0) nxt.push([p0, a]);
        if (b < p1) nxt.push([b, p1]);
      }
      pieces = nxt;
    }
    pieces.forEach(([p0, p1], k) => {
      if (p1 - p0 < 1e-3) return;
      out.push({ id: `cn:${c.id}:${k}`, asset: c.asset, lane: 0, start: r4(p0), in: r4(tin + (p0 - st)), length: p1 === Infinity ? 0 : r4(p1 - p0),
        volume: 1, fade_in: 0, fade_out: 0, cn: c.id });
    });
  }
  return out;
}
export const musicClips = (project) => (project.audio.clips || []).filter((c) => (c.lane | 0) >= MUSIC_LANE);
/** (volume, fade_in, fade_out) of a clip, null when neutral. */
export function clipGain(c) {
  const g = [Number(c.volume ?? 1), Number(c.fade_in || 0), Number(c.fade_out || 0)];
  return g[0] === 1 && !g[1] && !g[2] ? null : g.map((x) => +x.toFixed(4));
}

export function audioWindows(project) {
  return lockClips(project).map((c) => { const ln = Number(c.length || 0); return [c.asset, Number(c.start || 0), Number(c.in || 0), ln > 0 ? ln : null]; });
}

/** Track clips overlapping a segment, relative to its start. */
export function segmentTrack(project, it) {
  const t0 = it.start / FPS, t1 = it.end / FPS, lc = lockClips(project);
  return audioWindows(project).map((w, k) => [w, lc[k]]).filter(([[, st, , ln]]) => st < t1 && (ln === null || st + ln > t0))
    .map(([w, c]) => trackKeyEntry(w, c, t0, t1));
}
/** v6l hotfix: the key form of one lock clip under [t0, t1) — only what the segment really hears. A clip inside the
 *  window keeps its old form (old keys stay valid); a clip crossing an edge is cut to the window, so extending /
 *  trimming it outside the segment does not change the key. Fades only while they reach into the window.
 *  Mirror of h3s_core.track_key_entry. */
export function trackKeyEntry([a, st, tin, ln], c, t0, t1) {
  const end = ln === null ? null : st + ln, g = clipGain(c);
  if (LEGACY_WIN || st >= t0 - 1e-9 && (end === null || end <= t1 + 1e-9)) {
    const e = [a, +(st - t0).toFixed(4), +tin.toFixed(4), ln === null ? null : +ln.toFixed(4)];
    return g ? [...e, g] : e;
  }
  const s0 = Math.max(st, t0), s1 = end === null ? null : Math.min(end, t1);
  const e = [a, +(s0 - t0).toFixed(4), +(tin + (s0 - st)).toFixed(4), s1 === null || end > t1 + 1e-9 ? +(t1 - s0).toFixed(4) : +(s1 - s0).toFixed(4), "w"];
  if (!g) return e;
  const [vol, fi, fo] = g, ge = [vol];
  ge.push(fi > 0 && st + fi > t0 ? [+(st - t0).toFixed(4), fi] : 0);
  ge.push(fo > 0 && (end === null || end - fo < t1) ? [end === null ? null : +(end - t0).toFixed(4), fo] : 0);
  return ge[0] === 1 && !ge[1] && !ge[2] ? e : [...e, ge];
}

export const contentEnd = (items) => (items.length ? items[items.length - 1].end : 0);

/** Frame where the video ends: the end marker if set, else the end of the last clip. */
export function videoEnd(project, items = null) {
  items = items || plan(project);
  const e = Math.trunc(Number(project.end || 0));
  return e > 0 ? e : contentEnd(items);
}

/** Project as generated with the video end marker (see h3s_core.limited_project). */
export function limitedProject(project) {
  const e = Math.trunc(Number(project.end || 0)), items = plan(project);
  if (e <= 0 || e >= contentEnd(items)) return project;
  const out = clone(project), keep = [];
  for (const it of items) {
    const i = it.index, ov = i ? it.overlap : 0;
    if (it.start + ov >= e) break;
    const seg = out.segments[i];
    if (it.end > e && !seg.freeze) seg.frames = Math.min(seg.frames, snapFrames(e - it.start, "up"));
    keep.push(seg);
  }
  out.segments = keep;
  return out;
}

export function audioLockOverlap(project) { return !!(project.settings.audio_seam_lock ?? true); }

export function runItems(project, items = null) {
  items = items || plan(project);
  const u = Math.trunc(Number(project.run?.upto ?? -1));
  return u < 0 || u >= items.length - 1 ? items : items.slice(0, u + 1);
}

export function normalizeVoiceBindings(value,refs) {
  if(!value||typeof value!=="object"||Array.isArray(value))return {};
  return Object.fromEntries(Object.entries(value).filter(([k,v])=>refs.includes(k)&&typeof v==="string"&&v.trim()&&!/[<>]/.test(v))
    .map(([k,v])=>[k,Array.from(v.trim().split(/\s+/).join(" ")).slice(0,100).join("")]));
}

export function voiceReferencePhrases(project,seg) {
  const bindings=normalizeVoiceBindings(seg.voice_bindings,seg.refs||[]);
  return audioRefs(project,seg).slice(0,MAX_REF_AUDIOS).flatMap((a,i)=>{
    const name=bindings[a.id];
    return name?[`<Audio ${i+1}> is the voice reference exclusively for the speaker "${name}". Preserve this speaker's vocal identity, timbre and accent. Do not copy the reference words or assign this voice to another speaker.`]:[];
  });
}

export function composePrompt(project, index) {
  const s = project.settings, seg = project.segments[index];
  const parts = [s.prompt || "", seg.prompt || ""].map((t) => t.trim()).filter(Boolean);
  const items = plan(project), it = items[index];
  const kfm = kfMode(project, seg) !== "t2v";   // «Кадры»: no reference pictures / videos / voices to name
  const refs = kfm ? [] : orderedRefs(project, seg), pics = {};
  refs.forEach((a, n) => { pics[a.id] = n + 1; });
  const boost = [];
  for (const m of segmentMarkers(project, index, items)) {
    if (m.effect === "prompt" && m.text.trim()) parts.push(MARKER_PROMPT.split("{t}").join(fmtSec10(m.frame - it.start)).split("{text}").join(m.text.trim()));
    else if (m.effect === "boost") {
      const ids = m.asset ? [m.asset] : refs.filter((a) => a.category === "character").map((a) => a.id);
      for (const id of ids) if (id in pics && !boost.includes(pics[id])) boost.push(pics[id]);
    }
  }
  if (boost.length) parts.push(BOOST_PHRASE.split("{pics}").join(boost.sort((a, b) => a - b).map((n) => `<Picture ${n}>`).join(", ")));
  refs.forEach((a,i)=>{
    const mem=a.memory;
    if(mem){
      const note=String(mem.note||"").replace(/[<>]/g,"").trim();
      parts.push("Visual memory <Picture "+(i+1)+">: retain "+mem.role+" only"+(note?" ("+note+")":"")+". Preserve the current shot action, camera and original references; do not replay the earlier scene.");
    }
  });
  let text = parts.join("\n");
  const n = continuityPicture(project, index);
  if (n) {
    const phrase = (s.continuity_phrase || "").trim() || "<Picture {n}>";
    text = (text ? text + "\n" : "") + phrase.split("{n}").join(String(n));
  }
  const nv = kfm ? 0 : Math.min(MAX_REF_VIDEOS, videoRefs(project, seg).length);
  if (nv && !text.includes("<Video")) text = (text ? text + "\n" : "") + VIDEO_REF_PHRASE.split("{tags}").join(Array.from({ length: nv }, (_, k) => `<Video ${k + 1}>`).join(", "));
  const na = kfm ? 0 : Math.min(MAX_REF_AUDIOS, audioRefs(project, seg).length);
  const voiceRows=na?voiceReferencePhrases(project,seg):[];
  if(voiceRows.length) text=(text?text+"\n":"")+voiceRows.join("\n");
  else if (na && !text.includes("<Audio")) text = (text ? text + "\n" : "") + AUDIO_REF_PHRASE.split("{tags}").join(Array.from({ length: na }, (_, j) => `<Audio ${j + 1}>`).join(", "));
  const cl = kfm ? [] : cardPhrases(cardLabels(project, seg, index), text);
  if (cl.length) text = (text ? text + "\n" : "") + cl.join("\n");
  // A swap on footage: name who changes and what is kept (the source clip drives pose/camera/lighting).
  const srcSwap = seg.source && seg.source.swap;
  if (srcSwap && !kfm && !text.toLowerCase().includes("character_swap")) {
    const used = [...new Set(cardLabels(project, seg, index).flatMap((r) => (r.image || []).slice(0, 1)))].sort((a, b) => a - b);
    if (used.length) text = (text ? text + "\n" : "") + SWAP_BRIEF.split("{pics}").join(used.map((n) => `<Picture ${n}>`).join(", "));
  }
  return text;
}

// ---------------------------------------------------------------- «Персонажи» (mirror of h3s_core card_*)
export const MAX_CARDS = 8, CARD_W_MAX = 4;
export const CARD_CONCEPTS = ["identity", "background", "clothing", "style", "pose_motion", "voice", "generic"];
export const CARD_CONCEPT_NAMES = { identity: T("Персонаж"), background: T("Локация"), clothing: T("Одежда"), style: T("Стиль"), pose_motion: T("Движение"), voice: T("Голос"), generic: T("Другое") };
const CARD_LOOK_PHRASE = {
  identity: "{label} shows {who}; keep this identity and appearance.",
  background: "The location looks like {label}.",
  clothing: "The outfit is the one in {label}.",
  style: "The visual style follows {label}; its content is not copied.",
  pose_motion: "The motion follows {label}; its content is not copied.",
  generic: "Use {label} as a reference.",
  voice: "Use {label} as a reference.",
};
const CARD_VOICE_PHRASE = "{label} is {whose} voice timbre reference.";
// Character swap on footage (mirror of h3s_core.SWAP_BRIEF): the brief of the reference
// minimax_h3_character_swap_v1.1 workflow. {details} = the card appearance, {pics} = its pictures.
const SWAP_BRIEF = "body_swap: subject_definitions: <Subject 1> is the {details} shown in {pics}, whose identity, face, head, hair or fur, skin, body shape, proportions and clothing define the character in the target video. The guide video provides the scene and the performance: its background, environment, lighting, camera, framing, body pose, hand and arm movement, head rotation, gaze direction, lip movement and facial expression, frame by frame; only the main subject of the guide video is replaced: its face, hair, body and clothing become <Subject 1>. summary: [video generation + reference] Replace the guide subject with <Subject 1>, keeping the scene, camera and the complete motion and performance of the guide video. detailed_description: [Shot 1] <Subject 1> takes the exact place of the guide subject and moves with the same timing, body pose, gestures, head motion, gaze, speech and facial expressions, while keeping the complete identity from {pics}: facial structure, hair or fur, skin, body shape and clothing stay stable in every frame. The background, lighting, colors and camera of the guide video are preserved. Prevent identity drift, clothing changes, texture crawling and flicker.";
const CARD_SNAP_KEYS = ["name", "sig", "concept", "vkind", "audio", "tokens", "subject_name", "appearance", "retained_attributes", "voice_description"];
export function normalizeCardRefs(v) {
  const out = [], seen = new Set();
  for (let e of Array.isArray(v) ? v : []) {
    if (typeof e === "string") e = { id: e };
    if (!e || typeof e !== "object" || !String(e.id || "") || seen.has(String(e.id))) continue;
    let w = Number(e.w ?? 1); if (!isFinite(w)) w = 1;
    seen.add(String(e.id));
    out.push({ id: String(e.id).slice(0, 200), w: Math.round(Math.max(0, Math.min(CARD_W_MAX, w)) * 100) / 100, on: e.on !== false, look: e.look !== false, voice: e.voice !== false });
  }
  return out.slice(0, MAX_CARDS);
}
export function normalizeCardSnaps(v) {
  const out = {};
  if (!v || typeof v !== "object" || Array.isArray(v)) return out;
  for (const [k, c] of Object.entries(v)) {
    if (!c || typeof c !== "object") continue;
    const q = {}; for (const x of CARD_SNAP_KEYS) if (c[x] != null && c[x] !== "") q[x] = c[x];
    q.concept = CARD_CONCEPTS.includes(q.concept) ? q.concept : "generic";
    q.vkind = ["image", "video"].includes(q.vkind) ? q.vkind : null;
    q.audio = !!q.audio;
    out[String(k).slice(0, 200)] = q;
  }
  return out;
}
/** Library card (GET /h3lab/chars) -> project snapshot (mirror of h3s_core.card_snap). */
export function cardSnap(card) {
  return normalizeCardSnaps({ x: { name: card.name, sig: card.sig, concept: card.concept, vkind: card.visual?.kind, audio: !!card.audio,
    tokens: (card.visual?.tokens || 0) + (card.audio?.tokens || 0), subject_name: card.subject_name, appearance: card.appearance,
    retained_attributes: card.retained_attributes, voice_description: card.voice_description } }).x;
}
export function cardCopies(w) {
  w = Number(w);
  if (!(w > 0)) return [0, 0];
  if (w < 1) return [1, Math.round(w * 1000) / 1000];
  return [Math.max(1, Math.min(8, Math.round(w))), 1];
}
/** Labels of the applied cards of a clip (index) / region, after the plain refs and the continuity picture. */
export function cardLabels(project, holder, index = null, video = true, region = false) {
  const snaps = project.cards || {};
  let ni, nv, na;
  if (region) { ni = orderedRefs(project, { refs: holder.refs || [] }).length; nv = 0; na = 0; }
  else {
    ni = orderedRefs(project, holder).length + (index != null && continuityPicture(project, index) ? 1 : 0);
    nv = video ? Math.min(MAX_REF_VIDEOS, videoRefs(project, holder).length) : 0;
    na = Math.min(MAX_REF_AUDIOS, audioRefs(project, holder).length);
  }
  const out = [], rng = (a, n) => Array.from({ length: n }, (_, k) => a + k + 1);
  for (const e of holder.cards || []) {
    const sn = snaps[e.id]; if (!sn || e.on === false) continue;
    const [copies] = cardCopies(e.w ?? 1); if (!copies) continue;
    const r = { id: e.id, snap: sn, image: [], video: [], audio: [] };
    const vk = sn.vkind;
    if (vk && e.look !== false && (video || vk === "image")) {
      if (vk === "image") { r.image = rng(ni, copies); ni += copies; } else { r.video = rng(nv, copies); nv += copies; }
    }
    if (sn.audio && e.voice !== false && !region) { r.audio = rng(na, copies); na += copies; }
    if (r.image.length || r.video.length || r.audio.length) out.push(r);
  }
  return out;
}
export function cardPhrases(labels, text) {
  const lines = [];
  for (const r of labels) {
    const sn = r.snap, name = (sn.subject_name || "").trim();
    const tags = [...r.image.slice(0, 1).map((n) => `<Picture ${n}>`), ...r.video.slice(0, 1).map((n) => `<Video ${n}>`)];
    const all = [...r.image.map((n) => `<Picture ${n}>`), ...r.video.map((n) => `<Video ${n}>`)];
    if (tags.length && !all.some((t) => text.includes(t))) {
      const who = name || (sn.concept === "identity" ? "the person" : "the subject");
      lines.push((CARD_LOOK_PHRASE[sn.concept] || CARD_LOOK_PHRASE.generic).split("{label}").join(tags[0]).split("{who}").join(who));
    }
    if (r.audio.length && !r.audio.some((n) => text.includes(`<Audio ${n}>`))) {
      const whose = name ? `${name}'s` : tags.length && sn.concept === "identity" ? "the person's" : "the";
      lines.push(CARD_VOICE_PHRASE.split("{label}").join(`<Audio ${r.audio[0]}>`).split("{whose}").join(whose).split("the the").join("the"));
    }
  }
  return lines;
}
// card creation preview (mirror of h3s_chars snap_clip_frames / canvas_for / aspect_grid / estimate)
const bankRound = (x) => { const f = Math.floor(x), d = x - f; return d > 0.5 + 1e-9 ? f + 1 : d < 0.5 - 1e-9 ? f : (f % 2 === 0 ? f : f + 1); };
export const CARD_AUDIO_TOKENS_PER_SEC = 80;
export function snapClipFrames(n) { n = Math.trunc(Number(n) || 0); if (n <= 1) return 1; if (n < 5) return n; return n - ((n - 5) % 17); }
export function cardCanvas(w, h, res) {
  const scale = Math.min(1, res / Math.max(1, Math.min(w, h)));
  let tw = Math.max(32, bankRound(w * scale / 32) * 32), th = Math.max(32, bankRound(h * scale / 32) * 32);
  if (Math.min(tw, th) < 320) { const k = 320 / Math.min(tw, th); tw = Math.max(320, bankRound(tw * k / 32) * 32); th = Math.max(320, bankRound(th * k / 32) * 32); }
  return [tw, th];
}
export function cardAspectGrid(grid, aspect) {
  const le = Math.trunc(grid); const [hh, ww] = aspect >= 1 ? [le, le / aspect] : [le * aspect, le];
  return [Math.max(2, bankRound(hh / 2) * 2), Math.max(2, bankRound(ww / 2) * 2)];
}
/** spec {res, mode, grid, photos, clip: {frames}}; sizes [[w, h]] of the photos + clip in source order (first one cropped). */
export function cardEstimate(spec, sizes) {
  const res = Math.trunc(Number(spec.res) || 768), srcs = sizes || [];
  if (!srcs.length) return { visual_tokens: 0 };
  const [cw, ch] = cardCanvas(srcs[0][0], srcs[0][1], res);
  const [gh, gw] = spec.mode === "compressed" ? cardAspectGrid(Math.trunc(Number(spec.grid) || 16), ch / cw) : [Math.floor(ch / 16), Math.floor(cw / 16)];
  let t = (spec.photos || []).length;
  if (spec.clip) { const n = snapClipFrames(Math.trunc(Number(spec.clip.frames) || 22)); t += n === 1 ? 1 : n >= 5 ? 2 + 5 * Math.floor((n - 5) / 17) : 1; }
  return { visual_tokens: t * Math.floor(gh / 2) * Math.floor(gw / 2), canvas: [cw, ch], latent: [t, gh, gw] };
}
/** What the applied cards add to a signature ([] when none). */
export function cardKey(project, holder) {
  const snaps = project.cards || {}, out = [];
  for (const e of holder.cards || []) {
    const sn = snaps[e.id]; if (!sn || e.on === false || !cardCopies(e.w ?? 1)[0]) continue;
    out.push([...cardCopies(e.w), sn.sig || "", e.look !== false, e.voice !== false]);   // no id: a rename keeps clips ready
  }
  return out;
}

export function motionTiles(s){
  if(s.motion_tile_vram===16)return [640,640,192,192];
  if(s.motion_tile_vram===24)return [896,704,256,320];
  if(s.motion_tile_vram===32)return [1024,896,256,256];
  return [s.tile_width,s.tile_height,s.tile_overlap_x,s.tile_overlap_y];
}
export function motionTail(project,items,i){return 0;}
export function piSceneStart(items,i){
  while(i>0&&items[i].link==="extend"&&items[i].overlap)i--;
  return i;
}
export function motionKey(project,items,i,kind){
  const s=project.settings,it=items[i],out=[];
  if(s.codecopsd_enabled&&["full","draft"].includes(kind)&&videoRefs(project,project.segments[i]).length)out.push(["codecopsd_video_v1",s.codecopsd_drop??66]);
  if(s.motion_masked_hold&&it.overlap&&s.lock_overlap!==false)out.push(["masked_v1"]);
  if(s.motion_decode_context&&it.overlap)out.push(["decode_preroll_v1",s.motion_decode_context]);
  if(s.motion_sparse_after&&it.overlap)out.push(["sparse_hold_v1",s.motion_sparse_after]);
  if(s.motion_disk_decode)out.push(["disk_decode_v1"]);
  if(kind==="full"&&[2,4].includes(s.piflow_steps)&&s.piflow_reencode_overlap&&it.overlap)out.push(["pi_rgb_overlap_v1"]);
  if(i>0&&it.link==="extend"&&it.overlap){
    const ld=s.ld_context||"off";
    if(ld!=="off"&&!(kind==="refine"&&s.ld_refine_independent)){
      out.push(["ld_motion_v1",ld,kind!=="refine"?s.ld_audio_frames:0,ld==="shifted"?s.ld_shift_blocks:0,s.ld_anchor_strength]);return out;
    }
    const carry=s.context_carry||"both", norm=s.latent_norm||"off";
    if(carry!=="both")out.push(["context_carry_v1",carry]);
    if(norm!=="off"&&(norm!=="full_mean_std"||i>1)){
      out.push(["latent_norm_v1",norm]);
      if(norm==="channel")out.push(["latent_norm_alpha_v1",Math.min(1,Math.max(0,num(s.latent_norm_alpha,1)))]);
    }
    if(kind==="full"&&[2,4].includes(s.piflow_steps)){
      if(s.pi_context_prepare&&s.pi_context_prepare!=="off"&&s.piflow_reencode_overlap)out.push(["pi_context_prepare_v1",s.pi_context_prepare]);
      if(s.pi_audio_guide_only&&audioLockOverlap(project))out.push(["pi_audio_guide_v1"]);
      if(s.pi_scene_ref)out.push(["pi_scene_ref_v1"]);
    }
    if(kind==="full"&&[2,4].includes(s.piflow_steps)&&s.motion_masked_hold&&s.lock_overlap!==false&&s.pi_masked_hold){
      out.push(["pi_masked_hold_v1"]);
      const strength=piHoldDenoise(s);
      if(strength)out.push(["pi_soft_hold_v1",strength]);
      if(s.pi_dynamic_mask)out.push(["pi_dynamic_mask_v1",4]);
    }
  }
  return out;
}

export function plan(project) {
  const items = [];
  let cursor = 0;
  project.segments.forEach((seg, i) => {
    const f = seg.frames;
    let ov = 0;
    if (usesContinuity(project, i)) {
      const prev = project.segments[i - 1].frames;
      let o = wantedOverlap(project, i);
      while (o > 0 && !(overlapFrames(o) < f && overlapFrames(o) < prev)) o--;   // shrink to the largest that fits
      ov = o > 0 ? overlapFrames(o) : 0;
      if ([FIVE_FRAME_ANCHOR,LF_NATIVE_FIVE].includes(seg.overlap_blocks) && Math.min(f, prev) > 5) ov = 5;
    }
    const gap = seg.gap || 0, start = cursor - ov + gap;
    items.push({ index: i, id: seg.id, frames: f, start, end: start + f, overlap: ov, overlap_blocks: ov ? (ov - 5) / 17 : 0, gap,
      latent_t: latentT(f), audio_t: audioLen(f), link: i ? (gap ? "cut" : seg.link) : "start" });
    cursor = start + f;
  });
  return items;
}

/** Invalid Swap source spans. Ordinary footage still uses its legacy last-frame hold. */
export function swapSourceOverruns(project, items = plan(project)) {
  const videos = new Map((project.assets || []).map((a) => [a.id, a]));
  const issues = [], endMarker = Math.trunc(Number(project.end) || 0);
  for (const item of items) {
    const src = project.segments[item.index]?.source;
    if (!src?.swap) continue;
    const total = Math.trunc(Number(videos.get(src.asset)?.frames) || 0);
    if (total <= 0) continue;
    const start = Math.max(0, Math.trunc(Number(src.in) || 0)), need = item.frames;
    const visible = endMarker ? Math.min(need, Math.max(0, endMarker - item.start)) : need;
    if (start + visible > total) issues.push({ index: item.index, start, need, visible, total,
      remaining: Math.max(0, total - start), missing: start + visible - total });
  }
  return issues;
}

export function estimate(project) {
  const fullN = project.segments.length;
  project = limitedProject(project);
  const items = plan(project);
  const [w, h] = workResolution(project.settings);
  let total = items.length ? items[items.length - 1].end : 0;
  if (Math.trunc(Number(project.end || 0)) > 0) total = Math.min(total, Math.trunc(Number(project.end)));
  const warnings = [];
  if (items.length < fullN) warnings.push(T("{0} отр. за маркером конца ролика — не генерируются", fullN - items.length));
  const gap = Math.trunc(Number(project.end || 0)) - contentEnd(items);
  if (items.length && gap > 0) warnings.push(T("пусто {0} с между последним отрезком и маркером конца — ролик будет короче: заполните пустоту отрезком («Продлить») или растяните последний", fmtSec10(gap)));
  for (const it of items) {
    const seg = project.segments[it.index];
    const name = seg.name || `#${it.index + 1}`;
    if (it.frames < TRAINED_MIN_FRAMES || it.frames > TRAINED_MAX_FRAMES)
      warnings.push(T("{0}: {1} кадров ({2} с) — вне обучающего диапазона H3 {3}–{4} кадров", name, it.frames, (it.frames / FPS).toFixed(1), TRAINED_MIN_FRAMES, TRAINED_MAX_FRAMES));
    const cp = continuityPicture(project, it.index), km = kfMode(project, seg);
    if (km !== "t2v") {
      if (orderedRefs(project, seg).length || (seg.cards || []).length || videoRefs(project, seg).length)
        warnings.push(T("{0}: режим кадров — референсы и персонажи отрезка не используются", name));
      const sp = segmentPreset(project, it.index);
      if (sp && !sp.flf_model && !isFl2va(sp.model))
        warnings.push(T("{0}: в пресете нет «Модели для FLF» — возьмётся первая найденная fl2va (нет её — запуск остановится)", name));
    }
    const nRefs = km !== "t2v" ? 0 : orderedRefs(project, seg).length + (cp ? 1 : 0);
    if (nRefs > MAX_REF_IMAGES) warnings.push(T("{0}: {1} референсов, максимум {2}", name, nRefs, MAX_REF_IMAGES) + (cp ? T(" (вместе с последним кадром прошлого отрезка)") : ""));
    const na = audioRefs(project, seg).length;
    if (na > MAX_REF_AUDIOS) warnings.push(T("{0}: {1} аудио-референса, максимум {2}", name, na, MAX_REF_AUDIOS));
    const nv = videoRefs(project, seg).length;
    if (nv > MAX_REF_VIDEOS) warnings.push(T("{0}: {1} видео-референса, максимум {2}", name, nv, MAX_REF_VIDEOS));
    if (isFootage(seg)) continue;
    if (it.link === "extend" && it.index > 0 && it.overlap === 0 && wantedOverlap(project, it.index) > 0 && usesContinuity(project, it.index))
      warnings.push(T("{0}: перекрытие не помещается в отрезок — продление только по последнему кадру", name));
    if (!(project.settings.prompt || "").trim() && !(seg.prompt || "").trim()) warnings.push(T("{0}: пустой промпт", name));
    const ids = new Set(orderedRefs(project, seg).map((a) => a.id));
    for (const m of segmentMarkers(project, it.index, items))
      if (m.effect === "boost" && m.asset && !ids.has(m.asset)) warnings.push(T("{0}: маркер «{1}» усиливает персонажа, которого нет в референсах отрезка", name, m.label || m.id));
  }
  for (const m of project.markers || [])
    if (m.effect !== "note" && markerSegment(items, m.frame) < 0) warnings.push(T("маркер «{0}» за концом ролика — не действует", m.label || m.id));
  if (w * h > 1344 * 768 * 1.05) warnings.push(T("{0}×{1} больше официальных 1344×768 — дольше и больше VRAM", w, h));
  let steps = items.reduce((acc, it) => acc + segSteps(project, it.index), 0);
  const ups = items.map((it) => it.index).filter((i) => upscalable(project.segments[i]));
  const fr = Object.fromEntries(items.map((it) => [it.index, it.frames]));
  const um = (i) => project.segments[i].upscale.method;
  steps += ups.reduce((acc, i) => acc + upscalePassParams(project, i, um(i)).steps * upscaleChunking(project.settings, fr[i], um(i))[0], 0);
  if (ups.length) {
    const [uw, uh] = ups.map((i) => upscaleCanvas(w, h, project.segments[i].upscale)).reduce((a, b) => (b[0] * b[1] > a[0] * a[1] ? b : a));
    const nch = Math.max(...ups.map((i) => upscaleChunking(project.settings, fr[i], um(i))[0]));
    warnings.push(T("апскейл отрезков: {0} → до {1}×{2}", ups.length, uw, uh) + (nch > 1 ? T(" · до {0} фрагм. по времени", nch) : ""));
  }
  return { segments: items.length, frames: total, seconds: Math.round(total / FPS * 1000) / 1000, width: w, height: h, steps_total: steps, warnings, kind: runKind(project.settings) };
}

// ---- UI-side change signatures (not the backend cache key: that one also hashes model + files)
function fnv(str) {
  let h1 = 0x811c9dc5, h2 = 0x01000193 ^ 0x5bd1e995;
  for (let i = 0; i < str.length; i++) {
    const c = str.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 0x01000193) >>> 0;
    h2 = Math.imul(h2 ^ c, 0x5bd1e995) >>> 0;
  }
  return h1.toString(16).padStart(8, "0") + h2.toString(16).padStart(8, "0");
}

/** UI change signatures of the generated (end-limited) segments; shorter than segments when clips lie past the end. */
export function segmentSigs(project, kind = null) {
  project = limitedProject(project);
  kind = kind || runKind(project.settings);
  const raw = upscaleSigs(project, baseSigs(project, kind), kind);
  return raw.map((sg, i) => { const pin = project.segments[i]?.pin; return pinHolds(pin, sg, kind) ? pin.sig : sg; });
}
/** v6l hotfix «выбранный дубль всегда годен»: the sigs without pins (what the inputs alone give). */
export function rawSegmentSigs(project, kind = null) {
  project = limitedProject(project);
  kind = kind || runKind(project.settings);
  return upscaleSigs(project, baseSigs(project, kind), kind);
}
/** seg.pin = {take, key, ukey, kind, sig, at}: the take chosen by the user is used as is (its own latent / files) while
 *  the inputs stay what they were when it was chosen (sig at === `at`). Any later edit of the clip drops it. */
/** A pinned clip in the chain: its sig becomes its take's backend key (the backend chains the next clip on that key,
 *  h3s_core.segment_keys), while its own inputs are still those it was pinned with (`bat`). */
function chainPin(seg, kind, sig) {
  const pin = seg?.pin;
  return pin && pin.bat === sig && (pin.kind || kind) === kind ? "P" + pin.key : sig;
}
/** The pin of segment i for take t (made for pass `kind`), or null when its inputs already give its sig. */
export function makePin(project, i, t, kind) {
  const r = t?.result || {};
  const key = r.seg_key || (r.upscale && r.base_key ? r.base_key : r.key);
  if (!key || !t.sig) return null;
  const p = clone(project); p.segments[i].pin = null;
  if (rawSegmentSigs(p, kind)[i] === t.sig) return null;
  const pin = { take: t.id, key: String(key), kind, sig: t.sig, at: "", bat: "" };
  if (r.upscale && r.base_key && /^[0-9a-f]{16}$/i.test(String(r.key || "").slice(0, 16))) pin.ukey = String(r.key).slice(0, 16);
  const lp = limitedProject(p);
  if (i >= lp.segments.length) return null;
  pin.bat = (kind === "refine" ? refineBase(lp, i) : baseSigs(lp, kind))[i] ?? "";
  p.segments[i].pin = pin;
  pin.at = rawSegmentSigs(p, kind)[i];
  return normalizePin(pin);
}
/** The refine-pass sig of clip i before its pin (chain of the other clips as it is). */
function refineBase(lp, i) {
  const q = clone(lp); q.segments[i].pin = null;
  return refineSigs(q, baseSigs(q, "draft"), baseSigs(q, "full"));
}
/** Pins whose clip was edited since (inputs no longer what they were) are dropped, in order (a dropped pin changes
 *  the chain of the clips after it). Returns the number dropped. Run before every save / queue. */
export function dropStalePins(project) {
  let n = 0;
  for (let guard = 0; guard < 64; guard++) {
    const segs = project.segments || [];
    let bad = -1;
    const raws = {};
    for (let i = 0; i < segs.length && bad < 0; i++) {
      const pin = segs[i].pin; if (!pin) continue;
      const k = pin.kind || runKind(project.settings);
      raws[k] = raws[k] || rawSegmentSigs(project, k);
      if (!(i < raws[k].length && pinHolds(pin, raws[k][i], k))) bad = i;
    }
    if (bad < 0) break;
    segs[bad].pin = null; n++;
  }
  return n;
}
export function pinHolds(pin, rawSig, kind) {
  return !!(pin && typeof pin === "object" && pin.sig && pin.at === rawSig && (pin.kind || kind) === kind);
}

/** Signatures of the segment upscales over the base sigs (mirror of h3s_core.upscale_keys); null = no upscale. */
export function upscaleSigList(project, base, kind) {
  const [w, h] = workResolution(project.settings, kind);
  const out = []; let prev = null;
  plan(project).forEach((it, j) => {
    const seg = project.segments[it.index], up = seg.upscale;
    if (!upscalable(seg)) { out.push(null); prev = null; return; }
    const cont = it.link === "extend" && it.index > 0 && it.overlap;
    const wh = upscaleCanvas(w, h, up), whs = wh.join("x");
    const chain = prev && cont && prev[1] === whs ? prev[0] : "";
    const [nch, cf, co] = upscaleChunking(project.settings, it.frames, up.method);
    const pr = upscaleProfile(project.settings, up.method), smp = [pr.sampler || "", pr.scheduler || ""];
    const ug = upscaleGen(project.settings), upm = project.settings.upscale_model || "";
    const sig = fnv(JSON.stringify(["up", base[j], upscaleKeyForm(up, w, h), wh, upscalePassParams(project, it.index, up.method).steps, chain]
      .concat([["accel_v1",accelKey(project.settings)]],refineExtra(project.settings), ug ? [["ug", ug.model, ug.loras.map((l) => [l.file, l.on === false ? 0 : 1, l.sm, l.sc])]] : [], upm ? [["upm", upm]] : [], nch > 1 ? [["ch", cf, co]] : [], smp.some(Boolean) ? [["smp", ...smp]] : [])));
    out.push(sig); prev = [sig, whs];
  });
  return out;
}
/** «Апскейл участка»: signature of a span's upscale ("" = none; mirror of h3s_core.region_upscale_key's inputs). */
export function regionUpSig(project, region, items = null) {
  const up = region?.upscale; if (!up) return "";
  const [w, h] = workResolution(project.settings), win = regionWindow(project, region, items || plan(project));
  const [, cf, co] = upscaleChunking(project.settings, 17, up.method), pr = upscaleProfile(project.settings, up.method);
  const smp = [pr.sampler || "", pr.scheduler || ""];
  const ug = upscaleGen(project.settings), upm = project.settings.upscale_model || "";
  return fnv(JSON.stringify(["rup", upscaleKeyForm(up, w, h), upscaleCanvas(w, h, up), upscalePassParams(project, Math.max(0, win.seg ?? 0), up.method).steps, cf, co]
    .concat([["accel_v1",accelKey(project.settings)]],refineExtra(project.settings), ug ? [["ug", ug.model, ug.loras.map((l) => [l.file, l.on === false ? 0 : 1, l.sm, l.sc])]] : [], upm ? [["upm", upm]] : [], smp.some(Boolean) ? [["smp", ...smp]] : [])));
}
function upscaleSigs(project, base, kind) {
  const up = upscaleSigList(project, base, kind);
  return base.map((b, j) => up[j] || b);
}

/** Pass sigs without the segment upscales (the generation chain). */
// ---------------------------------------------------------------- v6k ControlNet track (mirror of h3s_core)
export const CONTROL_MODES = ["pose", "depth", "canny", "gray", "ready"];
export const DEFAULT_CONTROL_PARAMS = { canny_lo: 0.4, canny_hi: 0.8, depth_model: "small", pose_hands: true, pose_face: true };
const r4 = (x) => Math.round(x * 10000) / 10000;

export function normalizeControlParams(v) {
  v = v && typeof v === "object" && !Array.isArray(v) ? v : {};
  const d = DEFAULT_CONTROL_PARAMS;
  const lo = Math.min(0.99, Math.max(0.01, num(v.canny_lo, d.canny_lo))), hi = Math.min(0.99, Math.max(lo, num(v.canny_hi, d.canny_hi)));
  return { canny_lo: r3(lo), canny_hi: r3(hi), depth_model: v.depth_model === "base" ? "base" : "small",
    pose_hands: "pose_hands" in v ? !!v.pose_hands : true, pose_face: "pose_face" in v ? !!v.pose_face : true };
}

export function controlParamsKey(mode, params) {
  if (mode === "canny") return [params.canny_lo, params.canny_hi];
  if (mode === "depth") return [params.depth_model];
  if (mode === "pose") return [params.pose_hands, params.pose_face];
  return [];
}

/** project.control: {row, on, mode, strength 0..2, start/end 0..1, params, clips: [{id, asset, start s, in s, length s (0 = to the file end)}]} */
export function normalizeControl(v, videoIds = null) {
  v = v && typeof v === "object" && !Array.isArray(v) ? v : {};
  const st = Math.min(1, Math.max(0, num(v.start, 0)));
  const out = { row: !!v.row, on: "on" in v ? !!v.on : true, mode: CONTROL_MODES.includes(v.mode) ? v.mode : "depth",
    strength: r3(Math.min(2, Math.max(0, num(v.strength, 1)))), start: r3(st), end: r3(Math.min(1, Math.max(st, num(v.end, 1)))),
    params: normalizeControlParams(v.params), clips: [] };
  (Array.isArray(v.clips) ? v.clips : []).forEach((c, i) => {
    if (!c || typeof c !== "object" || !c.asset) return;
    if (videoIds && !videoIds.has(String(c.asset))) return;
    out.clips.push({ id: String(c.id || `cc${i + 1}`).slice(0, 40), asset: String(c.asset).slice(0, 80),
      start: r4(Math.max(0, num(c.start, 0))), in: r4(Math.max(0, num(c.in, 0))), length: r4(Math.max(0, num(c.length, 0))) });
    if (c.audio) out.clips[out.clips.length - 1].audio = true;   // v6l «Звук в H3»
  });
  if (out.clips.length) out.row = true;
  return out;
}

/** [start, end] seconds of a control clip on the timeline (length 0 = to the end of its file). */
export function controlClipSpan(project, c) {
  let ln = Number(c.length) || 0;
  if (ln <= 0) {
    const a = (project.assets || []).find((x) => x.id === c.asset) || {};
    const dur = Number(a.duration) || (Number(a.frames) || 0) / FPS;
    ln = Math.max(1 / FPS, dur - (Number(c.in) || 0));
  }
  return [Number(c.start), Number(c.start) + ln];
}

/** The control clip guiding a plan item (most overlap), or null (off / none under it / strength 0). */
export function controlWindow(project, it) {
  const ct = project.control || {};
  if (!ct.on || !(ct.clips || []).length || !(Number(ct.strength) > 0)) return null;
  const t0 = it.start / FPS, t1 = it.end / FPS;
  let best = null, bo = 0;
  for (const c of ct.clips) {
    const [a, b] = controlClipSpan(project, c), ov = Math.min(b, t1) - Math.max(a, t0);
    if (ov > bo + 1e-6) { best = [c, a, b]; bo = ov; }
  }
  if (!best) return null;
  const [c, a, b] = best;
  const cw = { mode: ct.mode, strength: ct.strength, start: ct.start, end: ct.end, params: ct.params, asset: c.asset, clip: c.id,
    rel: r4(a - t0), in: c.in, length: r4(b - a) };
  // v6l: pieces of the same file under the segment (h3s_core.control_window)
  const parts = [];
  for (const x of ct.clips) {
    if (x.asset !== c.asset) continue;
    const [xa, xb] = controlClipSpan(project, x);
    if (Math.min(xb, t1) - Math.max(xa, t0) > 1e-6) parts.push([r4(xa - t0), Number(x.in) || 0, r4(xb - xa)]);
  }
  if (parts.length > 1) cw.parts = parts.sort((p, q) => p[0] - q[0] || p[1] - q[1] || p[2] - q[2]);
  return cw;
}

/** v6l hotfix: a control clip (rel, in, length) as the segment sees it (0..dur): unchanged when it lies inside, else
 *  cut to the window — the frames picked are the same (h3s_core.control_frame_index), so extending / trimming the clip
 *  outside the segment keeps the key. Mirror of h3s_core.ctl_key_window. */
export function ctlKeyWindow(rel, cin, ln, dur) {
  rel = Number(rel); cin = Number(cin) || 0; ln = Number(ln);
  if (LEGACY_WIN || (rel >= -1e-9 && rel + ln <= dur + 1e-9)) return [rel, cin, ln];
  const s0 = Math.max(rel, 0), s1 = Math.min(rel + ln, dur);
  return [r4(s0), r4(cin + (s0 - rel)), r4(s1 - s0)];
}

function ctlSig(project, it) {
  const cw = controlWindow(project, it);
  if (!cw) return [];
  const a = project.assets.find((x) => x.id === cw.asset) || {};
  const [rel, cin, cln] = ctlKeyWindow(cw.rel, cw.in, cw.length, (it.end - it.start) / FPS);
  return [["ctl", cw.mode, cw.strength, cw.start, cw.end, controlParamsKey(cw.mode, cw.params), cw.asset, ...assetKf(a), rel, cin, cln, ...(cw.parts ? [cw.parts.map((p) => ctlKeyWindow(p[0], p[1], p[2], (it.end - it.start) / FPS))] : [])]];
}

function scenePaletteStrength(s) {
  if(s.segmented_refine||s.piflow_steps||s.continuation_method==="h3studio"||s.final_mode==="luna")return 0;
  return s.scene_palette_anchor!==false?Number(s.scene_palette_strength??1):0;
}
export function baseSigs(project, kind = null) {
  project = limitedProject(project);
  kind = kind || runKind(project.settings);
  if (kind === "refine") return refineSigs(project, baseSigs(project, "draft"), baseSigs(project, "full"));
  const items = plan(project), [w, h] = workResolution(project.settings, kind), s = project.settings;
  const out = []; let prev = "";
  for (const it of items) {
    const i = it.index, seg = project.segments[i];
    const src = seg.source, srcA = src ? project.assets.find((a) => a.id === src.asset) || {} : null;
    const sd = src ? [srcA.id, ...assetKf(srcA), src.in, src.denoise] : null;
    // swap_expand / feather / fill_holes / temporal_expand change the pasted pixels (h3s_core.segment_keys
    // carries them as "swapcfg"), so the UI status has to see them too.
    const swapSig = src?.swap ? [["swap", "guide_latent_v1", src.keep_audio !== false, src.swap_lora, src.swap_lora_strength,
      ...(src.swap_mask ? [["person_mask_v1", src.swap_mask]] : []),
      ["swapcfg", s.swap_expand, s.swap_feather, s.swap_fill_holes, s.swap_temporal_expand]]] : [];
    const km = kfMode(project, seg), kfa = kfAssets(project, seg);   // v6h «Кадры»: mode + frame files in the sig
    const vr = isFootage(seg) || km !== "t2v" ? [] : videoRefs(project, seg).slice(0, MAX_REF_VIDEOS).map((a) => [a.id, ...assetKf(a)]);
    const lhTotal = kind === "full" && s.final_mode === "luna" ? Math.max(2, Math.trunc(Number(passParams(project, i, kind).steps) || 2)) : null;
    const lh = lhTotal !== null ? lowhighParams(s, lhTotal) : null;
    const lhAuto = lh ? Math.max(1, Math.min(lhTotal - 1, Math.floor(lhTotal * 2 / 3 + 0.5))) : null;
    const lhSig = lh && (lh[0] !== lhAuto || lh[1] !== 0.60 || lh[2] !== 0.65) ? [["lowhigh", ...lh]] : [];
    if (lh && s.high_sigma_schedule === "karras7") lhSig.push(["high_sigma_ab", "karras7"]);
    if(kind==="draft"&&s.final_mode==="refine"&&s.segmented_refine&&s.segmented_palette_anchor&&s.segmented_palette_strength>0)lhSig.push(["segmented_palette_v1",s.segmented_palette_strength]);
    if(scenePaletteStrength(s)>0&&!seg.source&&km==="t2v")lhSig.push(["scene_palette_v1",scenePaletteStrength(s)]);
    if(lh&&["clean","tiled"].includes(s.high_mode))lhSig.push(["high_refine_v1",s.high_mode,...(s.high_mode==="tiled"?motionTiles(s):[])]);
    if(it.overlap&&["lf_protected","lf_guide"].includes(s.continuation_method)&&["balanced","safe"].includes(seg.lf_auto_profile))lhSig.push(["lf_auto_v1",seg.lf_auto_profile,it.overlap]);
    const sig = isFootage(seg) ? fnv(JSON.stringify(["footage", w, h, it.frames, sd])) : fnv(JSON.stringify([w, h, it.frames, it.overlap, composePrompt(project, i), s.negative || "",
      (km !== "t2v" ? [] : orderedRefs(project, seg)).map((a) => [a.id, ...assetKf(a)]), passParams(project, i, kind), !!s.lock_overlap,
      continuityPicture(project, i), s.ref_size, segmentTrack(project, it), audioRefs(project, seg).map((a) => [a.id, assetKf(a)[0] || ""]).slice(0, MAX_REF_AUDIOS),
      it.link === "extend" && i > 0 ? prev : "", it.link === "extend" && i > 0 && it.overlap ? [audioLockOverlap(project), audioLockOverlap(project) ? 4 : 3, Math.round(Math.min(Number(s.audio_context_sec || 0), AUDIO_CONTEXT_MAX) * 100) / 100] : segmentTrack(project, it).length ? [false, 3] : 0].concat(["protected", "h3studio", "lf_protected", "lf_guide", "lf_av_tail", "lf_audio_tail", "lf_pi_protected", "lf_pi_guide"].includes(s.continuation_method) && it.link === "extend" && i > 0 && it.overlap ? [["handover", ({protected:"protected_v1",h3studio:"h3studio_lab_tone_bridge_v3",lf_protected:"lf_native_protected_v1",lf_guide:"lf_native_guide_v1",lf_av_tail:"lf_av_tail_39_v1",lf_audio_tail:"lf_native_guide_audio_tail_39_v1",lf_pi_protected:"lf_pi_protected_v1",lf_pi_guide:"lf_pi_guide_v1"})[s.continuation_method]]] : [], it.link === "extend" && i > 0 && it.overlap && Number(s.video_ramp_frames) ? [["vramp", Number(s.video_ramp_frames)]] : [], sd ? [["src", sd]] : [], vr.length ? [["vrefs", vr]] : [], km === "t2v" && cardKey(project, seg).length ? [["cards", cardKey(project, seg)]] : [], km !== "t2v" ? [["kf", km, ...kfa.map((a) => (a ? [a.id, ...assetKf(a)] : null)), ...kfFitKey(project)]] : [], presetFingerprint(segmentPreset(project, i), false) ? [["mp", presetFingerprint(segmentPreset(project, i), false)]] : [], lhSig, s.piflow_steps ? [["piflow", s.piflow_steps, s.piflow_steps === 4 ? (s.piflow_lora4 || "") : (s.piflow_lora2 || "")]] : [], s.self_anchor_voice === true && kind === "full" && km === "t2v" && it.link === "extend" && i > 0 ? [["self_voice", "first_voice_ref_v1"]] : [], ctlSig(project, it), swapSig, motionKey(project,items,i,kind).length?[["motion_v1",motionKey(project,items,i,kind)]]:[], [["accel_v1",accelKey(s)]], motionKey(project,items,i,kind).some(x=>x[0]==="latent_norm_v1")?[["norm_ref_v1",out[0]]]:[], motionKey(project,items,i,kind).some(x=>x[0]==="pi_scene_ref_v1"||(x[0]==="pi_context_prepare_v1"&&(x[1]==="color_anchor"||(x[1].startsWith("freq_anchor_")||x[1].startsWith("local_anchor_")))))?[["pi_anchor_ref_v1",out[piSceneStart(items,i-1)]]]:[], motionKey(project,items,i,kind).some(x=>x[0]==="ld_motion_v1"&&x[x.length-1])?[["ld_anchor_ref_v1",out[piSceneStart(items,i-1)]]]:[])));
    const fsig = seg.freeze ? (seg.freeze.sig || "F" + seg.freeze.key) : chainPin(seg, kind, sig);   // frozen: fixed, so what follows stays valid
    out.push(fsig); prev = fsig;
  }
  return out;
}

/** Final from the draft: draft sig + refine settings + previous final (footage as is / frozen: one-pass sig). */
function refineSigs(project, draft, full) {
  const s = project.settings, items = plan(project), rp = [s.refine_sigma, s.upscale_method, resolution(s)].concat(refineExtra(s));
  rp.push(["accel_v1",accelKey(s)]);
  if(s.ultraframe_mode==="3+1" && s.upscale_model && s.upscale_model!=="h3_upscaler_lms_v0.1.safetensors")rp.push(["ultraframe_upscaler_v1",s.upscale_model]);
  if(s.ld_refine_independent)rp.push(["ld_independent_refine_v1"]);
  if(s.chain_tiled)rp.push(["chain_tiled_v1",...motionTiles(s)]);
  if(s.segmented_refine){
    rp.push(["segmented_hires_v1",s.segmented_window_sec,s.segmented_overlap_frames,s.segmented_tone_strength,s.segmented_vae_tiled,s.segmented_vae_overlap]);
    if(s.segmented_palette_anchor&&s.segmented_palette_strength>0)rp.push(["segmented_palette_v1",s.segmented_palette_strength]);
  }
  if (s.refine_schedule_mode === "basic") rp.push(["basic_scheduler", Number(s.refine_denoise ?? 0.30), "sample_custom_v1"]);
  if (s.refine_identity_images) rp.push(["refine_identity_picture_v1"]);
  // mirror of h3s_core._refine_keys: a non-empty refine prompt is part of the refine result
  if ((s.refine_prompt || "").trim()) rp.push(["refine_prompt_v1", s.refine_prompt.trim()]);
  if (Number(s.refine_seed ?? -1) >= 0) rp.push(["refine_seed_v1", Number(s.refine_seed)]);
  const out = []; let prev = "";
  items.forEach((it, j) => {
    const seg = project.segments[it.index];
    const refineSeed = seg.overrides && Object.prototype.hasOwnProperty.call(seg.overrides, "refine_seed") ? [["refine_seed_override", Number(seg.overrides.refine_seed)]] : [];
    const ck=s.ld_refine_independent?[]:motionKey(project,items,it.index,"refine").filter(x=>["context_carry_v1","latent_norm_v1","ld_motion_v1"].includes(x[0]));
    const extra=ck.length?[["context_refine_v1",ck]]:[];
    const split = refineLoraKey(segmentPreset(project, it.index));
    if (split.length) extra.push(["refine_loras_v1", split]);
    if(scenePaletteStrength(s)>0&&!seg.source&&kfMode(project,seg)==="t2v")extra.push(["scene_palette_v1",scenePaletteStrength(s)]);
    if(s.segmented_refine)extra.push(["window_pass_params_v1",passParams(project,it.index,"refine")]);
    if(ck.some(x=>x[0]==="latent_norm_v1"))extra.push(["norm_ref_v1",out[0]]);
    if(ck.some(x=>x[0]==="ld_motion_v1"&&x[x.length-1]))extra.push(["ld_anchor_ref_v1",out[piSceneStart(items,it.index-1)]]);
    const sig = seg.freeze || isFootage(seg) ? full[j] : chainPin(seg, "refine", fnv(JSON.stringify(["refine", draft[j], rp, passParams(project, it.index, "refine").steps, it.link === "extend" && it.index > 0 && !s.ld_refine_independent ? prev : "", ...refineSeed,...extra])));
    out.push(sig); prev = sig;
  });
  return out;
}

export function fmtTime(sec) {
  if (!isFinite(sec)) return "–";
  sec = Math.max(0, sec);
  const m = Math.floor(sec / 60), s = sec - m * 60;
  return `${m}:${s.toFixed(1).padStart(4, "0")}`;
}

export function fmtDur(sec) {
  if (!isFinite(sec) || sec < 0) return "–";
  if (sec < 60) return T("{0} с", Math.round(sec));
  const m = Math.floor(sec / 60), s = Math.round(sec % 60);
  if (m < 60) return T("{0} мин {1} с", m, s.toString().padStart(2, "0"));
  return T("{0} ч {1} мин", Math.floor(m / 60), m % 60);
}

export function newId(prefix = "") {
  return prefix + Date.now().toString(36).slice(-5) + Math.random().toString(36).slice(2, 7);
}


// ---------------------------------------------------------------- «Участок» (mirror of h3s_core)
export function normalizeRegion(r, i = 0) {
  const src = {}; for (const k of Object.keys(DEFAULT_REGION)) if (k in r) src[k] = r[k];
  const rg = merge(DEFAULT_REGION, src);
  rg.id = String(rg.id || `r${i + 1}`);
  rg.name = String(rg.name || "");
  rg.start = Math.max(0, Math.trunc(num(rg.start, 0)));
  rg.end = Math.max(0, Math.trunc(num(rg.end, 0)));
  if (rg.end <= rg.start) return null;
  for (const k of ["head", "tail"]) { const v = rg[k] == null ? NaN : Math.trunc(Number(rg[k])); rg[k] = Number.isFinite(v) ? Math.max(-1, Math.min(MAX_OVERLAP_BLOCKS, v)) : -1; }
  rg.native_edit = rg.native_edit === true;
  rg.bridge_retry = rg.native_edit && rg.bridge_retry === true;
  rg.keep_audio = rg.keep_audio === true;
  rg.prompt = String(rg.prompt || "");
  rg.refs = (Array.isArray(rg.refs) ? rg.refs : []).map(String);
  rg.cards = normalizeCardRefs(rg.cards);
  rg.seed = Math.max(0, Math.trunc(num(rg.seed, 0)));
  rg.takes = (Array.isArray(rg.takes) ? rg.takes : []).filter((t) => t && typeof t === "object" && !Array.isArray(t) && t.key).slice(-MAX_TAKES);
  rg.active_take = rg.active_take === null || rg.active_take === undefined ? null : String(rg.active_take);
  rg.upscale = normalizeUpscale(rg.upscale);
  return rg;
}

export function sceneChains(items) {
  const out = [];
  for (const it of items) {
    if (!out.length || !(it.index && it.overlap)) out.push([it.start, it.end, it.index, it.index]);
    else { out[out.length - 1][1] = it.end; out[out.length - 1][3] = it.index; }
  }
  return out;
}

export function regionBlocks(project, region, key) {
  let v = Math.trunc(Number(region[key] ?? -1));
  if (!(v >= 0)) v = Math.trunc(Number(project.settings.overlap_blocks || 0));
  return Math.max(0, Math.min(MAX_OVERLAP_BLOCKS, v));
}

const pyRound = (x) => Math.floor(x + 0.5);

/** Sampling window of a region (see h3s_core.region_window). */
export function regionWindow(project, region, items = null) {
  items = items || plan(limitedProject(project));
  const out = { error: "", warnings: [] };
  const st = Math.trunc(region.start), en = Math.trunc(region.end);
  const ch = sceneChains(items).find((c) => c[0] <= st && st < c[1]);
  if (!ch || en > ch[1] + 8) return bridgeWindow(project, region, items);   // starts in a gap / crosses a join
  const [cs, ce, i0, i1] = ch;
  const K = Math.floor((ce - cs - 5) / 17);
  let a = cs + 17 * Math.min(K, Math.max(0, pyRound((st - cs) / 17)));
  let toEnd = en >= ce - 8, b;
  if (toEnd) { b = ce; a = Math.min(a, ce - 22); }
  else {
    b = cs + 17 * Math.min(K, Math.max(0, pyRound((en - cs) / 17)));
    if (b < a + 17) b = a + 17;
    if (b > cs + 17 * K) { b = ce; toEnd = true; a = Math.min(a, ce - 22); }
  }
  a = Math.max(cs, a);
  const oh = Math.min(regionBlocks(project, region, "head"), Math.floor((a - cs) / 17));
  const ws = a - 17 * oh;
  let ot, we;
  if (toEnd) { ot = 0; we = ce; }
  else { ot = Math.min(regionBlocks(project, region, "tail"), Math.floor((ce - 5 - b) / 17)); we = b + 17 * ot + 5; }
  const frames = we - ws;
  Object.assign(out, { chain: [cs, ce], i0, i1, ws, a, b, we, frames, head: a - ws, tail: we - b, head_blocks: oh, tail_blocks: ot, to_end: toEnd,
    lat0: Math.floor(5 * (ws - cs) / 17), latent_t: latentT(frames), seg: markerSegment(items, a),
    segs: items.filter((it) => it.start < we && it.end > ws).map((it) => it.index) });
  if (frames > MAX_FRAMES) out.error = T("окно {0} кадров длиннее максимума {1} — выделите участок короче", frames, MAX_FRAMES);
  if (a === cs) out.warnings.push(T("участок у начала сцены — без контекста до него"));
  if (toEnd) out.warnings.push(T("участок до конца сцены — без контекста после него"));
  if (frames < TRAINED_MIN_FRAMES || frames > TRAINED_MAX_FRAMES) out.warnings.push(T("окно {0} кадров ({1} с) вне обучающего диапазона H3 {2}–{3}", frames, (frames / FPS).toFixed(1), TRAINED_MIN_FRAMES, TRAINED_MAX_FRAMES));
  return out;
}

/** Mirror of h3s_core.span_kind: region (inside a shot) · bridge (across a cut / gap) · prologue · extension. */
export function spanKind(w) {
  if (!w || w.mode !== "bridge") return "region";
  if (!w.head) return "prologue";
  if (w.to_end && !w.tail_blocks) return "extension";
  return "bridge";
}
export const SPAN_NAMES = { region: T("Участок"), bridge: T("Мост"), prologue: T("Пролог"), extension: T("Продолжение") };
export const SPAN_HELP = {
  region: T("перегенерация внутри сцены: контекст до и после — из той же сцены"),
  bridge: T("через склейку / промежуток: хвост сцены до и начало следующей — контекст, середина генерируется"),
  prologue: T("контекста до нет, только последующий — генерация подводит к следующей сцене"),
  extension: T("контекста после нет, только предыдущий — генерация продолжает сцену"),
};

/** Mirror of h3s_core.level_lock_frames (0 = off). */
export function levelLockFrames(project) {
  const s = project.settings;
  if (s.level_lock === false) return 0;
  return Math.round(Math.min(48, Math.max(2, Number(s.level_lock_frames ?? 12) || 12)));
}

/** Mirror of h3s_core.bridge_window: a span over a cut / gap (head = end of the shot before, tail = start of the next). */
export function bridgeWindow(project, region, items = null) {
  items = items || plan(limitedProject(project));
  const out = { error: "", warnings: [], mode: "bridge" };
  const st = Math.trunc(region.start), en = Math.trunc(region.end), chains = sceneChains(items);
  if (!items.length || en <= st) { out.error = T("пустой участок"); return out; }
  const total = items[items.length - 1].end;
  const chA = chains.find((c) => c[0] <= st && st < c[1]) || null;
  let chB = chains.find((c) => c[0] <= en && en < c[1]) || null;
  if (chA && chB && chA === chB) chB = null;
  let a, oh;
  if (chA) { a = Math.min(chA[0] + 17 * Math.max(0, Math.floor((st - chA[0]) / 17)), chA[1]); oh = Math.min(regionBlocks(project, region, "head"), Math.floor((a - chA[0]) / 17)); }
  else { a = Math.max(0, st); oh = 0; }
  const ws = a - 17 * oh;
  const m = Math.max(1, Math.ceil((Math.min(en, total) - a) / 17)), b = a + 17 * m;
  let ot = 0;
  if (chB && b >= chB[0]) ot = Math.max(0, Math.min(regionBlocks(project, region, "tail"), Math.floor((chB[1] - 5 - b) / 17)));
  const toEnd = ot === 0, we = b + 17 * ot + 5;
  if (we > total) { out.error = T("участок выходит за конец таймлайна — добавьте промежуток или отрезок после него"); return out; }
  const frames = we - ws, segs = items.filter((it) => it.start < we && it.end > ws).map((it) => it.index);
  const ms = markerSegment(items, a);
  Object.assign(out, { chain: [ws, we], i0: segs[0] ?? 0, i1: segs[segs.length - 1] ?? 0, ws, a, b, we, frames, head: a - ws, tail: we - b,
    head_blocks: oh, tail_blocks: ot, to_end: toEnd, lat0: 0, latent_t: latentT(frames), seg: ms >= 0 ? ms : (segs[0] ?? 0), segs,
    gaps: items.filter((it) => it.gap && ws < it.start && it.start <= we).map((it) => [it.index, it.gap]) });
  if (!segs.length) out.error = T("под участком нет отрезков");
  else if (frames > MAX_FRAMES) out.error = T("окно {0} кадров длиннее максимума {1} — выделите участок короче", frames, MAX_FRAMES);
  if (oh === 0) out.warnings.push(T("без контекста до участка (пролог / заполнение)"));
  if (toEnd) out.warnings.push(T("без контекста после участка (продление)"));
  if (frames < TRAINED_MIN_FRAMES || frames > TRAINED_MAX_FRAMES) out.warnings.push(T("окно {0} кадров ({1} с) вне обучающего диапазона H3 {2}–{3}", frames, (frames / FPS).toFixed(1), TRAINED_MIN_FRAMES, TRAINED_MAX_FRAMES));
  return out;
}

export function regionPrompt(project, region) {
  const text = [project.settings.prompt || "", region.prompt || ""].map((t) => t.trim()).filter(Boolean).join("\n");
  const cl = cardPhrases(cardLabels(project, region, null, true, true), text);
  return (text && cl.length ? text + "\n" : text) + cl.join("\n");
}

/** v6m: the lock clips a region hears, windowed to [ws, we) (mirror of h3s_core.region_track). All clips inside:
 *  the old form (lockClips), so old signatures stay valid. */
export function regionTrack(project, win) {
  const lc = lockClips(project); if (!lc.length) return lc;
  const t0 = win.ws / FPS, t1 = win.we / FPS;
  if (audioWindows(project).every(([, st, , ln]) => st >= t0 - 1e-9 && ln !== null && st + ln <= t1 + 1e-9)) return lc;
  return segmentTrack(project, { start: win.ws, end: win.we });
}
/** Editor signature of a region take (staleness): the window, its source clips' sigs, prompt, refs, params. */
export function regionSig(project, region, kind = null) {
  project = limitedProject(project);
  kind = kind || runKind(project.settings);
  const win = regionWindow(project, region); if (win.error) return "";
  const br = win.mode === "bridge";
  if (br && kind === "refine") kind = "full";
  const sigs = baseSigs(project, kind === "full" && br ? runKind(project.settings) : kind), cs = win.chain[0];
  const p = passParams(project, Math.max(0, win.seg), kind); p.seed = region.seed | 0;
  return fnv(JSON.stringify(["region", kind, br ? [win.ws, win.a, win.b, win.we, win.gaps, levelLockFrames(project)] : 0, win.ws - cs, win.a - cs, win.b - cs, win.we - cs, win.to_end, win.segs.map((i) => sigs[i] || ""),
    regionPrompt(project, region), project.settings.negative || "", orderedRefs(project, { refs: region.refs || [] }).map((a) => [a.id, ...assetKf(a)]), p,
    Math.round(Math.min(Number(project.settings.audio_context_sec || 0), AUDIO_CONTEXT_MAX) * 100) / 100, regionTrack(project, win)].concat(cardKey(project, region).length ? [["cards", cardKey(project, region)]] : [], region.keep_audio === true ? [["keep_audio", true]] : [], region.native_edit === true ? [["native_edit", region.bridge_retry===true&&win.mode==="bridge"?2:1]] : [])));
}
