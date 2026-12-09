import assert from "node:assert/strict";
import { installSettings } from "../web/js/h3s_settings.js";

class Editor {}
installSettings(Editor, { C: { GLOBAL_KEYS: [] }, h: () => ({}), ICON: {} });
const e = new Editor();
const messages = [];
const saved = [];
e.toast = (message, error = false) => messages.push({ message, error });
e.p = {
  id: "test-project",
  segments: [],
  settings: {
    settings_scope: "global", model_preset: "keep-model", loras: ["keep-lora"],
    aspect: "9:16", megapixels: 0.5, final_mode: "full",
    steps: 8, cfg: 1, sampler: "euler", scheduler: "beta57",
    draft_steps: 8, draft_sampler: "euler", refine_steps: 3,
    refine_schedule_mode: "basic", // a saved choice must survive switching to two passes
    accel: { attention: "kitchen", veda: false },
  },
};
e.mutate = (fn) => fn(e.p);
e.host = {
  get: async () => ({ presets: saved }),
  call: async (_url, { action, id, name, settings }) => {
    const i = saved.findIndex((p) => p.id === id);
    if (action === "save") {
      const item = { id: id || "preset-a", name, settings };
      if (i >= 0) saved[i] = item; else saved.push(item);
      return { presets: [...saved], id: item.id };
    }
    if (action === "rename" && i >= 0) saved[i].name = name;
    if (action === "delete" && i >= 0) saved.splice(i, 1);
    return { presets: [...saved], id };
  },
};
const snap = e.generationPresetSnapshot();
assert.equal(snap.steps, 8);
assert.deepEqual(snap.accel, { attention: "kitchen", veda: false });
assert(!("model_preset" in snap), "A generation preset must not modify the user's model");
assert(!("loras" in snap), "LoRA configuration is independent");
await e.loadGenerationPresets();
await e.changeGenerationPreset("save", "", "Euler 8");
assert.equal(saved.length, 1);
assert.equal(saved[0].name, "Euler 8");
e.p.settings.steps = 24;
e.p.settings.model_preset = "different-model";
e.applySavedGenerationPreset("preset-a");
assert.equal(e.p.settings.steps, 8);
assert.equal(e.p.settings.model_preset, "different-model");
assert.equal(e.p.settings.settings_scope, "project", "Preset applies only to current project");
await e.changeGenerationPreset("rename", "preset-a", "Euler 8 v2");
assert.equal(saved[0].name, "Euler 8 v2");
await e.changeGenerationPreset("delete", "preset-a");
assert.equal(saved.length, 0);
e.chooseGenerationMode("two");
assert.equal(e.pendingGenerationMode(), "two");
assert.equal(e.p.settings.final_mode, "full", "Choosing a mode must not change settings before Apply");
e.applyGenerationMode();
assert.equal(e.p.settings.final_mode, "refine");
assert.equal(e.p.settings.refine_schedule_mode, "basic");
assert.equal(e.pendingGenerationMode(), null);
assert.equal(e.p.settings.settings_scope, "project");
const selectedAccel = { attention: "kitchen", veda: true, spark: true, teacache: true, compile: false, sparse: true, spark_topk: .37 };
e.p.settings.accel = structuredClone(selectedAccel);
e.p.settings.res_mode = "custom";
e.p.settings.width = 960;
e.p.settings.height = 544;
for (const [mode, expected, t] of [["pi2", 2, 0.930], ["pi4", 4, 0.960]]) {
  e.chooseGenerationMode(mode);
  assert.equal(e.pendingGenerationMode(), mode);
  e.applyGenerationMode();
  assert.equal(e.p.settings.final_mode, "full");
  assert.equal(e.p.settings.piflow_steps, expected);
  assert.equal(e.p.settings.steps, expected);
  assert.equal(e.p.settings.cfg, 1);
  assert.equal(e.p.settings.sampler, "euler");
  assert.equal(e.p.settings.scheduler, "simple");
  assert.equal(e.p.settings.model_preset, "different-model", "pi-H3 must never change the model silently");
  assert.deepEqual(e.p.settings.accel, selectedAccel, "pi-H3 must preserve the user's attention and all acceleration settings");
  assert.equal(e.p.settings.width, 960);
  assert.equal(e.p.settings.height, 544);
  assert.equal(t, expected === 2 ? 0.930 : 0.960);
}
assert.equal(e.p.settings.continuation_method, "overlap");
assert.equal(e.p.settings.context_carry, "latent");
assert.equal(e.p.settings.lock_overlap, false);
assert.equal(e.p.settings.piflow_reencode_overlap, true);
assert.equal(e.p.settings.pi_scene_ref, true);
assert.equal(e.p.settings.pi_context_prepare, "off");
assert.equal(e.p.settings.latent_norm, "off");
assert.equal(e.p.settings.continuity_ref, false);
assert.equal(e.p.settings.piflow_max_t, .96);
assert.equal(e.p.settings.piflow_final_scale, .60);
assert.equal(e.p.settings.ld_context, "off");
assert.equal(e.p.settings.pi_masked_hold, false);
e.p.settings.latent_norm = "texture";
e.p.settings.ld_context = "shifted";
e.p.settings.lock_overlap = true;
e.p.settings.piflow_reencode_overlap = false;
e.p.settings.pi_scene_ref = false;
e.p.settings.pi_context_prepare = "history_first";
e.setPiSteps(4);
assert.deepEqual(e.p.settings.accel, selectedAccel, "Step switch must preserve acceleration");
assert.equal(e.p.settings.model_preset, "different-model");
assert.equal(e.p.settings.width, 960);
assert.equal(e.p.settings.height, 544);
assert.equal(e.p.settings.latent_norm, "off");
assert.equal(e.p.settings.ld_context, "off");
assert.equal(e.p.settings.lock_overlap, false);
assert.equal(e.p.settings.piflow_reencode_overlap, true);
assert.equal(e.p.settings.pi_scene_ref, true);
assert.equal(e.p.settings.pi_context_prepare, "off");
assert.equal(e.p.settings.latent_norm, "off");
const pipreset = e.generationPresetSnapshot();
assert.equal(pipreset.context_carry, "latent");
assert.equal(pipreset.continuation_method, "overlap");
assert.equal(pipreset.lock_overlap, false);
assert.equal(pipreset.piflow_steps, 4);
assert.equal(pipreset.piflow_reencode_overlap, true);
assert.equal(pipreset.pi_scene_ref, true);
e.chooseGenerationMode("full");
e.applyGenerationMode();
assert.equal(e.p.settings.piflow_steps, 0, "Normal one-stage rendering disables the DWD adapter");
assert(messages.every((m) => !m.error), "All preset actions should succeed");
console.log("Generation presets, pi-H3 mode confirmation and scope: PASS");

// Hidden features remain available internally; opening a legacy project is non-mutating.
e.p.settings.piflow_steps = 4;
e.p.settings.final_mode = "full";
e.p.segments = [{ overlap_blocks: -3 }, { overlap_blocks: 1 }];
const legacy = structuredClone(e.p);
e.chooseGenerationMode("two");
assert.deepEqual(e.p, legacy, "Previewing the ordinary mode must not migrate the legacy project");
e.cancelGenerationMode();
assert.deepEqual(e.p, legacy, "Cancel preserves legacy settings and timeline");
e.chooseGenerationMode("two");
e.applyGenerationMode();
assert.equal(e.p.settings.piflow_steps, 0);
assert.equal(e.p.settings.final_mode, "refine");
assert.equal(e.p.segments[0].overlap_blocks, -1);
assert.equal(e.p.segments[1].overlap_blocks, 1);
e.p.settings.piflow_steps = 4;
e.applyErosProfile(false);
assert.equal(e.p.settings.piflow_steps, 0, "Eros recipe must explicitly turn pi off");
console.log("Legacy pi exit and Eros profile: PASS");

// Eros replaces the visible Low/High mode, without mutating saved legacy projects on open.
for(const legacy of [{final_mode:"luna",segmented_refine:false},{final_mode:"refine",segmented_refine:true}]){
  Object.assign(e.p.settings,legacy,{refine_seed:12345,refine_identity_images:true,refine_prompt:"preserve my prompt"});
  const before=structuredClone(e.p);
  e.chooseGenerationMode("eros");
  assert.deepEqual(e.p,before);
  e.cancelGenerationMode();assert.deepEqual(e.p,before);
  e.chooseGenerationMode("eros");e.applyGenerationMode();
  const g=e.p.settings;
  assert.equal(g.final_mode,"refine");assert.equal(g.segmented_refine,false);
  assert.equal(g.draft_steps,8);assert.equal(g.refine_steps,3);
  assert.equal(g.draft_scale,.55);assert.equal(g.refine_denoise,.30);
  assert.equal(g.refine_schedule_mode,"basic");assert.equal(g.draft_sampler,"lcm");assert.equal(g.refine_sampler,"lcm");assert.equal(g.refine_scheduler,"linear_quadratic");
  assert.equal(g.accel.sparse,true);assert.equal(g.accel.sparse_method,"sla");assert.equal(g.accel.sparse_keep,13);assert.equal(g.accel.sparse_start,.2);assert.equal(g.accel.attention,"kitchen");assert.equal(g.accel.veda,false);
  assert.equal(g.model_preset,before.settings.model_preset);assert.equal(g.width,before.settings.width);
  assert.equal(g.refine_seed,12345);assert.equal(g.refine_prompt,"preserve my prompt");
}
e.p.settings.segmented_refine=true;e.chooseGenerationMode("full");e.applyGenerationMode();
assert.equal(e.p.settings.segmented_refine,false);assert.equal(e.p.settings.final_mode,"full");
console.log("Eros main and archive migration: PASS");

e.applyErosFast();
assert.equal(e.p.settings.draft_steps,4);
assert.equal(e.p.settings.refine_steps,2);
assert.equal(e.p.settings.sampler,"lcm");
assert.equal(e.p.settings.draft_sampler,"lcm");
assert.equal(e.p.settings.draft_scheduler,"simple");
assert.equal(e.p.settings.refine_sampler,"lcm");
assert.equal(e.p.settings.refine_scheduler,"linear_quadratic");
assert.equal(e.p.settings.accel.sparse,true);
assert.equal(e.p.settings.accel.sparse_method,"sla");
assert.equal(e.p.settings.accel.sparse_keep,13);
assert.equal(e.p.settings.accel.sparse_start,.2);
assert.equal(e.p.settings.accel.attention,"kitchen");
console.log("Original Eros and separate fast comparison: PASS");

const priorModel=e.p.settings.model_preset;
for(const [mode,steps] of [["ultra3",3],["ultra2",2]]){
  const before=JSON.stringify(e.p.settings);
  e.chooseGenerationMode(mode);
  assert.equal(JSON.stringify(e.p.settings),before);
  e.applyGenerationMode();
  assert.equal(e.p.settings.ultraframe_mode,steps+"+1");
  assert.equal(e.p.settings.draft_steps,steps);
  assert.equal(e.p.settings.refine_steps,1);
  assert.equal(e.p.settings.model_preset,priorModel);
  assert.equal(e.p.settings.upscale_model,"h3_upscaler_lms_v0.1.safetensors");
  assert.equal(e.generationPresetSnapshot().ultraframe_mode,steps+"+1");
}
e.chooseGenerationMode("full");e.applyGenerationMode();
assert.equal(e.p.settings.ultraframe_mode,"");
console.log("UltraFrame mode selection and generation preset: PASS");
