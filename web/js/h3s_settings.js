import { T, langSetting, setLangSetting } from "./h3s_i18n.js";
import { labFx } from "./lab/fx.js";   // H3ZeroStudio Lab
import { allThemes, themeSetting, applyTheme, loadPluginThemes, themeWarnings, DEFAULT_THEME } from "./h3s_theme.js";
import { uiBlurEnabled, applyUiBlur, DEFAULT_UI_BLUR } from "./h3s_ui_blur.js";
import { DEFAULT_UI_SCALE } from "./h3s_ui_scale.js";
// Generation-only snapshots: checkpoints, LoRA stacks, characters and project content are never overwritten.
// PI4 working mode intentionally leaves model selection, acceleration and canvas untouched.
const PI4_WORKING = {
  "quality": "final",
  "final_mode": "full",
  "piflow_steps": 4,
  "steps": 4,
  "cfg": 1,
  "denoise": 1,
  "sampler": "euler",
  "scheduler": "simple",
  "sigmas": "",
  "shift_video": 12,
  "shift_audio": 3,
  "piflow_max_t": 0.96,
  "piflow_final_scale": 0.6,
  "piflow_lora4": "pi_h3_4step_dwd_adapter_int8_convrot.safetensors",
  "continuation_method": "overlap",
  "context_carry": "latent",
  "lock_overlap": false,
  "overlap_blocks": 1,
  "continuity_ref": false,
  "level_lock": true,
  "audio_seam_lock": true,
  "audio_context_sec": 1,
  "self_anchor_voice": false,
  "latent_norm": "off",
  "latent_norm_alpha": 1,
  "anchor": 0,
  "piflow_reencode_overlap": true,
  "legacy_continuation": false,
  "pi_masked_hold": false,
  "pi_hold_denoise": 0,
  "pi_dynamic_mask": false,
  "pi_context_prepare": "off",
  "pi_audio_guide_only": false,
  "pi_nondwd": false,
  "pi_scene_ref": true,
  "ld_context": "off",
  "ld_audio_frames": 96,
  "ld_shift_blocks": 1,
  "ld_anchor_strength": 0,
  "ld_refine_independent": false,
  "motion_masked_hold": false,
  "motion_drop": false,
  "motion_sparse_after": 0,
  "motion_decode_context": 0,
  "motion_disk_decode": false,
  "chain_tiled": false,
  "video_ramp_frames": 0,
  "draft_from_final": false
};
const GENERATION_PRESET_FIELDS = ("quality piflow_max_t piflow_final_scale continuation_method context_carry lock_overlap overlap_blocks continuity_ref level_lock audio_seam_lock audio_context_sec self_anchor_voice latent_norm latent_norm_alpha anchor legacy_continuation pi_masked_hold pi_hold_denoise pi_dynamic_mask pi_context_prepare pi_audio_guide_only pi_nondwd pi_scene_ref motion_masked_hold  motion_sparse_after motion_decode_context motion_disk_decode chain_tiled video_ramp_frames draft_from_final ld_context ld_audio_frames ld_shift_blocks ld_anchor_strength ld_refine_independent piflow_steps piflow_lora2 piflow_lora4 piflow_reencode_overlap aspect res_mode ratio image_ratio megapixels width height " +
  "steps cfg denoise sampler scheduler sigmas shift_video shift_audio final_mode ultraframe_mode " +
  "codecopsd_enabled codecopsd_drop scene_palette_anchor scene_palette_strength segmented_palette_anchor segmented_palette_strength segmented_refine segmented_draft_mp segmented_window_sec segmented_overlap_frames segmented_tone_strength segmented_vram_gb segmented_vae_tiled segmented_vae_overlap " +
  "draft_scale draft_steps draft_cfg draft_sampler draft_scheduler draft_sigmas " +
  "refine_steps refine_cfg refine_sampler refine_scheduler refine_sigmas refine_seed refine_sigma " +
  "refine_schedule_mode refine_denoise refine_identity_images upscale_method upscale_model " +
  "lowhigh_low_steps lowhigh_scale lowhigh_denoise high_sigma_schedule high_mode tile_width tile_height tile_overlap_x tile_overlap_y unload_text_encoder chain_tiled motion_tile_vram accel memsave vram_headroom_gb").split(" ");
// «Настройки»: the rarely changed, set-once settings in their own rail tab — generation stages (1 / 2) with the
// parameters of each stage, upscale, extension and audio seams, cache, live preview, logging and the status of
// the models. They are global (stored by the server in output/h3labstudio/_settings.json and shared by all
// projects); a project can keep its own instead (settings_scope = "project", the default of older projects so
// that opening them never changes their clips). Per-clip ✎ Черновик / ✦ Чистовик run one stage for one clip.
export function installSettings(Editor, { C, h, ICON }) {
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  Object.assign(Editor.prototype, {
    /** Build one settings chunk; on failure return an inline error card so the rest of the panel still paints. */
    _safeSection(label, fn) {
      try { return fn(); }
      catch (e) {
        console.error("[H3ZeroStudio] settings section", label, e);
        const msg = (e && (e.message || e.stack)) || String(e);
        return h("div", { class: "h3l-note err", style: { whiteSpace: "pre-wrap", margin: "8px 0" } },
          T("Секция «{0}» не отрисовалась: {1}", label, msg));
      }
    },
    /** Shared leftovers of older versions: preview (count, size, examples), then confirm. */
    async cleanUnused() {
      try {
        this.toast(T("Ищу неиспользуемые файлы…"));
        const r = await this.host.get("/h3lab/unused");
        if (!r.files) { this.toast(T("Неиспользуемых общих файлов нет")); return; }
        const mb = (r.bytes / 1048576).toFixed(1);
        if (!confirm(T("Удалить {0} общих файлов ({1} МБ) из input/h3labstudio и _thumbs?\nНи один сохранённый проект на них не ссылается.", r.files, mb)
          + T("\nПроекты, которые есть только внутри workflow (не в списке «Проекты»), не учитываются — откройте их сначала.\n\n") + r.sample.join("\n") + (r.files > r.sample.length ? "\n…" : ""))) return;
        const d = await this.host.call("/h3lab/unused/clean", {});
        this.toast(T("Удалено файлов: {0} ({1} МБ)", d.files, (d.bytes / 1048576).toFixed(1)));
      } catch (e) { this.toast(T("Не удалось: ") + (e.message || e), true); }
    },
    // ---------------------------------------------------------------- global settings
    async globLoad(force = false) {
      if (this._glob && !force) return this._glob;
      try { this._glob = (await this.host.get("/h3lab/settings"))?.settings || {}; } catch (e) { this._glob = this._glob || {}; }
      return this._glob;
    },
    globScope() { return this.p.settings.settings_scope === "global"; },
    globVals(st = this.p.settings) { const o = {}; for (const k of C.GLOBAL_KEYS) o[k] = st[k]; return o; },
    /** Silent settings change (no undo step): following the global settings is not an edit of the project. */
    setSettingsQuiet(vals) {
      this.p = C.normalizeProject({ ...this.p, settings: { ...this.p.settings, ...vals } });
      this.flushSave();
      if (this.root) this.renderAll();
    },
    /** On open / project switch: a «global» project takes the global values. The very first time (no global
     *  settings yet) the open project's settings become the global ones. */
    async globSync() {
      // the global draft mode is gone (stages replace it): a project saved in it opens as «2 этапа»
      if (this.p.settings.quality === "draft") this.setSettingsQuiet({ quality: "final", final_mode: "refine" });
      const pid = this.p.id, g = await this.globLoad();
      if (!this.root || this.p.id !== pid) return;
      // Only a freshly-created project has the pending auto marker in global
      // scope. Snapshot the inherited values; never write the shared defaults.
      if (this.globScope() && this.p.settings.accel?.hourglass_auto) {
        let caps=this.accelCaps();
        if (!caps.kitchen || !caps.veda || !caps.hourglass) {
          try { caps=(await this.host.options?.())?.accel||caps; } catch(e) {}
        }
        if (!this.root || this.p.id !== pid) return;
        const inherited={...this.p.settings,...g,accel:C.normalizeAccel(g.accel||{})};
        this.setSettingsQuiet({...g,...C.newProjectAcceleration(inherited,caps)});
        return;
      }
      if (!Object.keys(g).length) {
        if (this._globSeeded) return;
        this._globSeeded = true;
        await this.globPut(this.globVals(), true);
        if (!this.globScope()) this.setSettingsQuiet({ settings_scope: "global" });
        return;
      }
      if (!this.globScope()) return;
      const diff = {};
      for (const k of C.GLOBAL_KEYS) if (k in g && !same(g[k], this.p.settings[k])) diff[k] = g[k];
      if (!Object.keys(diff).length) return;
      const before = this.p.segments.map((_, i) => this.isStale(i));
      this.setSettingsQuiet(diff);
      const nowStale = this.p.segments.filter((s, i) => s.result && !before[i] && this.isStale(i)).length;
      if (nowStale) this.toast(T("Применены глобальные настройки ({0} парам.) — {1} клип(ов) устарели. «Только этот проект» в «Настройках» — оставить проекту свои", Object.keys(diff).length, nowStale), true,
        { label: T("Настройки"), fn: () => this.openSettings() });
    },
    async globPut(vals, replace = false) {
      this._glob = { ...(replace ? {} : this._glob || {}), ...vals };
      clearTimeout(this._globT);
      const send = async () => { try { const r = await this.host.call("/h3lab/settings", { settings: this._glob, replace: true }); if (r?.settings) this._glob = r.settings; } catch (e) { this.toast(T("Не удалось сохранить глобальные настройки: ") + (e.message || e), true); } };
      if (replace) return send();
      this._globT = setTimeout(send, 400);
    },
    /** A set-once setting changed in «Настройки»: the project, and the global settings if it follows them. */
    setOnce(k, v, opt) {
      this.mutate((p) => { p.settings[k] = v; }, opt);
      if (this.globScope() && C.GLOBAL_KEYS.includes(k)) this.globPut({ [k]: this.p.settings[k] });
    },
    /** Names and settings snapshots are stored by ComfyUI, not localStorage. */
    generationPresetSnapshot() {
      const st = this.p.settings, out = {};
      for (const k of GENERATION_PRESET_FIELDS) if (k in st) out[k] = JSON.parse(JSON.stringify(st[k]));
      return out;
    },
    refreshGenerationPresetPanel() {
      if (this._prefs) this.prefsRefresh();
      else if (this.root) this.renderLeft();
    },
    async loadGenerationPresets() {
      if (Array.isArray(this._generationPresets) || this._generationPresetsLoading) return;
      this._generationPresetsLoading = true;
      try {
        const r = await this.host.get("/h3lab/generation-presets");
        this._generationPresets = Array.isArray(r.presets) ? r.presets : [];
      } catch (e) {
        this._generationPresets = [];
        this.toast(T("Не удалось загрузить пресеты генерации: ") + (e.message || e), true);
      } finally {
        this._generationPresetsLoading = false;
        this.refreshGenerationPresetPanel();
      }
    },
    async changeGenerationPreset(action, id, name = "") {
      try {
        const r = await this.host.call("/h3lab/generation-presets", {
          action, id: id || "", name, ...(action === "save" ? { settings: this.generationPresetSnapshot() } : {}),
        });
        if (!Array.isArray(r.presets)) throw Error(T("Неверный ответ сервера"));
        this._generationPresets = r.presets;
        this._selectedGenerationPreset = action === "delete" ? "" : (r.id || id);
        this.toast(action === "delete" ? T("Пресет удалён") : action === "rename" ? T("Пресет переименован") : T("Параметры сохранены как пресет «{0}»", name));
        this.refreshGenerationPresetPanel();
      } catch (e) { this.toast(T("Не удалось сохранить пресет: ") + (e.message || e), true); }
    },
    applySavedGenerationPreset(id) {
      const item = (this._generationPresets || []).find((p) => p.id === id);
      if (!item || !item.settings) return;
      if (this.p.segments.some((s) => s.result) &&
        !confirm(T("Применить пресет «{0}»? Готовые отрезки останутся на диске, но при изменении параметров могут потребовать перегенерации.", item.name))) return;
      const vals = {};
      for (const k of GENERATION_PRESET_FIELDS) if (k in item.settings) vals[k] = JSON.parse(JSON.stringify(item.settings[k]));
      this._pendingGenerationMode = null;
      this.mutate((p) => {
        p.settings.settings_scope = "project";
        if (!Number(item.settings.piflow_steps)) this.leaveLegacyPi(p);
        Object.assign(p.settings, vals);
      });
      this.toast(T("Применён пресет «{0}» · только для этого проекта", item.name));
      this.refreshGenerationPresetPanel();
    },
    /** Explicitly leaving the legacy mode, never on project open/normalization. */
    leaveLegacyPi(p) {
      p.settings.ultraframe_mode="";
      if (C.SHOW_PI_EXPERIMENTS) return;
      p.settings.piflow_steps = 0;
      for (const seg of p.segments || []) {
        if (seg.overlap_blocks === -3) seg.overlap_blocks = -1;
      }
    },
    /** Mode pills are a preview. The project is changed only by the Apply button. */
    pendingGenerationMode() {
      const choice = this._pendingGenerationMode;
      return choice?.project === this.p.id ? choice.mode : null;
    },
    chooseGenerationMode(mode) {
      if (!["full", "two", "eros", "luna", "pi2", "pi4","ultra3"].includes(mode)) return;
      this._pendingGenerationMode = { project: this.p.id, mode };
      this.refreshGenerationPresetPanel();
    },
    cancelGenerationMode() {
      this._pendingGenerationMode = null;
      this.refreshGenerationPresetPanel();
    },
    applyGenerationMode() {
      const mode = this.pendingGenerationMode();
      if (!mode) return;
      this._pendingGenerationMode = null;
      this._setTab = "gen";
      if (mode==="ultra3"){
        this.mutate(p=>{
          p.settings.settings_scope="project";this.leaveLegacyPi(p);
          Object.assign(p.settings,{ultraframe_mode:"3+1",final_mode:"refine",quality:"final",cache:true,
            steps:4,draft_steps:3,refine_steps:1,draft_scale:.5,upscale_method:"learned",
            upscale_model:p.settings.upscale_model && !/steppe|temporal/i.test(p.settings.upscale_model) ? p.settings.upscale_model : "h3_upscaler_lms_v0.1.safetensors",sampler:"euler",scheduler:"simple",
            cfg:1,denoise:1,shift_video:12,shift_audio:6,segmented_refine:false,chain_tiled:false,
            draft_from_final:false,continuation_method:"lf_protected",context_carry:"latent",
            overlap_blocks:1,continuity_ref:false,lock_overlap:true,anchor:0,scene_palette_anchor:false,
            ld_context:"off",ld_refine_independent:false,latent_norm:"off",save_drafts:false,
            codecopsd_enabled:false,accel:{attention:"kitchen",veda:false}});
        });
        this.toast("UltraFrame 3+1 - select a compatible pruned Ref2VA model preset");
        this.refreshGenerationPresetPanel();return;
      }
      if(this.p.settings.ultraframe_mode)this.mutate(p=>{p.settings.ultraframe_mode="";});
      if (mode === "eros") {
        this.applyErosMain();
        this.refreshGenerationPresetPanel();
        return;
      }
      if (mode === "full" && this.p.settings.segmented_refine) {
        this.mutate(p=>{p.settings.settings_scope="project";this.leaveLegacyPi(p);Object.assign(p.settings,{final_mode:"full",quality:"final",segmented_refine:false});});
        this.toast(T("Режим генерации применён: {0}",T("1 этап")));
        this.refreshGenerationPresetPanel();
        return;
      }
      if (mode === "pi2" || mode === "pi4") {
        const n = mode === "pi2" ? 2 : 4;
        this.mutate((p) => { p.settings.settings_scope = "project"; Object.assign(p.settings, {
          ...(n === 4 ? JSON.parse(JSON.stringify(PI4_WORKING)) : { piflow_max_t: 0, piflow_final_scale: 0 }),
          final_mode: "full", quality: "final", piflow_steps: n, steps: n,
          cfg: 1, denoise: 1, sampler: "euler", scheduler: "simple", sigmas: "",
        }); });
      } else if (!C.SHOW_PI_EXPERIMENTS && (this.p.settings.piflow_steps || this.p.segments.some(s => s.overlap_blocks === -3))) {
        // Explicit conversion of the current project; never overwrite global or old saved presets.
        this.mutate((p) => {
          p.settings.settings_scope = "project";
          this.leaveLegacyPi(p);
          p.settings.final_mode = mode === "two" ? "refine" : mode;
          p.settings.quality = "final";
          if (mode === "two") p.settings.upscale_method = "learned";
        });
      } else if (mode === "two") {
        this.mutate((p) => { p.settings.settings_scope = "project"; Object.assign(p.settings, {
          final_mode: "refine", quality: "final", piflow_steps: 0,
          // the second pass keeps the user's own schedule choice (absolute σ or BasicScheduler)
          refine_schedule_mode: p.settings.refine_schedule_mode === "basic" ? "basic" : "sigma",
          // Preserve independent second-pass identity, seed and selected upscaler.
          upscale_method: "learned",
        }); });
      } else {
        // Normal one-stage / LowHigh stays compatible with shared global settings.
        this.setOnce("piflow_steps", 0);
        this.setOnce("final_mode", mode);
      }
      this.toast(T("Режим генерации применён: {0}", mode === "full" ? T("1 этап") :
        mode === "two" ? T("2 этапа") : mode === "pi2" ? T("pi-H3 · 2 шага") : mode === "pi4" ? T("pi-H3 · 4 шага") : "Low Res → High Res"));
      this.refreshGenerationPresetPanel();
    },
    /** pi-H3: the step switch inside the merged DWD mode (pi-Flow schedule, Euler, CFG 1). */
    setPiSteps(n) {
      const steps = n === 4 ? 4 : 2;
      this.mutate((p) => { p.settings.settings_scope = "project"; Object.assign(p.settings, {
        ...(steps === 4 ? JSON.parse(JSON.stringify(PI4_WORKING)) : { piflow_max_t: 0, piflow_final_scale: 0 }),
        final_mode: "full", quality: "final", piflow_steps: steps, steps,
        cfg: 1, denoise: 1, sampler: "euler", scheduler: "simple", sigmas: "",
      }); });
      this.toast(T("pi-H3: {0} шага(ов)", steps));
      this.refreshGenerationPresetPanel();
    },
    /** Prefer the proven 3D backend for recipes. 2D stays manually selectable until GPU validation. */
    preferredHiRes3D() {
      const caps = this.upCaps();
      return caps?.backends?.lbh
        ? (caps.learned_models || []).find((n) => /minimax_h3_latent_upscaler_3d_conv_v1_.*\.(safetensors|pth)$/i.test(n))
        : null;
    },
    /** Optional 8-step Low Res → High Res profile (shared trajectory, not independent HiRes Refiner). */
    applyLowHighRecipe() {
      this._pendingGenerationMode = null;
      const preferred3d = this.preferredHiRes3D();
      this.mutate((p) => {
        p.settings.settings_scope = "project"; this.leaveLegacyPi(p); p.settings.segmented_refine=false;
        Object.assign(p.settings, {
          final_mode: "luna", quality: "final", steps: 8, denoise: 1,
          lowhigh_low_steps: 4, lowhigh_scale: 0.65,
          lowhigh_denoise: 0.65, high_sigma_schedule: "default",
          upscale_method: "learned",
        });
        if (preferred3d) p.settings.upscale_model = preferred3d;
      });
      this.toast(T("Low/High 4+4: масштаб 65%, denoise High 0,65. Только этот проект; внешний KSAMPLER может переопределить основные параметры."));
    },
    /** Activate the cached independent Draft -> Latent HiRes Refine path without altering stage dials. */
    activateHiRes() {
      this._pendingGenerationMode = null;
      this.mutate((p) => { p.settings.settings_scope = "project"; this.leaveLegacyPi(p); p.settings.segmented_refine=false; p.settings.quality = "final"; p.settings.final_mode = "refine"; });
      this.toast(T("HiRes включён только для текущего проекта. Настройки каждого прохода — в этой вкладке."));
    },
    /** Practical independent HiRes 8+3 recipe. Never changes other projects or the H3 checkpoint. */
    applyHiResRecipe() {
      this._pendingGenerationMode = null;
      const preferred3d = this.preferredHiRes3D();
      const vals = {
        final_mode: "refine", quality: "final", upscale_method: "learned",
        draft_scale: 0.55, draft_steps: 8,
        refine_steps: 3, refine_sigma: 0.30, refine_schedule_mode: "sigma",
        draft_sampler: "er_sde", draft_scheduler: "sgm_uniform",
        refine_sampler: "er_sde", refine_scheduler: "simple",
      };
      if (preferred3d) vals.upscale_model = preferred3d;
      this.mutate((p) => { p.settings.settings_scope = "project"; this.leaveLegacyPi(p); p.settings.segmented_refine=false; Object.assign(p.settings, vals); });
      const [lw, lh] = C.workResolution(this.p.settings, "draft");
      const [fw, fh] = C.resolution(this.p.settings);
      this.toast(T("HiRes 8+3: {0}×{1} → {2}×{3}, σ 0,30. Только этот проект. Внешний KSAMPLER имеет приоритет по шагам/сэмплеру.", lw, lh, fw, fh));
    },
    /** Experimental literal BasicScheduler/SamplerCustomAdvanced-style HiRes recipe from the source graph. */
    applyHiResAdvancedRecipe() {
      this._pendingGenerationMode = null;
      const preferred3d = this.preferredHiRes3D();
      const vals = {
        final_mode: "refine", quality: "final", denoise: 1.0, upscale_method: "learned",
        draft_scale: 0.55, draft_steps: 8, refine_steps: 3,
        refine_schedule_mode: "basic", refine_denoise: 0.30,
        draft_sampler: "er_sde", draft_scheduler: "sgm_uniform",
        refine_sampler: "er_sde", refine_scheduler: "simple",
      };
      if (preferred3d) vals.upscale_model = preferred3d;
      this.mutate((p) => { p.settings.settings_scope = "project"; this.leaveLegacyPi(p); p.settings.segmented_refine=false; Object.assign(p.settings, vals); });
      this._setTab = "gen";
      this.toast(T("Эксперимент Advanced 8+3 включён: BasicScheduler simple / denoise 0,30; результаты отдельно от старого HiRes."));
    },
    /** Tested 8+3 HiRes recommendations from the 10-way, fixed-seed Ref2VA comparison. */
    applyHiResWinner(rank = 1) {
      this._pendingGenerationMode = null;
      const second = Number(rank) === 2;
      const preferred3d = this.preferredHiRes3D();
      const vals = {
        final_mode: "refine", quality: "final", cache: true,
        steps: 8, cfg: 1, denoise: 1, shift_video: 12, shift_audio: 3,
        draft_scale: 0.55, draft_steps: 8, draft_cfg: 0,
        draft_sampler: "euler", draft_scheduler: "beta57", draft_sigmas: "",
        refine_steps: 3, refine_cfg: 0, refine_schedule_mode: "basic",
        refine_denoise: 0.30, refine_sigma: 0.30,
        refine_sampler: second ? "er_sde" : "euler",
        refine_scheduler: second ? "simple" : "beta57",
        refine_sigmas: "", sigmas: "", upscale_method: "learned",
      };
      if (preferred3d) vals.upscale_model = preferred3d;
      this.mutate((p) => {
        p.settings.settings_scope = "project"; this.leaveLegacyPi(p); p.settings.segmented_refine=false;
        Object.assign(p.settings, vals);
      });
      this._setTab = "gen";
      this.toast(T("HiRes · результат №{0}: Euler/beta57 → {1}, 8+3 шага, BasicScheduler denoise 0,30. Только этот проект. Фото второго прохода сохраняет ваше текущее состояние.", second ? 2 : 1, second ? "ER-SDE/simple" : "Euler/beta57"));
    },
    /** 🧪 Тестовый режим «Eros 2 прохода»: LCM/simple 8 шагов на низком разрешении → обученный латентный
     *  апскейл → 3 шага linear_quadratic при denoise 0,30 на том же сиде, разреженное внимание с 0,2.
     *  Цифры сняты с графа H3_Turbo_2Pass_ErosMax_v1 (турбо-чекпоинт, без CFG). */
    /** Main Eros uses the supplied ErosMax advanced workflow's sampling and SLA profile.
     * Canvas, checkpoint, LoRAs, explicit upscaler and identity/seed remain user-selected. */
    applyErosMain() {
      this.applyErosProfile(true);
    },
    /** Fast comparison recipe, not the original ErosMax recipe. */
    applyErosFast() {
      this._pendingGenerationMode=null;
      this.mutate(p=>{
        p.settings.settings_scope="project";this.leaveLegacyPi(p);
        const g=p.settings;
        Object.assign(g,{final_mode:"refine",quality:"final",cache:true,segmented_refine:false,
          steps:4,cfg:1,denoise:1,shift_video:12,shift_audio:3,sampler:"lcm",scheduler:"simple",sigmas:"",
          draft_scale:.55,draft_steps:4,draft_cfg:1,draft_sampler:"lcm",draft_scheduler:"simple",draft_sigmas:"",
          refine_steps:2,refine_cfg:1,refine_schedule_mode:"basic",refine_denoise:.30,refine_sigma:.30,
          refine_sampler:"lcm",refine_scheduler:"linear_quadratic",refine_sigmas:"",
          upscale_method:"learned",chain_tiled:false,draft_from_final:false,ld_refine_independent:false,
          accel:{...(g.accel||{}),attention:"kitchen",sparse:true,sparse_method:"sla",sparse_keep:13,sparse_start:0.2,veda:false,spark:false,teacache:false,compile:false}});
      });
      this._setTab="gen";
      this.toast(T("Быстрый профиль · 4+2, LCM/simple → LCM/linear_quadratic, SLA 13%, denoise 0,30. Только текущий проект; генерация не запускается."));
    },
    applyErosProfile(sla = false) {
      this._pendingGenerationMode = null;
      const g = this.p.settings || {};
      this.mutate((p) => {
        p.settings.settings_scope = "project"; this.leaveLegacyPi(p); p.settings.segmented_refine=false;
        Object.assign(p.settings, {
          final_mode: "refine", quality: "final", cache: true,
          steps: 8, cfg: 1, denoise: 1, shift_video: 12, shift_audio: 3,
          sampler: "lcm", scheduler: "simple", sigmas: "",
          draft_scale: 0.55, draft_steps: 8, draft_cfg: 0,
          draft_sampler: "lcm", draft_scheduler: "simple", draft_sigmas: "",
          refine_steps: 3, refine_cfg: 0, refine_schedule_mode: "basic", refine_denoise: 0.30, refine_sigma: 0.30,
          refine_sampler: "lcm", refine_scheduler: "linear_quadratic", refine_sigmas: "",
          upscale_method: "learned", upscale_model: String(g.upscale_model || ""),
          chain_tiled:false, draft_from_final:false, ld_refine_independent:false,
          accel: { ...(g.accel || {}), attention:"kitchen", veda:false, spark:false, teacache:false, compile:false, sparse: true, sparse_keep: sla ? 13 : 10,
                   sparse_method: sla ? "sla" : "vsa", sparse_start: 0.2 },
        });
      });
      this._setTab = "gen";
      this.toast(sla
        ? T("2 прохода · стандартный профиль · SLA 13 %: LCM/simple 8 → апскейл → linear_quadratic 3 шага, denoise 0,30, разрежение с шага 0,2. Только этот проект; генерацию не запускает.")
        : T("2 прохода · VSA 10 %: LCM/simple 8 → апскейл → linear_quadratic 3 шага, denoise 0,30, разрежение с шага 0,2. Только этот проект; генерацию не запускает."));
    },

    /** Sampler Lab: change only the selected arm; preserve the other arm for mixed A/B tests. */
    applySamplerLab(stage, label, sampler, scheduler) {
      this.mutate((p) => {
        p.settings.settings_scope = "project";
        p.settings[stage + "_sampler"] = sampler;
        p.settings[stage + "_scheduler"] = scheduler;
      });
      this.toast(T("Проход {0}: {1} / {2}. Другой проход, сид, шаги и масштаб не изменены.", stage === "draft" ? "1" : "2", sampler, scheduler));
    },
    async setScope(scope) {
      if (scope === "project") { this.mutate((p) => { p.settings.settings_scope = "project"; }); this.toast(T("Проект хранит свои настройки: их изменения не затрагивают другие проекты")); return; }
      const g = await this.globLoad(true);
      if (!Object.keys(g).length) { await this.globPut(this.globVals(), true); this.mutate((p) => { p.settings.settings_scope = "global"; }); this.toast(T("Настройки этого проекта стали глобальными")); return; }
      const diff = C.GLOBAL_KEYS.filter((k) => k in g && !same(g[k], this.p.settings[k]));
      this.mutate((p) => { p.settings.settings_scope = "global"; for (const k of diff) p.settings[k] = g[k]; });
      this.toast(diff.length ? T("Проект следует глобальным настройкам: изменено {0} парам. (часть клипов может устареть; Ctrl+Z — вернуть)", diff.length) : T("Проект следует глобальным настройкам"));
    },
    async projToGlobal() {
      if (!confirm(T("Сделать настройки этого проекта глобальными? Проекты с «Для всех проектов» получат их при открытии."))) return;
      await this.globPut(this.globVals(), true);
      this.toast(T("Глобальные настройки = настройки этого проекта"));
      this.renderLeft();
    },
    /** «Вернуть настройки по умолчанию»: the values of a fresh project (C.DEFAULT_SETTINGS through normalizeProject). */
    defaultGlobVals() { return JSON.parse(JSON.stringify(this.globVals(C.normalizeProject({}).settings))); },
    /** Confirm in the H3 dialog (as «Удалить проект»); what is reset follows «Для всех проектов» / «Только этот проект». */
    askResetSettings() {
      this.closeSaveDialog?.();
      const glob = this.globScope();
      const themeName = allThemes().find((t) => t.id === DEFAULT_THEME)?.name || DEFAULT_THEME;
      const go = h("button", { class: "h3l-btn danger", type: "button", title: T("Вернуть настройки по умолчанию") }, T("Сбросить"));
      const close = () => this.closeSaveDialog();
      go.onclick = async () => {
        go.disabled = true;
        try { await this.resetSettings(glob); close(); }
        catch (e) { this.toast(T("Не удалось сбросить настройки: ") + (e.message || e), true); go.disabled = false; }
      };
      const box = h("div", { class: "h3l-save h3l-glass h3l-setreset-dlg" },
        h("div", { class: "hd" }, h("b", null, T("↺ Вернуть настройки по умолчанию?")), h("i", { class: "grow" }),
          h("button", { class: "h3l-btn sm icon", type: "button", title: T("Закрыть"), onclick: close }, "✕")),
        h("div", { class: "h3l-note" }, glob
          ? T("Сбрасываются глобальные настройки («Для всех проектов»): все вкладки ниже вернутся к значениям по умолчанию — в этом проекте и во всех проектах с «Для всех проектов». Язык интерфейса станет «Авто», тема — «{0}», размытие панелей включится, масштаб — {1}%.", themeName, DEFAULT_UI_SCALE)
          : T("Сбрасываются настройки только этого проекта: все вкладки ниже снова станут как в глобальных настройках. Глобальные настройки, другие проекты, язык, тема и масштаб не меняются.")),
        h("div", { class: "h3l-note" }, T("Сохраняются: API-ключи и адреса LLM, папки моделей, проекты (отрезки, промпты, ассеты), модели и кэш.")),
        h("div", { class: "h3l-row" }, h("i", { class: "grow" }), h("button", { class: "h3l-btn", type: "button", onclick: close }, T("Отмена")), go));
      const modal = this.$.saveModal = h("div", { class: "h3l-modal" }, box);
      modal.addEventListener("pointerdown", (x) => { if (x.target === modal) close(); });
      box.addEventListener("keydown", (x) => { x.stopPropagation(); if (x.key === "Escape") close(); });
      this.root.append(modal);
      go.focus();
    },
    /** glob: the global settings and the interface (language, theme, blur, scale) → defaults, this project follows;
     *  else only this project's own settings → the global ones (defaults where none are saved). Undo: Ctrl+Z (project). */
    async resetSettings(glob = this.globScope()) {
      const def = this.defaultGlobVals();
      if (glob) {
        const relang = setLangSetting("auto");
        applyTheme(DEFAULT_THEME, true); this.drawDyn?.();
        applyUiBlur(DEFAULT_UI_BLUR, true);
        this.setUiScale?.(DEFAULT_UI_SCALE);   // header + welcome picker follow
        this.mutate((p) => { Object.assign(p.settings, def); });
        await this.globPut(this.globVals(), true);
        if (relang) this.toast(T("Настройки сброшены по умолчанию. Язык сменится после перезагрузки страницы"), false, { label: T("Перезагрузить"), fn: () => location.reload() });
        else this.toast(T("Настройки для всех проектов сброшены по умолчанию"));
        return;
      }
      const g = await this.globLoad(true), vals = {};
      for (const k of C.GLOBAL_KEYS) vals[k] = k in g ? JSON.parse(JSON.stringify(g[k])) : def[k];
      this.mutate((p) => { Object.assign(p.settings, vals); });
      this.toast(T("Настройки этого проекта сброшены к глобальным (Ctrl+Z — вернуть)"));
    },
    openSettings(section) {
      this.tool = "settings"; if (section) this._setOpen = section;
      this.renderTools(); this.renderLeft();
    },

    accelCaps() { return this.opts?.accel || {}; },
    accelSection(g, set, det) {
      const caps = this.accelCaps(), a = C.normalizeAccel(g.accel);
      const put = (patch) => set("accel", C.normalizeAccel({ ...a, hourglass_auto:false, ...patch }));
      const ATT = [
        ["kitchen", T("Kitchen attention (Comfy Kitchen)"), !!caps.kitchen, T("Встроено в ComfyUI (comfy_kitchen INT8). По умолчанию, если ядро есть на этой GPU. Тот же бэкенд, что нода «Model Attention Backend» / флаг --use-ck-attention.")],
        ["sage", "SageAttention", !!caps.sage, T("Пакет sageattention. Недоступно — установите sageattention и перезапустите ComfyUI.")],
        ["flash", "FlashAttention", !!caps.flash, T("Пакет flash-attn. Недоступно — установите flash-attn и перезапустите ComfyUI.")],
        ["pytorch", "PyTorch SDPA", true, T("Стандартный scaled_dot_product_attention PyTorch.")],
      ];
      const attPills = h("div", { class: "h3l-pills wrap" }, ...ATT.map(([id, label, ok, tip]) =>
        h("div", { class: "h3l-pill" + (a.attention === id ? " on" : "") + (ok ? "" : " dis"),
          title: ok ? tip : tip + " " + T("(не установлено)"),
          role: "button", "aria-disabled": ok ? "false" : "true", "aria-pressed": a.attention === id ? "true" : "false",
          tabindex: ok ? "0" : "-1",
          onclick: () => ok && put({ attention: id }),
          onkeydown: (e) => { if (ok && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); put({ attention: id }); } } },
          label + (ok ? "" : " ✕"))));
      const vedaHint = !caps.veda ? T("Встроенная VEDA недоступна: проверьте версию H3ZeroStudio-Lab, ComfyUI и библиотеку Triton.")
        : !(caps.veda_predictors || []).length ? T("Нет предиктора: положите .safetensors в models/veda/.")
        : T("Предиктор из models/veda/. Вызов veda_comfy.comfy_patch.apply — без проводов.");
      const preds = caps.veda_predictors || [];
      const predSel = this.themedSelect({
        value: a.veda_predictor || "",
        disabled: !caps.veda || !preds.length,
        emptyLabel: T("авто (первый найденный)"),
        options: [
          { value: "", label: T("авто (первый найденный)") },
          ...preds.map((n) => ({ value: n, label: n })),
        ],
        onChange: (v) => put({ veda_predictor: v }),
      });
      const teaHint = caps.teacache
        ? T("Таймстеп-кэш H3 (Icyoung/ComfyUI-MiniMaxH3-TeaCache или совместимый). Может чуть снизить детализацию.")
        : T("Не установлено: поставьте ComfyUI-MiniMaxH3-TeaCache (или совместимый) в custom_nodes.");
      const forecastHint = caps.forecastcache
        ? T("ForecastCache (ComfyUI 0.50): прогноз пропущенных шагов видео и аудио. Только Low/Draft по умолчанию; отдельно Single для теста обычного полного прохода. High/Refine не меняются. Нужен Kitchen без других ускорителей.")
        : T("ForecastCache недоступен: нужен ComfyUI 0.50+.");
      const hgPredictor = "minimax_h3_r2va_veda_preview_fp8.safetensors";
      const hgModeConflict = !!(g.piflow_steps || g.codecopsd_enabled || g.ultraframe_mode || g.segmented_refine || g.chain_tiled || g.motion_sparse_after || g.final_mode==="luna" || g._pass2_external);
      const hgStackConflict = !!(a.sparse || a.spark || a.teacache || a.forecastcache || a.compile);
      const hgAvailable = !!(caps.hourglass && caps.kitchen);
      // A new trial is project-local, even when the previous project followed global settings.
      const hgPut = patch => this.mutate(p=>{p.settings.settings_scope="project";p.settings.accel=C.normalizeAccel({...a,hourglass_auto:false,...patch});});
      const hgTrial = veda=>hgPut({attention:"kitchen",hourglass:true,hourglass_audio:2,veda,
        ...(veda?{veda_predictor:hgPredictor,veda_generated_sparsity:"32",veda_reference_sparsity:"32",
          veda_full_attention_layers:"0,1,49",veda_full_attention_steps:"",veda_verbose:true}:{}),
        sparse:false,spark:false,teacache:false,forecastcache:false,compile:false});
      const hgCanvas=C.suggestVedaCanvas(g);
      const [hgW,hgH]=C.resolution(g);
      const [hgDW,hgDH]=C.workResolution(g,"draft");
      const hgGrid=hgW%64===0 && hgH%64===0 && (g.final_mode!=="refine" || (hgDW%64===0 && hgDH%64===0));
      const forecastConflict = a.attention !== "kitchen" || a.hourglass || a.teacache || a.veda || a.spark || a.sparse || a.compile || g.codecopsd_enabled || !!g.piflow_steps;
      const cmpHint = caps.compile
        ? T("torch.compile через comfy_api (как нода TorchCompileModel). Первый проход медленнее.")
        : T("comfy_api.torch_helpers недоступен в этой сборке ComfyUI.");
      const sparkHint = caps.spark
        ? T("Spark-H3 (zechengtang/Spark-H3): адаптивно-блочное разреженное внимание — заменяет ядро внимания DiT, а не плотный бэкенд. Разогрев идёт через «Attention» выше. VSA и Veda на этот прогон не накладываются, а компилятор памяти ComfyUI отключается на сессию — его граф не умеет записывать патч Spark.")
        : caps.spark_node
          ? T("Нода Spark-H3 есть, но в окружении ComfyUI нет пакета ядер spark-h3-kitchen — без него каждый шаг падает в dense. Поставьте колесо под вашу GPU из релиза Spark-H3 (windows-x86_64-smXX-cu130.zip) и перезапустите ComfyUI.")
          : T("Нет ноды Spark-H3 под эту видеокарту (нужны SM86/SM89/SM120). Поставьте плагин Spark-H3 в custom_nodes и перезапустите ComfyUI.");
      const sparkModeSel = this.themedSelect({
        value: a.spark_mode,
        disabled: !a.spark || !caps.spark,
        options: [
          { value: "fidelity", label: T("fidelity — 20 % шагов плотно") },
          { value: "speed", label: T("speed — без разогрева (быстрее)") },
          { value: "custom", label: T("custom") },
          { value: "dense", label: T("dense — выключить") },
        ],
        onChange: (v) => put({ spark_mode: v }),
      });
      const sparkScopeSel = this.themedSelect({
        value: a.spark_scope,
        disabled: !a.spark || !caps.spark,
        options: [
          { value: "target-video", label: T("target-video — только генерируемое видео") },
          { value: "joint-video", label: T("joint-video — вместе с референс-видео (Ref2VA)") },
        ],
        onChange: (v) => put({ spark_scope: v }),
      });
      const sparkTopk = h("input", { class: "h3l-in sm", type: "number", step: "0.01", min: "0.05", max: "1", value: a.spark_topk });
      sparkTopk.onchange = () => put({ spark_topk: Number(sparkTopk.value) });
      const sparkWarm = h("input", { class: "h3l-in sm", type: "number", step: "0.01", min: "0", max: "1", value: a.spark_warmup });
      sparkWarm.onchange = () => put({ spark_warmup: Number(sparkWarm.value) });
      const thr = h("input", { class: "h3l-in sm", type: "number", step: "0.01", min: "0.05", max: "0.5", value: a.teacache_thresh });
      thr.onchange = () => put({ teacache_thresh: Number(thr.value) });
      return det(T("Ускорение (attention / кэш)"),
        h("div", { class: "h3l-note" }, T("Патчи навешиваются на модель H3 при загрузке (без проводов), в том числе на доработку апскейла. Бэкенды внимания взаимоисключающие.")),
        this.field(T("Attention"), attPills),
        this.toggle(T("Spark-H3 (блочно-разреженное внимание)"), a.spark, (v) => put({ spark: !!v }), sparkHint, !caps.spark),
        a.spark && caps.spark ? h("div", null,
          this.field(T("Профиль Spark"), sparkModeSel),
          this.field(T("Доля точных блоков (Top-K)"), sparkTopk),
          this.field(T("Область разрежения"), sparkScopeSel),
          a.spark_mode === "custom" && a.spark ? this.field(T("Плотный разогрев, доля шагов"), sparkWarm) : null) : null,
        this.toggle(T("Разреженное внимание (VSA)"), a.sparse, (v) => put({ sparse: !!v }),
          caps.sparse ? T("Встроенная нода ComfyUI «Model Sparse Attention»: держит 10 % блоков внимания, короткие последовательности идут плотно. Выигрыш растёт с длиной клипа; качество проверяйте на своём материале.")
            : T("Нет встроенной ноды ComfyUI «Model Sparse Attention» (нужен ComfyUI 0.38+)."),
          !caps.sparse || a.spark),
        a.sparse && caps.sparse && !a.spark ? this.field(T("Доля блоков VSA, %"), (() => {
          const sp = h("input", { class: "h3l-in sm", type: "number", step: "1", min: "2", max: "50", value: a.sparse_keep });
          sp.onchange = () => put({ sparse_keep: Number(sp.value) });
          return sp;
        })()) : null,
        a.sparse && caps.sparse && !a.spark ? this.field(T("Метод выбора блоков"), (() => {
          const sel = h("select", { class: "h3l-sel", onchange: (e) => put({ sparse_method: e.target.value }) },
            h("option", { value: "vsa", selected: (a.sparse_method || "vsa") !== "sla" }, T("VSA · дешёвый выбор блоков")),
            h("option", { value: "sla", selected: a.sparse_method === "sla" }, T("SLA · обученный выбор (Triton)")));
          return sel;
        })()) : null,
        a.sparse && caps.sparse && !a.spark ? this.field(T("Разрежение начинается с шага, доля"), (() => {
          const r = h("input", { class: "h3l-range", type: "range", min: 0, max: 0.9, step: 0.05, value: a.sparse_start ?? 0 });
          const v = h("div", { class: "h3l-val" }, Number(a.sparse_start ?? 0).toFixed(2));
          const sp = () => r.style.setProperty("--p", (Number(r.value) / 0.9 * 100) + "%"); sp();
          r.oninput = () => { sp(); v.textContent = Number(r.value).toFixed(2); put({ sparse_start: Number(r.value) }); };
          return h("div", { class: "h3l-row" }, r, v);
        })()) : null,
        h("div",{class:"h3l-lbl"},"CodecOPSD ? Ref2VA (research)"),
        this.toggle("CodecOPSD ? video references",g.codecopsd_enabled===true,v=>set("codecopsd_enabled",!!v),
          T("????????????????? ?????: ?????-?????????; ??????????, ????? ? ???? ???????? ??? ??????????. ?????? ????????/???? ??????. ??? ????????????.")),
        g.codecopsd_enabled?this.field(T("?????????? ????????????"),(()=>{
          const sel=h("select",{class:"h3l-sel"},...[["50","50% ? "+T("??????????")],["66","66% ? "+T("????????????????")],["70","70% ? "+T("???????")]].map(([v,label])=>h("option",{value:v},label)));
          sel.value=String(g.codecopsd_drop??66);sel.onchange=()=>set("codecopsd_drop",Number(sel.value));return sel;})()):null,
        g.codecopsd_enabled?h("div",{class:"h3l-note"},T("????? Kitchen. ????????? VEDA, Spark, Sparse, TeaCache, compile ? ???????? ?????? FFN. ?????????? ?????????? ???????????, ? ?? ????????????? ???????. LoRA ?????????????? ?????????????. ???? ?????? ? ??????? ?????? LoRA ????????? ?? ?????.")):null,
        h("div",{class:"h3l-lbl"},T("Hourglass / VEDA — проверенный профиль Ref2VA")),
        h("div",{class:"h3l-note"},T("Hourglass: проходы с масками A/V и фиксацией стыка выполняются на Kitchen / VEDA без Hourglass. Защита звука и переходов сохраняется.")),
        h("div",{class:"h3l-note"},T("Тест Ref2VA (28,75 с, 8+3): Kitchen 32:30; VEDA 29:21; VEDA + Hourglass 27:03. Автовыбор для новых проектов; сохранённые проекты не меняются.")),
        h("div",{class:"h3l-note"},a.hourglass_auto
          ? T("Авто Ref2VA: ")+(a.hourglass?"Kitchen + VEDA + Hourglass":a.veda?"Kitchen + VEDA":"Kitchen")
          : T("Ручной выбор ускорения")),
        h("div",{class:"h3l-row wrap"},
          h("button",{type:"button",class:"h3l-btn sm",disabled:!hgAvailable||!caps.veda||!preds.includes(hgPredictor),onclick:()=>hgPut({hourglass_auto:true})},T("Авто Ref2VA (по умолчанию)")),
          h("button",{type:"button",class:"h3l-btn sm",disabled:!hgAvailable||!caps.veda||!preds.includes(hgPredictor)||hgModeConflict,onclick:()=>hgTrial(true)},T("Kitchen + VEDA + Hourglass")),
          h("button",{type:"button",class:"h3l-btn sm",disabled:!hgAvailable||hgModeConflict,onclick:()=>hgTrial(false)},T("Kitchen + Hourglass"))),
        this.toggle("Hourglass",a.hourglass,v=>v?hgTrial(a.veda):hgPut({hourglass:false}),
          T("Новый патч для каждого прохода. Требуются Kitchen, CFG 1, размеры кратные 64. Дополнительная экономия памяти FFN на этот прогон отключается."),!a.hourglass&&(!hgAvailable||hgModeConflict||(a.veda&&(!caps.veda||!preds.includes(hgPredictor))))),
        (a.hourglass||a.hourglass_auto)?h("div",null,
           a.hourglass_auto&&!a.hourglass?h("div",{class:"h3l-note"},T("Hourglass включится при совместимых размере и CFG=1, без конфликтующих режимов.")):null,
           this.field(T("Защита аудио Hourglass"),this.themedSelect({value:String(a.hourglass_audio),options:[{value:"0",label:"0"},{value:"2",label:"2 (рекомендуется)"}],onChange:v=>hgPut({hourglass_audio:Number(v)})})),
          (!hgAvailable||hgModeConflict||hgStackConflict||a.attention!=="kitchen"||(!a.hourglass_auto&&!hgGrid)||(a.veda&&(!caps.veda||a.veda_predictor!==hgPredictor||!preds.includes(hgPredictor))))?
            h("div",{class:"h3l-note err"},T("Несовместимые настройки Hourglass. Проверьте Kitchen, предиктор Ref2VA, другие ускорители, режим генерации и кратность размеров 64.")):null,
          h("div",{class:"h3l-note"},T("Для VEDA предпочтительны размеры, кратные 256 на каждом проходе. Подбор необязателен, длительность и тайминг не меняются.")),
          hgCanvas?h("button",{type:"button",class:"h3l-btn sm",onclick:()=>this.mutate(p=>{Object.assign(p.settings,{settings_scope:"project",res_mode:"custom",width:hgCanvas.width,height:hgCanvas.height,draft_scale:hgCanvas.draft_scale});})},
            T("Применить размеры под VEDA")+" "+hgCanvas.width+"x"+hgCanvas.height+(g.final_mode==="refine"?" / "+hgCanvas.draftWidth+"x"+hgCanvas.draftHeight:"")):
            h("div",{class:"h3l-note"},T("Нет близких размеров, кратных 256, в безопасных пределах площади и пропорций. Выберите размер вручную.")),
          h("button",{type:"button",class:"h3l-btn sm",onclick:()=>this.mutate(p=>{Object.assign(p.settings,{settings_scope:"project",res_mode:"custom",width:1536,height:1024,draft_scale:.5});})},T("Применить проверенные 1536x1024 / 768x512"))) : null,
        this.toggle(T("Veda Sparse Attention (MiniMax H3)"), a.veda, (v) => put({ veda: !!v }), vedaHint, !caps.veda || a.spark),
        a.veda && caps.veda && !a.spark ? this.field(T("Предиктор Veda"), predSel) : null,
        a.veda && caps.veda && !a.spark ? h("div",null,
          h("div",{class:"h3l-lbl"},T("VEDA · защита от вспышек")),
          h("div",{class:"h3l-row wrap"},
            ...[["Стабильный","32","32","0,1,49",""],["Качество","48","48","0,1,49",""],["Защита референсов","32","0%","0,1,49",""],["Макс. стабильность","64","0%","0,1,48,49","0"]].map(([label,gen,ref,layers,steps])=>h("button",{type:"button",class:"h3l-btn sm",onclick:()=>put({veda_generated_sparsity:gen,veda_reference_sparsity:ref,veda_full_attention_layers:layers,veda_full_attention_steps:steps})},T(label)))),
          ...[["veda_generated_sparsity","Generated sparsity"],["veda_reference_sparsity","Reference sparsity"],["veda_full_attention_layers","Full attention layers"],["veda_full_attention_steps","Full attention steps"]].map(([k,label])=>this.field(label,h("input",{class:"h3l-in sm",type:"text",value:a[k],onchange:e=>put({[k]:e.target.value})}))),
          this.toggle("Verbose",a.veda_verbose,v=>put({veda_verbose:!!v}),T("Диагностика VEDA в консоли")),
          h("div",{class:"h3l-note"},T("32 — число сохраняемых тайлов, 0% — полное внимание. Слои и шаги нумеруются с 0. Стандарт: 32 / 32 / 0,1,49 / пусто. Другие профили требуют проверки качества."))) : null,
        this.toggle(T("TeaCache (кэш шагов H3)"), a.teacache, (v) => put({ teacache: !!v }), teaHint, !caps.teacache),
        a.teacache && caps.teacache ? this.field(T("порог TeaCache"), thr) : null,
        this.toggle("ForecastCache (experimental)", a.forecastcache, (v) => put({forecastcache: !!v}), forecastHint, (!caps.forecastcache || forecastConflict) && !a.forecastcache),
        a.forecastcache ? h("div",null,
          forecastConflict ? h("div",{class:"h3l-note err"},T("Для ForecastCache отключите TeaCache, VEDA, Spark, VSA/SLA, compile, CodecOPSD и pi-H3; выберите Kitchen.")) : null,
          this.field(T("Область ForecastCache"), this.themedSelect({value:a.forecast_scope,options:[{value:"low",label:"Low / Draft"},{value:"single",label:"Single pass"}],onChange:v=>put({forecast_scope:v})})),
          this.field(T("Forecast threshold"),h("input",{class:"h3l-in sm",type:"number",min:"0.05",max:"0.30",step:"0.01",value:a.forecast_threshold,onchange:e=>put({forecast_threshold:Number(e.target.value)})})),
          this.field(T("Forecast max skip"),h("input",{class:"h3l-in sm",type:"number",min:"1",max:"2",step:"1",value:a.forecast_max_skip,onchange:e=>put({forecast_max_skip:Number(e.target.value)})}))) : null,
        this.toggle(T("torch.compile"), a.compile, (v) => put({ compile: !!v }), cmpHint, !caps.compile));
    },

    /** v6m «Экономия памяти»: chunked feed-forward of the H3 blocks (h3s_memory) — next to «Ускорение». */
    memsaveSection(g, set, det) {
      const a = C.normalizeMemsave(g.memsave);
      const put = (patch) => set("memsave", C.normalizeMemsave({ ...a, ...patch }));
      const MODES = [["off", T("Выкл"), T("Обычный проход: feed-forward целиком.")],
        ["auto", T("Авто"), T("Включается, когда отрезок ведёт ControlNet или последовательность длинная (больше 2× порога).")],
        ["on", T("Вкл"), T("Всегда, когда последовательность длиннее порога.")]];
      const pills = h("div", { class: "h3l-pills wrap h3l-mem-modes" }, ...MODES.map(([id, label, tip]) =>
        h("div", { class: "h3l-pill" + (a.mode === id ? " on" : ""), title: tip, role: "button", tabindex: "0", "data-mode": id, "aria-pressed": a.mode === id ? "true" : "false",
          onclick: () => put({ mode: id }), onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); put({ mode: id }); } } }, label)));
      const ch = h("input", { class: "h3l-in sm h3l-mem-chunks", type: "number", step: "1", min: "1", max: "16", value: a.chunks });
      ch.onchange = () => put({ chunks: Number(ch.value) });
      const th = h("input", { class: "h3l-in sm h3l-mem-thr", type: "number", step: "256", min: "256", max: "262144", value: a.threshold });
      th.onchange = () => put({ threshold: Number(th.value) });
      return det(T("Экономия памяти"),
        h("div", { class: "h3l-note" }, T("Feed-forward блоков H3 считается частями по токенам: пик VRAM ниже (особенно с ControlNet), результат тот же. Чуть медленнее на длинных отрезках. Без проводов и без сторонних нод.")),
        this.field(T("Режим"), pills),
        a.mode !== "off" ? this.field(T("Частей"), ch) : null,
        a.mode !== "off" ? this.field(T("Порог (токенов)"), th) : null);
    },

    // ---------------------------------------------------------------- stages per clip
    stagesTwo() { return this.p.settings.final_mode === "refine"; },
    /** ✎ Черновик / ✦ Чистовик for one clip — the stage settings of «Настройки», whatever the project mode. */
    stageClip(i, which) {
      const st = this.segGenState(i); if (!st.ok) { this.toast(st.why, true); return; }
      const two = this.stagesTwo();
      if (which === "final" && two && this.hasDraft(i) && !this.finalDone(i)) return this.finalFromDraft([i]);
      const kind = which === "draft" ? "draft" : two ? "refine" : "full", s = this.seg(i);
      if (s.result && (s.result.kind || C.runKind(this.p.settings)) === kind && !this.isStale(i)) {
        this.toast(T("Отрезок {0}: {1} уже готов. «Ещё дубль» — вариант с новым сидом", i + 1, which === "draft" ? T("черновик") : T("чистовик"))); return;
      }
      this.sel = i;
      // Luna is a full-size result but NOT the explicit one-pass override.
      this.generate({ upto: i, only: i, kind: which !== "draft" && this.p.settings.final_mode === "luna" ? "" : kind });
      const [dw, dh] = C.workResolution(this.p.settings, "draft"), [w, hh] = C.resolution(this.p.settings);
      if (which !== "draft" && this.p.settings.final_mode === "luna") { this.toast("Low Res \u2192 High Res: " + w + "\u00d7" + hh); return; }
      this.toast(which === "draft" ? T("Отрезок {0}: черновик {1}×{2}", i + 1, dw, dh) : two ? T("Отрезок {0}: черновик → чистовик {1}×{2}", i + 1, w, hh) : T("Отрезок {0}: чистовик {1}×{2}", i + 1, w, hh));
    },
    stageTip(which) {
      const g = this.p.settings, two = this.stagesTwo();
      const pp = (k) => { const x = C.passParams(this.p, Math.max(0, this.sel), k); return T("{0} шаг., cfg {1}, {2}/{3}", x.steps, x.cfg, x.sampler, x.scheduler); };
      if (which === "draft") { const [a, b] = C.workResolution(g, "draft"); return T("✎ Черновик только этого клипа: {0}×{1}, {2} («Настройки» → «Этап 1»)", a, b, pp("draft")); }
      const [w, hh] = C.resolution(g);
      if (g.final_mode === "luna") return "Low Res \u2192 High Res: " + w + "\u00d7" + hh + ", " + pp("full");
      return two ? T("✦ Чистовик только этого клипа: черновик (если нет) → апскейл → доработка σ {0} до {1}×{2}, {3} («Настройки» → «Этап 2»)", g.refine_sigma, w, hh, pp("refine"))
        : T("✦ Чистовик только этого клипа: сразу {0}×{1}, {2} («Настройки» → «Генерация: 1 этап»)", w, hh, pp("full"));
    },
    stageButtons(i) {
      const st = this.segGenState(i);
      return h("div", { class: "h3l-row h3l-stagebtns" },
        h("button", { class: "h3l-btn sm", disabled: !st.ok || undefined, title: st.ok ? this.stageTip("draft") : st.why, onclick: () => this.stageClip(i, "draft") }, T("✎ Черновик")),
        h("button", { class: "h3l-btn sm", disabled: !st.ok || undefined, title: st.ok ? this.stageTip("final") : st.why, onclick: () => this.stageClip(i, "final") }, T("✦ Чистовик")));
    },
    /** Улучшить звук: extra sampler steps over the sound of a ready clip only (video frozen by the noise mask). */
    audioRefine(i) {
      const s = this.seg(i);
      if (this.run.active) { this.toast(T("Сейчас идёт генерация — дождитесь окончания"), true); return; }
      if (!s?.result?.video || this.isStale(i)) { this.toast(T("Отрезок {0}: сначала сгенерируйте клип (результат должен быть актуальным)", i + 1), true); return; }
      let sv = {}; try { sv = JSON.parse(localStorage.getItem("h3l_audio_refine") || "{}"); } catch (e) { /* ignore */ }
      const v = { steps: sv.steps ?? 6, denoise: sv.denoise ?? 0.45, video_denoise: sv.video_denoise ?? 0 };
      const inp = (key, min, max, step, tip) => h("input", { type: "number", min, max, step, value: v[key], title: tip, class: "h3l-num", style: "width:90px",
        oninput: (e) => { v[key] = parseFloat(e.target.value); } });
      const row = (label, el, tip) => h("div", { class: "h3l-row", title: tip, style: "justify-content:space-between;gap:12px;margin:6px 0" }, h("span", {}, label), el);
      const close = () => modal.remove();
      const go = () => {
        v.steps = Math.max(1, Math.min(50, Math.trunc(v.steps) || 6)); v.denoise = Math.max(0.05, Math.min(1, v.denoise || 0.45)); v.video_denoise = Math.max(0, Math.min(1, v.video_denoise || 0));
        try { localStorage.setItem("h3l_audio_refine", JSON.stringify(v)); } catch (e) { /* ignore */ }
        close(); this.sel = i;
        this.generate({ upto: i, only: i, audio: { ...v } });
        this.toast(T("Отрезок {0}: улучшение звука · {1} шаг., сила {2}{3}", i + 1, v.steps, v.denoise, v.video_denoise ? T(", видео {0}", v.video_denoise) : T(", видео заморожено")));
      };
      const box = h("div", { class: "h3l-glass", style: "padding:16px 18px;min-width:340px;max-width:440px" },
        h("div", { style: "font-weight:600;margin-bottom:8px" }, T("Улучшить звук — отрезок {0}", i + 1)),
        row(T("Шаги"), inp("steps", 1, 50, 1, T("Число шагов уточнения звука (по умолчанию 6)")), T("Число шагов уточнения звука (по умолчанию 6)")),
        row(T("Сила звука"), inp("denoise", 0.05, 1, 0.05, T("0.3–0.6: сохраняет звук и добавляет детали; 1.0: звук с нуля")), T("0.3–0.6: сохраняет почти весь звук и добавляет детали; 1.0: звук генерируется с нуля")),
        row(T("Сила видео"), inp("video_denoise", 0, 1, 0.05, T("0 — картинка не меняется")), T("0 — видео заморожено (картинка остаётся такой же); больше нуля разрешает частично менять видео")),
        h("div", { class: "hint", style: "margin:8px 0" }, T("Сэмплер, cfg, расписание, промпт и референсы — как у отрезка. Нужен вход audio_vae. Исходный клип не затирается: звук сохраняется отдельной копией.")),
        h("div", { class: "h3l-row", style: "justify-content:flex-end;gap:8px" },
          h("button", { class: "h3l-btn sm", onclick: close }, T("Отмена")), h("button", { class: "h3l-btn primary sm", onclick: go }, T("Улучшить"))));
      const modal = h("div", { class: "h3l-modal" }, box);
      modal.addEventListener("pointerdown", (e) => { if (e.target === modal) close(); });
      this.root.append(modal);
    },
    stageMenuEntries(i) {
      const st = this.segGenState(i);
      return [{ label: T("✎ Черновик этого клипа"), title: this.stageTip("draft"), fn: () => this.stageClip(i, "draft"), dis: !st.ok },
        { label: T("✦ Чистовик этого клипа"), title: this.stageTip("final"), fn: () => this.stageClip(i, "final"), dis: !st.ok },
        { label: T("Улучшить звук"), title: T("Дополнительные шаги семплера только по звуку клипа; картинка не меняется"), fn: () => this.audioRefine(i), dis: !st.ok || this.run.active || !this.seg(i)?.result?.video || this.isStale(i) }];
    },


    // ---------------------------------------------------------------- model downloads («Загрузка моделей»)
    openModelDownloads() {
      this._setTab = "dl";
      this.openSettings();
      this.refreshModelDownloads?.();
    },
    async refreshModelDownloads() {
      try {
        this._mdl = await this.host.get("/h3lab/models/downloads");
      } catch (e) {
        this._mdlErr = e.message || String(e);
        this._mdl = null;
      }
      if (this.tool === "settings" && this._setTab === "dl") this.renderLeft();
    },
    async pollModelDownloads() {
      if (this._mdlPoll) return;
      this._mdlPoll = setInterval(async () => {
        if (!(this.tool === "settings" && this._setTab === "dl" && this.root)) {
          clearInterval(this._mdlPoll); this._mdlPoll = null; return;
        }
        try {
          const jobs = await this.host.get("/h3lab/models/downloads/jobs");
          const running = Object.values(jobs?.jobs || {}).some((j) => j && (j.state === "running" || j.state === "queued" || j.state === "cancelling"));
          await this.refreshModelDownloads();
          if (!running && !(this._mdl?.models || []).some((m) => m.job && (m.job.state === "running" || m.job.state === "queued" || m.job.state === "cancelling"))) {
            clearInterval(this._mdlPoll); this._mdlPoll = null;
          }
        } catch (_) { /* ignore poll errors */ }
      }, 800);
    },
    /** v6l: download actions shared by the settings list and the mini-window. */
    async dlStart(id) {
      try { await this.host.call("/h3lab/models/downloads/start", { id }); this.pollModelDownloads(); this.dlMiniKick?.(); await this.refreshModelDownloads(); }
      catch (e) { this.toast(e.message || e, true); }
    },
    async dlPause(id) {
      try { await this.host.call("/h3lab/models/downloads/cancel", { id }); this.pollModelDownloads(); this.dlMiniKick?.(); }
      catch (e) { this.toast(e.message || e, true); }
    },
    async dlCancel(id) {
      try { await this.host.call("/h3lab/models/downloads/cancel", { id, discard: true }); this.toast(T("Загрузка отменена, недокачанный файл удалён")); this.pollModelDownloads(); this.dlMiniKick?.(); await this.refreshModelDownloads(); }
      catch (e) { this.toast(e.message || e, true); }
    },
    /** Show the model file (or its destination folder) in the OS file manager. */
    async dlReveal(id) {
      try {
        const r = await this.host.call("/h3lab/models/downloads/reveal", id ? { id } : {});
        if (r?.path) this.toast(T("Открыто: {0}", r.path));
      } catch (e) { this.toast(e.message || e, true); }
    },
    /** Delete the file with a two-step confirm (the button turns into «Точно?» for 4 s). */
    async dlRemove(id, btn) {
      const row = (this._mdl?.models || []).find((m) => m.id === id);
      if (!row?._armed) {
        if (row) row._armed = true;
        if (btn) { btn.dataset.armed = "1"; btn.textContent = T("Точно?"); }
        clearTimeout(this._mdlUnarm);
        this._mdlUnarm = setTimeout(() => { if (row) row._armed = false; if (this.tool === "settings" && this._setTab === "dl") this.renderLeft(); }, 4000);
        return;
      }
      row._armed = false;
      try {
        const r = await this.host.call("/h3lab/models/downloads/remove", { id });
        const paths = (r?.removed || []).map((p) => String(p).split(/[\\/]/).pop()).join(", ");
        this.toast(T("Удалено с диска: {0}", paths || id));
        this.dlMiniKick?.();
        await this.refreshModelDownloads();
      } catch (e) { this.toast(e.message || e, true); this.renderLeft(); }
    },
    fmtBytes(n) {
      n = Number(n) || 0;
      if (n >= 1e9) return (n / 1e9).toFixed(2) + " GB";
      if (n >= 1e6) return (n / 1e6).toFixed(1) + " MB";
      if (n >= 1e3) return (n / 1e3).toFixed(0) + " KB";
      return n + " B";
    },
    mdlRow(m) {
      const st = m.status, job = m.job;
      const busy = job && (job.state === "running" || job.state === "queued" || job.state === "cancelling");
      const pct = job && job.total ? Math.min(100, Math.round(100 * (job.downloaded || 0) / job.total)) : (st === "installed" ? 100 : 0);
      const badge = st === "external" ? T("\u043d\u0430\u0439\u0434\u0435\u043d\u043e\u0020\u0432\u043d\u0435\u0020\u043f\u0430\u043f\u043a\u0438") : st === "installed" ? T("установлено") : job?.state === "cancelling" ? T("остановка…") : busy ? T("загрузка…") : st === "partial" ? (job?.state === "paused" ? T("пауза") : T("недокачано")) : m.verified === false ? T("URL не проверен") : T("нет");
      const found = m.found_name || (m.path ? String(m.path).split(/[\\/]/).pop() : "");
      const pathHint = m.status === "installed" && found
        ? (m.found_alt ? T("найдено: {0}", found) : (m.folder + "/" + found))
        : (m.folder + "/" + m.filename);
      const meta = h("div", { class: "h3l-mdl-meta" },
        h("b", null, m.label),
        h("small", null, m.size_label || this.fmtBytes(m.size_bytes), " · ", pathHint,
          m.optional ? " · " + T("опционально") : "",
          m.verified ? "" : " · " + T("ссылка не проверена — скачивание отключено")));
      const bar = busy || st === "partial" ? h("div", { class: "h3l-mdl-bar" }, h("i", { style: `width:${pct}%` }),
        h("span", null, busy ? `${pct}% · ${this.fmtBytes(job.downloaded)} / ${this.fmtBytes(job.total || m.size_bytes)}` + (job.speed ? ` · ${this.fmtBytes(job.speed)}/s` : "")
          : T("частичный файл · {0}", this.fmtBytes(m.partial?.bytes || 0)))) : null;
      const err = job?.error ? h("div", { class: "h3l-note err" }, job.error) : null;
      const stopping = job && job.state === "cancelling";
      const cancelB = (busy || st === "partial") ? h("button", { class: "h3l-btn sm h3l-mdl-cancel", disabled: stopping || undefined,
        title: T("Остановить и удалить недокачанный файл"), onclick: () => this.dlCancel(m.id) }, T("Отмена")) : null;
      // file actions: show it in the file manager / free the disk space (two-step confirm, no modal)
      const revealB = h("button", { class: "h3l-btn sm icon h3l-mdl-reveal",
        title: st === "installed" ? T("Показать файл в проводнике") : T("Открыть папку, куда скачается файл"),
        onclick: () => this.dlReveal(m.id) }, "📂");
      const removeB = (st === "installed" || st === "partial") && !busy
        ? h("button", { class: "h3l-btn sm icon h3l-mdl-remove", "data-armed": m._armed ? "1" : undefined,
            title: T("Удалить файл с диска"), onclick: (ev) => this.dlRemove(m.id, ev.currentTarget) },
            m._armed ? T("Точно?") : "🗑") : null;
      const btn = busy
        ? h("button", { class: "h3l-btn sm", disabled: stopping || undefined, title: T("Приостановить: недокачанный файл останется, загрузка продолжится с того же места"),
            onclick: () => this.dlPause(m.id) }, T("Пауза"))
        : st === "installed"
          ? h("span", { class: "h3l-mdl-ok" }, "✓")
          : h("button", { class: "h3l-btn sm primary", disabled: m.verified === false || undefined,
              title: m.verified === false ? T("URL не проверен — скачивание отключено") : st === "partial" ? T("Продолжить загрузку с {0}", this.fmtBytes(m.partial?.bytes || 0)) : T("Скачать в {0}", m.folder),
              onclick: () => this.dlStart(m.id) }, st === "partial" ? T("Продолжить") : T("Скачать"));
      return h("div", { class: "h3l-mdl-row" + (st === "installed" ? " ok" : "") + (m.optional ? " opt" : ""), "data-id": m.id },
        h("div", { class: "h3l-mdl-ico", "aria-hidden": "true" }, st === "installed" ? "✓" : "⬇"),
        h("div", { class: "h3l-mdl-body" }, meta, m.note ? h("small", {class:"h3l-note", style:"display:block"}, m.note) : null, m.path ? h("small", {style:"display:block;overflow-wrap:anywhere", title:m.path}, m.path) : null, m.url ? h("a", {href:m.url,target:"_blank",rel:"noopener noreferrer"}, T("\u0418\u0441\u0442\u043e\u0447\u043d\u0438\u043a")) : null, bar, err),
        h("div", { class: "h3l-mdl-act" }, h("span", { class: "h3l-mdl-badge" }, badge), revealB, removeB, btn, cancelB));
    },
    mdlDownloadsPanel() {
      const data = this._mdl, err = this._mdlErr;
      if (!data && !err) {
        this.refreshModelDownloads();
        return h("div", { class: "h3l-note" }, T("Проверка моделей…"));
      }
      if (err && !data) return h("div", { class: "h3l-note err" }, T("Не удалось получить список: {0}", err));
      const c = data.counts || {}, groups = data.groups || [];
      const head = h("div", { class: "h3l-mdl-head" },
        h("div", null, h("h4", null, T("Загрузка моделей")),
          h("span", { class: "h3l-mdl-count" }, `${c.installed || 0}/${c.total || 0}`)),
        h("div", { class: "h3l-row" },
          h("button", { class: "h3l-btn sm icon", title: T("Открыть папку моделей ComfyUI"), onclick: () => this.dlReveal("") }, "📂"),
          h("button", { class: "h3l-btn sm icon", title: T("Обновить статусы"), onclick: () => this.refreshModelDownloads() }, "↻"),
          h("button", { class: "h3l-btn sm primary", title: T("Скачать все обязательные модели (без опциональных)"),
            onclick: async () => {
              try { await this.host.call("/h3lab/models/downloads/start", { all: true }); this.pollModelDownloads(); await this.refreshModelDownloads(); }
              catch (e) { this.toast(e.message || e, true); }
            } }, T("Скачать все"))));
      const note = h("div", { class: "h3l-note" },
        T("Файлы сохраняются в стандартные папки ComfyUI (folder_paths / extra_model_paths.yaml). Загрузка потоковая с докачкой (.part). Опциональные модели «Скачать все» не трогает."));
      const blocks = groups.map((g) => {
        const rows = (data.models || []).filter((m) => m.group === g.id);
        if (!rows.length) return null;
        return h("div", { class: "h3l-mdl-group" },
          h("div", { class: "h3l-mdl-gtitle" }, T(g.label)),
          ...rows.map((m) => this.mdlRow(m)));
      });
      // start polling if any job active
      if ((data.models || []).some((m) => m.job && (m.job.state === "running" || m.job.state === "queued"))) this.pollModelDownloads();
      const depStatus = {"installed": T("\u0443\u0441\u0442\u0430\u043d\u043e\u0432\u043b\u0435\u043d\u043e"), "missing": T("\u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e"), "registered": T("\u0437\u0430\u0440\u0435\u0433\u0438\u0441\u0442\u0440\u0438\u0440\u043e\u0432\u0430\u043d\u043e"), "directory found": T("\u043f\u0430\u043f\u043a\u0430 \u043d\u0430\u0439\u0434\u0435\u043d\u0430"), "not detected": T("\u043d\u0435 \u043e\u0431\u043d\u0430\u0440\u0443\u0436\u0435\u043d\u043e"), "module found": T("\u043c\u043e\u0434\u0443\u043b\u044c \u043d\u0430\u0439\u0434\u0435\u043d")};
      const dependencies = h("div", {class: "h3l-mdl-group"},
        h("div", {class: "h3l-mdl-gtitle"}, T("\u041f\u0440\u043e\u0433\u0440\u0430\u043c\u043c\u043d\u044b\u0435 \u0437\u0430\u0432\u0438\u0441\u0438\u043c\u043e\u0441\u0442\u0438")),
        h("div", {class: "h3l-note", style:"padding:12px"}, T("\u0414\u0438\u0430\u0433\u043d\u043e\u0441\u0442\u0438\u043a\u0430 \u0431\u0435\u0437 \u0430\u0432\u0442\u043e\u043c\u0430\u0442\u0438\u0447\u0435\u0441\u043a\u043e\u0439 \u0443\u0441\u0442\u0430\u043d\u043e\u0432\u043a\u0438. \u041d\u0430\u043b\u0438\u0447\u0438\u0435 \u043f\u0430\u043a\u0435\u0442\u0430 \u043d\u0435 \u0433\u0430\u0440\u0430\u043d\u0442\u0438\u0440\u0443\u0435\u0442 \u0441\u043e\u0432\u043c\u0435\u0441\u0442\u0438\u043c\u043e\u0441\u0442\u044c.")),
        ...(data.dependencies || []).map(d => h("div", {class: "h3l-mdl-row"},
          h("div", {class: "h3l-mdl-ico"}, d.version || d.status === "registered" ? "OK" : "?"),
          h("div", {class: "h3l-mdl-body", style:"min-width:0;flex:1"},
            h("div", {class:"h3l-mdl-meta"}, h("b", null, d.name),
              h("small", null, d.purpose, " \u00b7 ", d.version || depStatus[d.status] || d.status,
                " \u00b7 ", d.required ? T("\u043e\u0431\u044f\u0437\u0430\u0442\u0435\u043b\u044c\u043d\u043e") : T("\u043e\u043f\u0446\u0438\u043e\u043d\u0430\u043b\u044c\u043d\u043e")))),
          h("div", {class:"h3l-mdl-act"}, d.url ? h("a", {href:d.url,target:"_blank",rel:"noopener noreferrer"}, T("\u0418\u0441\u0442\u043e\u0447\u043d\u0438\u043a")) : null))));
      return h("div", { class: "h3l-mdl" }, head, note, ...blocks, dependencies);
    },

    // ---------------------------------------------------------------- first-run welcome
    async maybeShowWelcome() {
      if (this._welcomeChecked || !this.root) return;
      this._welcomeChecked = true;
      let ui = {};
      try { ui = await this.host.get("/h3lab/ui") || {}; } catch (_) { return; }
      if (ui.welcome_dismissed) return;
      let scan = null;
      try { scan = await this.host.get("/h3lab/models/downloads"); } catch (_) {}
      this.showWelcome(scan);
    },
    showWelcome(scan) {
      this.closeWelcome?.();
      const c = scan?.counts || {};
      const miss = c.required_missing ?? null;
      const status = miss == null ? T("Статус моделей пока неизвестен.")
        : miss === 0 ? T("Все обязательные модели на месте.")
        : T("Не хватает обязательных моделей: {0} из {1}.", miss, c.required_total || "?");
      const close = async (dismiss) => {
        if (dismiss) {
          try { await this.host.call("/h3lab/ui", { welcome_dismissed: true }); } catch (_) {}
        }
        this.closeWelcome();
      };
      this._welcomeScan = scan;
      const need = miss !== 0;   // missing or unknown → point to the downloads tab
      const never = h("input", { type: "checkbox" });
      const done = () => close(never.checked);
      const box = h("div", { class: "h3l-welcome h3l-glass" },
        h("div", { class: "hd" }, h("b", null, T("Добро пожаловать в H3ZeroStudio")), h("i", { class: "grow" }),
          h("button", { class: "h3l-btn sm icon", title: T("Закрыть"), "aria-label": T("Закрыть"), html: '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>', onclick: () => done() })),
        h("div", { class: "h3l-welcome-body" },
          h("p", null, T("Таймлайн-редактор для MiniMax H3 в ComfyUI: отрезки, референсы, черновик/чистовик, апскейл и Prompt Studio.")),
          h("p", { class: "h3l-note" + (miss === 0 ? " ok" : miss ? " warn" : "") }, status),
          need ? h("p", { class: "h3l-note" }, T("Скачайте веса на вкладке «Загрузка моделей» в Настройках — без них генерация не запустится.")) : null),
        // LAB: project links (open in a new tab)
        h("div", { class: "h3l-welcome-links" },
          h("a", { class: "h3l-btn h3l-linkbtn gh", href: "https://github.com/zeroleloushe/H3ZeroStudio", target: "_blank", rel: "noopener noreferrer", title: T("Открыть репозиторий на GitHub (новая вкладка)"),
            html: '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="currentColor"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg><span>' + T("GitHub") + '</span>' })),
        h("div", { class: "h3l-row" },
          h("label", { class: "h3l-check" }, never, h("span", { class: "box", "aria-hidden": "true" }), h("span", null, T("Больше не показывать"))),
          h("i", { class: "grow" }),
          need ? h("button", { class: "h3l-btn sm", onclick: () => done() }, T("Позже")) : null,
          need ? h("button", { class: "h3l-btn primary sm", onclick: () => { done(); this.openModelDownloads(); } }, T("Перейти к загрузке"))
            : h("button", { class: "h3l-btn primary sm", onclick: () => done() }, T("Начать"))));
      const modal = this.$.welcomeModal = h("div", { class: "h3l-modal" }, box);
      modal.addEventListener("pointerdown", (e) => { if (e.target === modal) done(); });
      this.root.append(modal);
    },
    closeWelcome() { if (this.$.welcomeModal) { this.$.welcomeModal.remove(); this.$.welcomeModal = null; } },
    reopenWelcome() {
      this._welcomeChecked = true;
      this.host.get("/h3lab/models/downloads").then((s) => this.showWelcome(s)).catch(() => this.showWelcome(null));
    },

    // ---------------------------------------------------------------- the tab
    generationPresetsPanel() {
      if (!Array.isArray(this._generationPresets)) void this.loadGenerationPresets();
      const items = (this._generationPresets || []).filter(p => C.SHOW_PI_EXPERIMENTS || !Number(p.settings?.piflow_steps)), chosen = this._selectedGenerationPreset || "";
      const select = h("select", { class: "h3l-sel", "aria-label": T("Сохранённые настройки генерации") },
        h("option", { value: "", selected: !items.some((p) => p.id === chosen) },
          items.length ? T("Выберите сохранённый пресет") : T("Нет сохранённых пресетов")),
        ...items.map((p) => h("option", { value: p.id, selected: p.id === chosen }, p.name)));
      select.onchange = () => { this._selectedGenerationPreset = select.value; apply.disabled = !select.value; };
      const name = h("input", { class: "h3l-in", type: "text", maxlength: 80,
        placeholder: T("Название нового пресета"), "aria-label": T("Название нового пресета") });
      const save = h("button", { type: "button", class: "h3l-btn sm primary", disabled: true,
        onclick: () => this.changeGenerationPreset("save", "", name.value.trim()) }, T("＋ Сохранить новый"));
      name.oninput = () => { save.disabled = !name.value.trim(); };
      const apply = h("button", { type: "button", class: "h3l-btn sm", disabled: !items.some((p) => p.id === chosen),
        onclick: () => this.applySavedGenerationPreset(select.value) }, T("Применить пресет"));
      const manage = h("details", { class: "h3l-gen-manage" },
        h("summary", null, T("Управление пресетами")),
        h("div", { class: "h3l-row wrap" },
          h("button", { type: "button", class: "h3l-btn sm", onclick: () => {
            const p = items.find((x) => x.id === select.value); if (!p) return;
            const next = prompt(T("Новое название пресета"), p.name);
            if (next !== null && next.trim()) void this.changeGenerationPreset("rename", p.id, next.trim());
          } }, T("Переименовать")),
          h("button", { type: "button", class: "h3l-btn sm danger", onclick: () => {
            const p = items.find((x) => x.id === select.value); if (!p) return;
            if (confirm(T("Удалить сохранённый пресет «{0}»? Настройки проектов не изменятся.", p.name)))
              void this.changeGenerationPreset("delete", p.id);
          } }, T("Удалить"))));
      return h("section", { class: "h3l-gen-presets" },
        h("div", { class: "h3l-lbl" }, T("Мои пресеты генерации")),
        h("div", { class: "h3l-note" }, T("Сохраняют шаги, сэмплеры, разрешение, два прохода и ускорение. Модели, LoRA, промпты и готовые видео не меняются.")),
        h("div", { class: "h3l-gen-presets-grid" }, this.field(T("Новый пресет"), name), this.field(T("Сохранённые"), select)),
        h("div", { class: "h3l-row wrap" }, save, apply), manage);
    },
    renderSettings(L) {
      const g = this.p.settings, set = (k, v, opt) => this.setOnce(k, v, opt), glob = this.globScope();
      const det = (title, ...kids) => { const d = h("details", { class: "h3l-det" }, h("summary", null, title), h("div", { class: "in" }, ...kids)); if (this._setOpen === title) d.open = true; return d; };
      const num = (k, label, step, min, max, ph) => { const e = h("input", { class: "h3l-in", type: "number", step, min, max, value: g[k] || (ph ? "" : g[k]), placeholder: ph || "" });
        e.onchange = () => set(k, e.value === "" ? (ph ? 0 : C.DEFAULT_SETTINGS[k]) : Math.max(min, Math.min(max, Number(e.value)))); return this.field(label, e); };
      const sel = (k, label, list, empty) => { const opts = empty ? ["", ...list] : list;
        const e = h("select", { class: "h3l-sel" }, (opts.includes(g[k]) ? opts : [g[k], ...opts]).map((x) => h("option", { value: x, selected: x === g[k] }, x === "" ? T("как основной · {0}", empty) : x)));
        e.onchange = () => set(k, e.value); return this.field(label, e); };
      const pill = (on, label, title, fn, mode) => h("div", { class: "h3l-pill" + (on ? " on" : ""), title, onclick: fn, ...(mode ? {"data-gen-mode":mode} : {}) }, label);
      const [w, hh] = C.resolution(g), [dw, dh] = C.workResolution(g, "draft"), two = g.final_mode === "refine", luna = g.final_mode === "luna";
      const head = h("div", { class: "h3l-ph" }, h("h3", null, T("Настройки")));
      const scope = h("div", { class: "h3l-setscope" },
        h("div", { class: "h3l-pills" }, pill(glob, T("Для всех проектов"), T("Глобальные настройки: общие для всех проектов, которые им следуют"), () => !glob && this.setScope("global")),
          pill(!glob, T("Только этот проект"), T("Свои настройки проекта: изменения не затрагивают другие проекты"), () => glob && this.setScope("project"))),
        h("div", { class: "h3l-note" }, glob ? T("Изменения здесь сохраняются глобально и применяются ко всем проектам с «Для всех проектов».") : T("Этот проект хранит свои настройки (так открываются проекты прошлых версий, чтобы их клипы не устарели).")),
        !glob ? h("button", { class: "h3l-btn sm", title: T("Записать настройки этого проекта как глобальные"), onclick: () => this.projToGlobal() }, T("Сделать глобальными")) : null);
      // «Вернуть настройки по умолчанию» (between the scope block and the tabs): confirm, then reset per the scope
      const resetBtn = h("button", { class: "h3l-btn sm danger h3l-setreset", type: "button",
        title: glob ? T("Глобальные настройки и интерфейс — к значениям по умолчанию (API-ключи и проекты сохраняются)") : T("Настройки этого проекта — к глобальным (API-ключи и проекты сохраняются)"),
        onclick: () => this.askResetSettings() }, T("↺ Вернуть настройки по умолчанию"));
      // generation stages
      if (!this._mp) this.mpLoad().then(() => { if (this.tool === "settings" && this._setTab === "gen") this.renderLeft(); });
      const smp = this.opts.samplers, sch = this.opts.schedulers;
      const lowhighTotal = Math.max(2, Math.trunc(Number(g.steps) || 2));
      const [lowhighLow] = C.lowhighParams(g, lowhighTotal);
      const lowhighRequested = Math.trunc(Number(g.lowhigh_low_steps) || 0);
      const lowhighAuto = Math.max(1, Math.min(lowhighTotal - 1, Math.floor(lowhighTotal * 2 / 3 + 0.5)));
      const pendingGenMode = this.pendingGenerationMode();
      const activeGenMode = g.ultraframe_mode==="3+1"?"ultra3":g.piflow_steps === 2 ? "pi2" : g.piflow_steps === 4 ? "pi4" : g.final_mode === "full" ? "full" : g.final_mode === "luna" ? "luna" : "two";
      const displayedGenMode = pendingGenMode || activeGenMode;
      const legacyPi = !C.SHOW_PI_EXPERIMENTS && !pendingGenMode && activeGenMode.startsWith("pi");
      const uiPi = C.SHOW_PI_EXPERIMENTS && (displayedGenMode === "pi2" || displayedGenMode === "pi4");
      const uiUltra=displayedGenMode==="ultra3";
      const normalControls = !uiPi && !legacyPi && !uiUltra;
      const uiLuna = displayedGenMode === "luna";
      const uiTwo = displayedGenMode === "two" || displayedGenMode === "eros";
      const retiredMode = !pendingGenMode && (activeGenMode==="luna" || (activeGenMode==="two" && g.segmented_refine===true));
      const confirmGenMode = () => pendingGenMode ? h("div", { class: "h3l-row wrap" },
        h("span", { class: "h3l-note warn" },
          T("Выбран режим «{0}». Нажмите «Применить», чтобы изменить метод генерации.",
            pendingGenMode==="ultra3"?"UltraFrame 3+1":pendingGenMode === "full" ? T("1 этап") : pendingGenMode === "eros" ? T("2 прохода") : pendingGenMode === "two" ? T("2 этапа") : pendingGenMode === "pi2" ? T("pi-H3 · 2 шага") : pendingGenMode === "pi4" ? T("pi-H3 · 4 шага") : "Low Res → High Res")),
        h("button", { type: "button", class: "h3l-btn sm", onclick: () => this.cancelGenerationMode(), "data-gen-action":"cancel" }, T("Отмена")),
        h("button", { type: "button", class: "h3l-btn primary sm", onclick: () => this.applyGenerationMode(), "data-gen-action":"apply" }, T("Применить"))) : null;
      const lowhighSplit = h("select", { class: "h3l-sel" },
        h("option", { value: 0, selected: lowhighRequested === 0 }, T("Авто · {0} Low + {1} High", lowhighAuto, lowhighTotal - lowhighAuto)),
        ...Array.from({ length: lowhighTotal - 1 }, (_, i) => {
          const n = i + 1;
          return h("option", { value: n, selected: lowhighRequested === n }, T("{0} Low + {1} High", n, lowhighTotal - n));
        }));
      lowhighSplit.onchange = () => set("lowhigh_low_steps", Number(lowhighSplit.value));
      const stages = det(T("Генерация"),
        h("div", { class: "h3l-pills" },
          pill(displayedGenMode === "full", T("1 этап"), T("«Сгенерировать» сразу делает {0}×{1}", w, hh), () => this.chooseGenerationMode("full"), "full"),
          pill(uiTwo && !retiredMode, T("2 прохода"), T("Основной двухпроходный режим: черновик → обученный апскейл → доработка. Стандартные параметры: 8+3, LCM, SLA 13%."), () => this.chooseGenerationMode("eros"), "eros"),
          pill(displayedGenMode==="ultra3","UltraFrame 3+1","DWD / Ref2VA",()=>this.chooseGenerationMode("ultra3"),"ultra3"),
          C.SHOW_PI_EXPERIMENTS ? pill(uiPi, T("π pi-H3 · DWD"), T("pi4 · RGB Recycle + Scene Ref"), () => this.chooseGenerationMode("pi4")) : null),
        confirmGenMode(),
        retiredMode ? h("div",{class:"h3l-note warn"},T("Архивный режим сохранён для совместимости. Выберите 2 прохода или 1 этап и нажмите «Применить», чтобы перейти. Старые дубли и кэш не удаляются.")):null,
        h("div", { class: legacyPi ? "h3l-note warn" : "h3l-note" }, legacyPi
          ? T("Legacy · pi-H3 ({0} шага). Сохранённые параметры работают как прежде. Выберите обычный режим и нажмите «Применить», чтобы отключить pi. Пятикадровые стыки перейдут на стандартное перекрытие; потребуется пересчёт изменённых отрезков.", g.piflow_steps)
          : uiPi ? T("pi-H3: одноэтапная генерация, {0} шага(ов), Euler, CFG 1 и расписание pi-Flow задаются автоматически.", displayedGenMode === "pi2" ? 2 : 4)
          : uiLuna ? T("Low Res: {0} шаг(ов), High Res: {1} шаг(ов). Масштаб — доля конечной ширины и высоты; High Res denoise управляет начальной σ второго прохода. Внешние SIGMAS не используются.", lowhighLow, lowhighTotal - lowhighLow)
          : uiUltra ? "UltraFrame: Stage 1 (50%) \u2192 selected H3 latent upscaler x2 \u2192 DWD Stage 2. Kitchen, Euler, CFG 1. Ref-Delta-Fused / Singularity pruned only, no extra LoRA. Image refs, 22-frame overlap." 
          : uiTwo ? T("2 этапа: каждый отрезок сначала черновиком {0}×{1}, затем сразу чистовик — апскейл и доработка до {2}×{3} (композиция, движение и звук черновика сохраняются).", dw, dh, w, hh)
          : T("1 этап: каждый отрезок сразу в {0}×{1}.", w, hh)),
        normalControls ? h("div", { class: "h3l-note" }, T("Сначала выберите режим выше, затем нажмите «Применить». «Черновик» клипа использует параметры «Прохода 1» ниже.")) : null,
        uiPi ? h("div", { class: "h3l-note warn" },
          T("Экспериментальный pi-H3 DWD: только pruned-модель MiniMax H3, готовые кадры декодирует DWD вместо видео-VAE (видео-VAE остаётся для референсов, аудио-VAE — для звука), final_step_size_scale 0.60. Нужен пресет с pruned-моделью и отключённые входы MODEL, SAMPLER и SIGMAS ноды H3ZeroStudio.")) : null,
        uiPi ? h("div", { class: "h3l-grid2" },
          this.field(T("Шаги pi-H3"), h("div", { class: "h3l-pills" },
            pill(g.piflow_steps !== 4, "2", T("2 шага · max_raw_t 0.930"), () => this.setPiSteps(2)),
            pill(g.piflow_steps === 4, "4", T("4 шага · max_raw_t 0.960"), () => this.setPiSteps(4)))),
          this.field(T("Адаптер DWD (LoRA)"), h("div", { class: "h3l-note" },
            T("Адаптер привязан к числу шагов: у 2 шагов своя привязка, у 4 — своя. Файл берётся из папок loras.")))) : null,
        uiPi ? h("div", { class: "h3l-grid2" },
          this.field(T("Адаптер DWD (LoRA) · 2 шага"), (() => {
            const loras = (this._mp?.files?.lora || []).slice().sort((a, b) => a.localeCompare(b, undefined, { sensitivity: "base" }));
            const sel = h("select", { class: "h3l-sel", title: T("Файл адаптера для расписания в 2 шага") },
              h("option", { value: "", selected: !g.piflow_lora2 }, T("авто · pi_h3_2step_dwd_adapter_int8_convrot.safetensors")),
              ...loras.map((f) => h("option", { value: f, selected: f === g.piflow_lora2 }, f)),
              g.piflow_lora2 && !loras.includes(g.piflow_lora2) ? h("option", { value: g.piflow_lora2, selected: true }, g.piflow_lora2) : null);
            sel.onchange = () => set("piflow_lora2", sel.value);
            return sel;
          })()),
          this.field(T("Адаптер DWD (LoRA) · 4 шага"), (() => {
            const loras = (this._mp?.files?.lora || []).slice().sort((a, b) => a.localeCompare(b, undefined, { sensitivity: "base" }));
            const sel = h("select", { class: "h3l-sel", title: T("Файл адаптера для расписания в 4 шага") },
              h("option", { value: "", selected: !g.piflow_lora4 }, T("авто · pi_h3_4step_dwd_adapter_int8_convrot.safetensors")),
              ...loras.map((f) => h("option", { value: f, selected: f === g.piflow_lora4 }, f)),
              g.piflow_lora4 && !loras.includes(g.piflow_lora4) ? h("option", { value: g.piflow_lora4, selected: true }, g.piflow_lora4) : null);
            sel.onchange = () => set("piflow_lora4", sel.value);
            return sel;
          })())) : null,
        uiPi ? h("div", { class: "h3l-note" }, "PI4: RGB Recycle + Scene Ref. Model / Attention: user selection.") : null,
        uiPi ? this.toggle(T("pi-H3: RGB overlap (experimental)"),g.piflow_reencode_overlap===true,v=>set("piflow_reencode_overlap",v),T("Encode previous DWD overlap through video VAE; preserve the original audio and pixels. Compare against standard Extend.")) : null,
        uiPi ? this.field("pi context (experimental)", (() => {
          const el = h("select", {class:"h3l-sel"}, ...[["off","Off / RGB recycle only"],["taper_noise","Taper noise"],["color_anchor","Color anchor"],["history_anchor","History anchor (old)"],["history_first","History + First (17+1 pilot)"],["wangp_history_window","WanGP History Window (pilot)"],["freq_anchor_h25","Frequency Anchor H25"],["freq_anchor_h50","Frequency Anchor H50"],["freq_anchor_midhigh","Frequency Anchor Mid/High"],["freq_anchor_midhigh_color","Frequency Anchor Mid/High + Color"],["local_anchor_luma","Local Anchor L1 Luma"],["local_anchor_chroma","Local Anchor L2 Luma + Chroma"],["local_anchor_hotspot","Local Anchor L3 + Highlights"],["local_anchor_protect","Local Anchor L4 + Edge Protection"]].map(([value,label]) => h("option",{value,selected:(g.pi_context_prepare||"off")===value},label)));
          el.onchange=()=>set("pi_context_prepare",el.value);return el;
        })()) : null,
        uiPi && g.pi_context_prepare==="history_first" ? h("div",{class:"h3l-note"},"Requires RGB overlap, Keyframe, unlocked Original/Overlap, 1 overlap block, Audio Guide Only, no latent norm. Lab timeline retained.") : null,
        normalControls ? h("div", { class: "h3l-lbl" }, T("Основной проход"), h("em", null, uiTwo ? T("по умолчанию для этапов") : uiLuna ? T("общее число шагов для Low + High") : T("единственный этап"))) : null,
        normalControls ? h("div", { class: "h3l-grid3" }, num("steps", T("шаги"), 1, 1, 200), num("cfg", "cfg", 0.1, 0, 30), num("denoise", "denoise", 0.01, 0, 1)) : null,
        uiLuna ? h("div", { class: "h3l-grid3" },
          this.field(T("Шаги Low / High"), lowhighSplit),
          num("lowhigh_scale", T("Масштаб Low Res"), 0.01, 0.25, 1),
          num("lowhigh_denoise", T("Denoise High Res"), 0.01, 0.10, 1)) : null,
        uiLuna ? this.field("High Res mode",(() => {
          const el=h("select",{class:"h3l-sel"},...[["split","Split (original)"],["clean","Clean Refine (keep audio)"],["tiled","Tiled Refine (DENO, experimental)"]].map(([value,label])=>h("option",{value,selected:(g.high_mode||"split")===value},label)));
          el.onchange=()=>set("high_mode",el.value);return el;
        })()) : null,
        uiLuna && g.high_mode==="tiled" ? h("div",{class:"h3l-grid2"},num("tile_width","Tile width (px)",32,256,8192),num("tile_height","Tile height (px)",32,256,8192),num("tile_overlap_x","Overlap X (px)",32,32,4096),num("tile_overlap_y","Overlap Y (px)",32,32,4096)) : null,
        uiLuna && g.high_mode==="tiled" ? h("div",{class:"h3l-note"},"DENO: Euler / CFG 1; audio frozen; no external sampler or pi-H3.") : null,
        (uiLuna&&g.high_mode==="tiled"||uiTwo&&g.chain_tiled) ? this.field("Tile VRAM class",h("div",{class:"h3l-row wrap"},
          h("select",{class:"h3l-sel",onchange:e=>set("motion_tile_vram",Number(e.target.value))},...[0,16,24,32].map(v=>h("option",{value:v,selected:Number(g.motion_tile_vram||0)===v},v?String(v)+" GB (heuristic)":"Manual"))),
          h("button",{type:"button",class:"h3l-btn sm",onclick:async()=>{
            try{
              const info=await this.host.get("/system_stats");
              const gpu=(info?.devices||[]).find(x=>x.type==="cuda");
              const n=Number(gpu?.vram_total)/2**30;
              if(!Number.isFinite(n)||n<15)throw new Error("No supported active CUDA device (16 GB class or greater)");
              const size=n>=31?32:n>=23?24:16;
              set("motion_tile_vram",size);
              this.toast?.("Tile preset: "+size+" GB ("+gpu.name+")");
            }catch(e){this.toast?.(String(e.message||e),true);}
          }},"Auto GPU"))) : null,
        this.toggle("Unload text encoder after conditioning",g.unload_text_encoder===true,v=>set("unload_text_encoder",v)),
        uiLuna ? this.toggle(T("Эксперимент: Karras ρ=7 для High Res"), g.high_sigma_schedule === "karras7",
          (v) => set("high_sigma_schedule", v ? "karras7" : "default"),
          T("Меняет интервалы тех же шагов High Res. Ускорение и улучшение качества не подтверждены; обычный режим рекомендуется.")) : null,
        normalControls ? h("div", { class: "h3l-grid2" }, sel("sampler", T("сэмплер"), smp),
          this.field(T("расписание"), this.schedSel(g.scheduler, sch, (v) => set("scheduler", v),
            { value: g.sigmas, onch: (t) => set("sigmas", t, { coalesce: "sigmas", render: "none" }) }))) : null,
        uiPi ? h("details", { class: "h3l-gen-manage" }, h("summary", null, T("Дополнительно · shift видео/аудио")),
          h("div", { class: "h3l-note" }, T("Shift применяется к модели до pi-Flow Scheduler. Менять только для осознанных экспериментов.")),
          h("div", { class: "h3l-grid2" }, num("shift_video", T("shift видео"), 0.1, 0, 100), num("shift_audio", T("shift аудио"), 0.1, 0.01, 100)))
          : (legacyPi || uiUltra) ? null : h("div", { class: "h3l-grid2" }, num("shift_video", T("shift видео"), 0.1, 0, 100), num("shift_audio", T("shift аудио"), 0.1, 0.01, 100)),
        normalControls ? h("div", { class: "h3l-note" }, T("Turbo LoRA Ref2VA: 4 шага, cfg 1. Без LoRA — ~20 шагов. shift видео 0 — расписание модели. fps — всегда 24 (H3). LCM даёт лучший звук, но слабее движение и картинку.")) : null);
      const scale = h("select", { class: "h3l-sel" }, C.DRAFT_SCALES.map((k) => { const [a, b] = C.workResolution({ ...g, quality: "draft", draft_scale: k }, "draft"); return h("option", { value: k, selected: Number(g.draft_scale) === k }, T("{0} Мп · {1}×{2} ({3}%)", (a * b / 1e6).toFixed(2), a, b, Math.round(k * 100))); }));
      scale.onchange = () => set("draft_scale", Number(scale.value));
      const segmentedOn = retiredMode && g.segmented_refine === true;
      const st1 = det(T("Черновик = Проход 1"),
        segmentedOn ? h("div",{class:"h3l-note"},T("Архивный Segmented HiRes: {0}×{1} ({2} Мп). Для изменения режима выберите 2 прохода.",dw,dh,(dw*dh/1e6).toFixed(3))) : this.field(T("Размер"), scale),
        h("div", { class: "h3l-grid2" }, num("draft_steps", T("шаги"), 1, 0, 200, String(g.steps)), num("draft_cfg", "cfg", 0.1, 0, 30, String(g.cfg))),
        h("div", { class: "h3l-grid2" }, sel("draft_sampler", T("сэмплер"), smp, g.sampler),
          this.field(T("расписание"), this.schedSel(g.draft_scheduler, sch, (v) => set("draft_scheduler", v),
            { value: g.draft_sigmas, onch: (t) => set("draft_sigmas", t, { coalesce: "dsigmas", render: "none" }) },
            T("как основной · {0}", g.scheduler)))),
        h("div", { class: "h3l-note" }, T("Это единые параметры «Черновика» и первого прохода обоих HiRes-режимов. Пустые значения наследуются от основного прохода; изменения здесь сразу отражаются везде.")));
      const sig = h("select", { class: "h3l-sel", title: T("σ старта доработки: 0.25–0.45 сохраняет черновик и добавляет детали") },
        [0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6, 0.7].map((v) => h("option", { value: v, selected: Math.abs(Number(g.refine_sigma) - v) < 1e-6 }, `σ ${v.toFixed(2)}` + (v === 0.4 ? T(" · рекоменд.") : v > 0.45 ? T(" · сильно") : ""))));
      sig.onchange = () => set("refine_sigma", Number(sig.value));
      const modeSel = h("select", { class: "h3l-sel", "data-hires-field":"schedule" },
        h("option", { value: "sigma", selected: g.refine_schedule_mode !== "basic" }, T("Абсолютная σ · предыдущий HiRes")),
        h("option", { value: "basic", selected: g.refine_schedule_mode === "basic" }, T("BasicScheduler · как в исходном графе")));
      modeSel.onchange = () => set("refine_schedule_mode", modeSel.value);
      const uc = this.upCaps();
      const upscaleNames = [...(uc?.learned_models || []), ...(uc?.experimental_models || [])].filter(n=>!n.endsWith("::direct"));
      const currentUpscale = g.upscale_model || "";
      const upscaleOptions = currentUpscale && !upscaleNames.includes(currentUpscale)
        ? [currentUpscale, ...upscaleNames] : upscaleNames;
      const upscaleSel = h("select", { class: "h3l-sel", "data-hires-field":"upscaler", title: T("Обученная H3-модель для увеличения латента перед вторым проходом. 2D экономичнее, 3D лучше учитывает движение; доступность зависит от установленных нод.") },
        h("option", { value: "", selected: !currentUpscale }, T("Авто · первая совместимая модель")),
        ...upscaleOptions.map((n) => h("option", { value: n, selected: n === currentUpscale },
          n.startsWith("steppe_h3_video_") ? (n.endsWith("::direct") ? "Steppe x2 -> VAE (experimental, 1 segment)" : "Steppe x2 + H3 refine (experimental)") :
          (n.includes("2d_conv") ? "2D · " : n.includes("3d_conv") ? "3D · " : "") + n)));
      upscaleSel.onchange = () => set("upscale_model", upscaleSel.value);
      const steppeNote = currentUpscale.startsWith("steppe_h3_video_") ? h("div",{class:"h3l-note"},T("Steppe: draft 50%, final dimensions divisible by 64, 24 fps unchanged. Direct mode: one fresh segment; no H3 refiner. No SDPA/SOL.")) : null;
      const st2 = det(T("Проход 2 — доработка"),
        steppeNote,
        this.field(T("Алгоритм расписания второго прохода"), modeSel),
        h("div", { class: "h3l-grid2" },
          g.refine_schedule_mode === "basic"
            ? num("refine_denoise", T("Denoise (доля расписания)"), 0.05, 0.1, 1.0)
            : this.field(T("Начальная σ"), sig),
          num("refine_steps", T("шаги"), 1, 0, 200, String(C.passSteps({ ...g, refine_steps: 0 }, Number(g.steps), "refine")))),
        h("div", { class: "h3l-grid2" }, sel("refine_sampler", T("сэмплер"), smp, g.sampler),
          this.field(T("расписание"), this.schedSel(g.refine_scheduler, sch, (v) => set("refine_scheduler", v),
            { value: g.refine_sigmas, onch: (t) => set("refine_sigmas", t, { coalesce: "rsigmas", render: "none" }) },
            T("как основной · {0}", g.scheduler)))),
        h("div", { class: "h3l-grid2" }, num("refine_cfg", "cfg", 0.1, 0, 30, String(g.cfg)), h("div")),
        this.toggle("Chain Tiled Refine (experimental)",g.chain_tiled===true,v=>set("chain_tiled",v),"Refine cached drafts sequentially, keep preceding high-resolution overlap and original audio; Euler CFG 1, DENO required."),
        g.chain_tiled ? h("div",{class:"h3l-grid2"},num("tile_width","Tile width (px)",32,256,8192),num("tile_height","Tile height (px)",32,256,8192),num("tile_overlap_x","Overlap X (px)",32,32,4096),num("tile_overlap_y","Overlap Y (px)",32,32,4096)) : null,
        h("div", { class: "h3l-grid2" },
          num("refine_seed", T("Сид чистовика (-1 = как черновик)"), 1, -1, Number.MAX_SAFE_INTEGER),
          h("div", { class: "h3l-row wrap" },
            h("button", { type: "button", class: "h3l-btn sm", onclick: () => set("refine_seed", Math.floor(Math.random() * 2147483647)) }, T("🎲 Новый сид")),
            h("button", { type: "button", class: "h3l-btn sm", disabled: Number(g.refine_seed) < 0, onclick: () => set("refine_seed", -1) }, T("Как у черновика")))),
        this.field(T("Модель латентного апскейлера"), upscaleSel),
        h("div", { class: "h3l-note" }, T("2D-модель (LBH) чуть сдвигает геометрию: на стыке с исходным видеом лучше 3D — встроенная MiniMaxH3LatentUpscaleWithModel.")),
        this.field(T("Промпт второго прохода (пусто = промпт отрезка)"), (() => {
          const rp = h("textarea", { class: "h3l-ta sm", spellcheck: "false",
            placeholder: T("Enhance this video with sharp, crisp details while preserving a natural photorealistic appearance.") });
          rp.value = g.refine_prompt || "";
          rp.oninput = () => set("refine_prompt", rp.value, { coalesce: "refp", render: "none" });
          return rp;
        })()),
        h("div", { class: "h3l-note" }, T("Второй проход может добивать детали, а не переописывать сцену: с пустым полем он получает промпт отрезка, с текстом — только этот текст (референсы те же).")),
        this.toggle(T("Эксперимент · фото персонажей во 2-м проходе"), !!g.refine_identity_images,
          (v) => set("refine_identity_images", v),
          T("Если карточка персонажа состоит из нескольких фотографий и голоса, первый снимок будет передан во второй проход как Picture вместо псевдовидео. Голос останется Audio. Оригинальный HiRes не меняется, пока переключатель выключен.")),
        h("div", { class: "h3l-note" }, T("Для усиления сходства с референсом включите фото персонажей во 2-м проходе. Это A/B-эксперимент: в кэш записывается отдельный результат, а дополнительный референс может увеличить подготовку.")),
        this.upStretchNote ? this.upStretchNote() : null,
        h("div", { class: "h3l-note" }, T("Рефайнер запускается независимо после полного первого прохода. Звук сохраняется из первого прохода без изменений. Смена модели апскейлера создаёт новый ключ кэша.")),
        g.refine_schedule_mode === "basic"
          ? h("div", { class: "h3l-note warn" }, T("Важно: Denoise 0,30 — доля расписания, НЕ σ 0,30. Из-за H3 shift фактическая стартовая σ может быть значительно выше; точное значение появится в логе перед генерацией."))
          : null);
      // Stock and independent HiRes now share the controls above; no duplicate forms or sidebar tabs.
      const hiresAdvanced = det(T("2 прохода · дополнительные профили"),
        h("div", { class: "h3l-note" }, T("2 этапа: готовый черновик → обученный латентный 3D-апскейл → новая доработка видео. Сэмплер, расписание, шаги и CFG настраиваются отдельно для каждого прохода ниже.")),
        h("div", { class: "h3l-row wrap" },
          h("button", { type: "button", class: "h3l-btn primary sm",
            title: T("Стандартный профиль: LCM/simple 8 → LCM/linear_quadratic 3, BasicScheduler denoise 0,30; SLA 13%, старт 0,2."),
            onclick: () => this.applyErosMain(), "data-hires-preset":"eros" }, T("★ Стандартные параметры · 8+3")),
          h("button",{type:"button",class:"h3l-btn sm",onclick:()=>this.applyErosFast(),"data-hires-preset":"eros-fast",title:T("Быстрый профиль: 4+2, LCM/simple → LCM/linear_quadratic, denoise 0,30, SLA 13% со старта 0,2.")},T("Быстрый профиль 4+2"))),
        h("details", { class: "h3l-gen-manage" },
          h("summary", null, T("Варианты разреженного внимания")),
          h("div", { class: "h3l-note" }, T("Стандартный профиль: черновик 8 шагов LCM/simple на низком разрешении → обученный латентный апскейл → 3 шага linear_quadratic при denoise 0,30 на том же сиде. Звук берётся из первого прохода, разрежение начинается с 20 % расписания. Резкость второго прохода зависит от разрежения: для сравнения с плотным вниманием выключите VSA в «Ускорении».")),
          h("div", { class: "h3l-row wrap" },
            h("button", { type: "button", class: "h3l-btn sm",
              title: T("LCM/simple 8 шагов → 3 шага linear_quadratic при denoise 0,30; VSA 10 %, старт с 0,2; черновик 55 %."),
              onclick: () => this.applyErosProfile(false) }, T("VSA 10 %")),
            h("button", { type: "button", class: "h3l-btn sm",
              title: T("То же расписание с SLA 13 %: обученный выбор блоков внимания (нужен Triton)."),
              onclick: () => this.applyErosProfile(true) }, T("SLA 13 %"))),
          h("div", { class: "h3l-note" }, T("Для 1.0 Мп кадра 4:3 (1184×896) процент черновика 55 % даёт ~0.3 Мп в первом проходе — как в исходном графе."))),
        h("details", { class: "h3l-gen-manage" },
          h("summary", null, T("Альтернативные профили HiRes")),
          h("button",{type:"button",class:"h3l-btn sm",onclick:()=>this.applyHiResWinner(1),"data-hires-preset":"1"},T("HiRes 8+3 · Euler/beta57")),
          h("button", { type: "button", class: "h3l-btn sm",
            title: T("8 шагов Euler/beta57 → 3 шага ER-SDE/simple; BasicScheduler denoise 0,30; масштаб основы 55%."),
            onclick: () => this.applyHiResWinner(2), "data-hires-preset":"2" }, T("Результат №2 · Другая комбинация"))),
        h("div", { class: "h3l-row wrap" },
          h("button", { type: "button", class: "h3l-btn sm", disabled: g.refine_schedule_mode === "basic" || undefined,
            onclick: () => set("refine_schedule_mode", "basic") }, g.refine_schedule_mode === "basic" ? T("✓ BasicScheduler") : T("BasicScheduler + свой сэмплер")),
          h("button", { type: "button", class: "h3l-btn sm", disabled: g.refine_schedule_mode !== "basic" || undefined,
            onclick: () => set("refine_schedule_mode", "sigma") }, g.refine_schedule_mode === "basic" ? T("Вернуть абсолютную σ") : T("✓ Абсолютная σ"))),
        h("div", { class: "h3l-note" }, T("Шаги, CFG, разрешение и shift находятся выше, в общих параметрах «Генерации».")),
        h("div", { class: "h3l-note" }, T("Оба профиля применяются только к текущему проекту и не запускают генерацию. Настройка «фото персонажей во 2-м проходе» сохраняется при выборе профиля: она пока не участвовала в сравнении №1/№2.")),
        h("div", { class: "h3l-note warn" }, T("Для честного A/B сравнения сохраняйте одинаковые сид, референсы и текст. Внешние KSAMPLER/SIGMAS могут переопределять параметры. BasicScheduler denoise 0,30 — не абсолютная σ 0,30.")));
      // extension & audio
      const ovSel = h("select", { class: "h3l-sel" }, Array.from({ length: C.MAX_OVERLAP_BLOCKS + 1 }, (_, o) => h("option", { value: o, selected: Number(g.overlap_blocks) === o }, this.ovLabel(o))));
      ovSel.onchange = () => set("overlap_blocks", Number(ovSel.value));
      const acSel = h("select", { class: "h3l-sel" }, [0, 1, 1.5, 2, 3, 4].map((v) => h("option", { value: v, selected: Number(g.audio_context_sec || 0) === v }, v ? T("{0} с прошлого звука", v) : T("только перекрытие"))));
      acSel.onchange = () => set("audio_context_sec", Number(acSel.value));
      const phrase = h("textarea", { class: "h3l-ta sm", spellcheck: "false" }); phrase.value = g.continuity_phrase;
      phrase.oninput = () => set("continuity_phrase", phrase.value, { coalesce: "phrase", render: "none" });
      const xf = (() => { if (!g.audio_xfade) return null; const r = h("input", { class: "h3l-range", type: "range", min: 0.1, max: 1, step: 0.05, value: g.audio_xfade_sec }); const v = h("div", { class: "h3l-val" }, T("{0} с", Number(g.audio_xfade_sec).toFixed(2)));
        const sp = () => r.style.setProperty("--p", ((r.value - 0.1) / 0.9 * 100) + "%"); sp();
        r.oninput = () => { sp(); v.textContent = T("{0} с", Number(r.value).toFixed(2)); set("audio_xfade_sec", Number(r.value), { coalesce: "xf", render: "none" }); };
        return h("div", { class: "h3l-row" }, r, v); })();
      const extGroup=(label,...kids)=>h("details",{class:"h3l-gen-manage"},h("summary",null,T(label)),...kids);
      const nativeExt=["lf_protected","lf_guide","lf_av_tail","lf_audio_tail"].includes(g.continuation_method);
      const nativePi=["lf_pi_protected","lf_pi_guide"].includes(g.continuation_method);
      const chooseNative=(mode)=>this.mutate(p=>{
        p.settings.settings_scope="project";
        this.leaveLegacyPi(p);
        Object.assign(p.settings,{continuation_method:mode,context_carry:"latent",lock_overlap:true,legacy_continuation:false,video_ramp_frames:0,latent_norm:"off",anchor:0,ld_context:"off",motion_masked_hold:false,motion_drop:0,motion_sparse_after:0,chain_tiled:false,draft_from_final:false,audio_context_sec:0,motion_decode_context:0,motion_disk_decode:false});
        if(p.settings.final_mode==="luna")p.settings.final_mode="full";
        if(["lf_av_tail","lf_audio_tail"].includes(mode))p.settings.overlap_blocks=2;
      });
      const autoIndex=this.sel;
      const autoSeg=this.p.segments[autoIndex];
      const autoPrev=this.p.segments[autoIndex-1];
      const autoReady=g.continuation_method==="lf_guide" && g.final_mode==="full" && !g.piflow_steps && autoIndex>0 && autoSeg?.link==="extend" && !autoSeg.pin && !autoSeg.freeze && !autoSeg.locked && !autoSeg.result && !autoSeg.takes?.length && !!autoPrev?.result?.key && !this.isStale(autoIndex-1) && !this.run.active;
      const autoResolve=async(profile)=>{
        if(!autoReady||this._lfAutoBusy)return;
        this._lfAutoBusy=true;
        const before=JSON.stringify(this.p);
        try{
          const answer=await this.host.call("/h3lab/lf_auto_resolve",{project:JSON.parse(before),index:autoIndex,profile});
          if(this.run.active||JSON.stringify(this.p)!==before)throw new Error(T("Проект изменился во время анализа; повторите расчёт."));
          this.mutate(p=>Object.assign(p.segments[autoIndex],answer.segment));
          this.toast(T("AUTO {0}: стык {1}, перекрытие {2} кадр.",profile,autoIndex+1,answer.report.selected_frames));
        }catch(e){this.toast(T("Не удалось рассчитать AUTO: ")+(e.message||e),true);}
        finally{this._lfAutoBusy=false;}
      };
      const ext = det(T("Продление и звук"),
        h("div",{class:"h3l-lbl"},T("Способ продолжения видео")),
        h("div",{class:"h3l-pills"},
          pill(g.continuation_method==="lf_protected","Protected",T("Нативная маска: фиксирует хвост предыдущего отрезка"),()=>chooseNative("lf_protected")),
          pill(g.continuation_method==="lf_guide","Guide",T("Скрытый префикс пересэмплируется с латентным ориентиром"),()=>chooseNative("lf_guide")),
          pill(g.continuation_method==="lf_av_tail","AV Tail 39",T("Эксперимент: декодировать 39 кадров и звук предыдущего дубля, заново кодировать VAE. Требуется 39 кадров на каждом Extend. Pass 2 сохраняет обычный Protected."),()=>chooseNative("lf_av_tail")),
          pill(g.continuation_method==="lf_audio_tail","Guide + Audio Tail",T("Experimental: native Guide video latent, re-encoded 65 audio tokens. 39-frame overlap. Pass 2 protected."),()=>chooseNative("lf_audio_tail"))),
        g.continuation_method==="lf_av_tail"?h("div",{class:"h3l-note warn"},T("Экспериментальный Ref2VA AV Tail · 39 кадров, 65 аудиотокенов. GPU: проверен запуск; возможен резкий визуальный стык. Не меняет ручные перекрытия. Без pi-Flow и внешней звуковой дорожки.")):null,
        g.continuation_method==="lf_audio_tail"?h("div",{class:"h3l-note warn"},T("Experimental: Guide video + Audio Tail. 39 frames, 65 audio tokens; audio VAE and audio lock required. No locked external track, pi-Flow or UltraFrame.")):null,
        nativeExt?h("div",{class:"h3l-note"},T("Ref2VA · исходные референсы · нативное AV-перекрытие. Для ручного режима начните с 22 кадров.")):null,
        nativePi?h("div",{class:"h3l-note warn"},T("Активна тестовая ветка pi-Flow. Выбор обычного режима продления отключит pi.")):null,
        !nativeExt&&!nativePi?h("div",{class:"h3l-note warn"},T("Текущий архивный способ: {0}. Настройки сохранены. Для Ref2VA доступны проверенные режимы продления.",g.continuation_method)):null,
        this.field(T("Ручное перекрытие по умолчанию"),ovSel),
        h("div",{class:"h3l-note"},T("Перекрытие отдельного стыка задаётся в карточке отрезка. Изменение значения по умолчанию не заменяет ручные настройки отрезков.")),
        h("div",{class:"h3l-lbl"},T("AUTO · выбранный стык")),
        h("div",{class:"h3l-row wrap"},
          h("button",{type:"button",class:"h3l-btn sm",disabled:!autoReady,onclick:()=>autoResolve("balanced"),title:"5 / 22 / 39"},T("AUTO Balanced")),
          h("button",{type:"button",class:"h3l-btn sm",disabled:!autoReady,onclick:()=>autoResolve("safe"),title:"22 / 39 / 56"},T("AUTO Safe"))),
        h("div",{class:"h3l-note"},autoReady?T("Анализирует AV-латенты предыдущего готового отрезка и подбирает перекрытие. Длительность видимой части не меняется."):T("Для AUTO выберите Guide, 1 этап, новый отрезок-продолжение после готового неизменённого отрезка. Расчёт выполняется перед генерацией выбранного стыка; не для всей очереди сразу.")),
        autoSeg?.lf_auto_profile?h("div",{class:"h3l-note"},T("Последний расчёт AUTO: {0}",autoSeg.lf_auto_profile)):null,
        h("div",{class:"h3l-lbl"},T("Непрерывность звука"),h("em",null,T("для генерируемого звука"))),
        h("div",{class:"h3l-note"},T("Зафиксированная аудиодорожка остаётся приоритетной. Продление звука не заменяет отдельные голосовые референсы персонажей.")),
        this.toggle(T("Продолжать звук прошлого отрезка"), g.audio_seam_lock, (v) => set("audio_seam_lock", v), T("Аудио-латент перекрытия фиксируется хвостом предыдущего отрезка")),
        this.toggle(T("Кроссфейд на стыке"), g.audio_xfade, (v) => set("audio_xfade", v), T("Различный звук — плавный переход внутри перекрытия; тот же звук — короткая склейка без провала")),
        xf,
        this.toggle(T("Выравнивать громкость на стыке"), g.audio_match, (v) => set("audio_match", v), T("RMS у стыка, до ±6 дБ, возврат за 2 с")),
        this.toggle(T("Убирать щелчки на склейках"), g.audio_declick !== false, (v) => set("audio_declick", v), T("Жёсткие склейки звука (новая сцена, футаж, края экспорта и обрезки): плавное затухание ~5 мс с каждой стороны вместо щелчка")),
        extGroup("Дополнительно · звук",
          this.field(T("Контекст прошлого звука"),acSel),
        this.field(T("Громкость фильма"), (() => {
          const modes = [[ "off", "off" ], [ "peak", "peak −1 dB" ], [ "lufs-14", "−14 LUFS" ], [ "lufs-16", "−16 LUFS" ], [ "lufs-18", "−18 LUFS" ]];
          const cur = String(g.audio_normalize || "off");
          const sel = h("select", { class: "h3l-sel" }, modes.map(([v, label]) =>
            h("option", { value: v, selected: cur === v }, label)));
          sel.onchange = () => set("audio_normalize", sel.value);
          return sel;
        })()),
        h("div", { class: "h3l-note" }, T("Нормализация итогового фильма: «peak» поднимает самый громкий сэмпл до −1 dB, LUFS-режимы выравнивают интегральную громкость по BS.1770 (−14 — стриминг, −16…−18 — запас для последующего монтажа). Звук отрезков и выравнивание на стыках не меняются")),
        this.toggle(T("Приглушать фон в паузах (гейт)"), g.audio_gate, (v) => set("audio_gate", !!v),
          T("Что тише порога, то считается паузой и уходит вниз на глубину; речь не трогается. Порог — RMS в дБ, поэтому реальный фон читается примерно на 10 дБ ниже того, что видно по пикам")),
        g.audio_gate ? h("div", { class: "h3l-grid2" },
          num("audio_gate_threshold", T("порог, dB RMS"), 1, -80, -10),
          num("audio_gate_depth", T("глубина, dB"), 1, 3, 40)) : null,
        this.field(T("Шумоподавление (спектральное)"), (() => {
          const modes = [["off", "off"], ["light", "light"], ["medium", "medium"], ["strong", "strong"]];
          const cur = String(g.audio_denoise || "off");
          const sel = h("select", { class: "h3l-sel" }, modes.map(([v, label]) =>
            h("option", { value: v, selected: cur === v }, label)));
          sel.onchange = () => set("audio_denoise", sel.value);
          return sel;
        })()),
        h("div", { class: "h3l-note" }, T("Спектральный гейт вычитает ровный фон по частотам: light — мягко, medium — для шумных исходников, strong — агрессивно (на музыке слышны артефакты). Работает на итоговом миксе до гейта в паузах и нормализации")),
        this.toggle(T("Лимитер пиков"), g.audio_limiter !== false, (v) => set("audio_limiter", !!v),
          T("Мягко опускает только то, что выше −1 dB, с отпусканием ~80 мс — вместо общего понижения всего фильма из-за одного горячего пика"))),
        h("div",{class:"h3l-lbl"},T("Стабилизация цвета сцены")),
        (g.segmented_refine||g.piflow_steps||g.continuation_method==="h3studio"||g.final_mode==="luna")
          ? h("div",{class:"h3l-note"},T("В выбранном архивном или специальном режиме используется собственная цветокоррекция. Эта настройка сохранится для обычной генерации, но сейчас не применяется.")):null,
        this.toggle(T("Стабилизация по первому отрезку"),g.scene_palette_anchor!==false,v=>set("scene_palette_anchor",!!v),
          T("Фиксированный эталон яркости и контраста RGB первого отрезка. Новый Cut сбрасывает эталон. Включено по умолчанию для обычной генерации; pi-Flow и архивный Studio не затрагиваются.")),
        g.scene_palette_anchor!==false?(()=>{
          const modes=[["0.50","0.50 · "+T("Мягкая")],["0.85","0.85 · "+T("Усиленная")],["1.00","1.00 · "+T("Длинная сцена")],["custom",T("Вручную")]];
          const sel=h("select",{class:"h3l-sel","data-scene-palette-mode":"1"},modes.map(([key,label])=>h("option",{value:key},label)));
          const r=h("input",{class:"h3l-range",type:"range",min:0,max:1,step:.05,value:g.scene_palette_strength??1,"data-scene-palette-strength":"1"});
          const v=h("div",{class:"h3l-val"},Number(r.value).toFixed(2));
          const modeFor=value=>{const key=Number(value).toFixed(2);return modes.some(([id])=>id===key)?key:"custom";};
          sel.value=modeFor(g.scene_palette_strength??1);
          sel.onchange=()=>{
            if(sel.value==="custom"){r.focus();return;}
            const strength=Number(sel.value);
            r.value=String(strength);v.textContent=strength.toFixed(2);
            set("scene_palette_strength",strength,{render:"none"});
          };
          r.oninput=()=>{
            const strength=Number(r.value);
            v.textContent=strength.toFixed(2);sel.value=modeFor(strength);
            set("scene_palette_strength",strength,{coalesce:"scenePalette",render:"none"});
          };
          return h("div",null,
            this.field(T("Режим стабилизации"),sel),
            this.field(T("Сила коррекции"),h("div",{class:"h3l-row"},r,v)),
            h("div",{class:"h3l-note"},T("Для длинной непрерывной сцены с постоянным светом — 1.00; для естественных изменений света — 0.50 или 0.85.")));
        })():null,
        h("div",{class:"h3l-note"},T("Обрабатывает RGB черновика и финала независимо, без изменения AV-латентов. Изменение силы меняет ключи кэша новых дублей. Старые закреплённые дубли остаются как есть.")),
        extGroup("Дополнительно · цвет на стыках",
        h("div", { class: "h3l-lbl" }, T("Картинка на стыках"), h("em", null, T("только готовые кадры — кэш и дубли не меняются"))),
        ...(g.continuation_method === "h3studio"
          ? [h("div", { class: "h3l-note" }, T("Studio: цветовая коррекция в Lab с привязкой к первому отрезку, выравнивание RGB по перекрытию и сглаживание перехода. Обычное выравнивание цвета в этом режиме не применяется."))]
          : [this.toggle(T("Выравнивать яркость и цвет"), g.level_lock !== false, (v) => set("level_lock", v),
              T("На стыках-продолжениях яркость, контраст и цвет обеих сторон плавно сводятся к общему среднему (не больше ±20/255), без перегенерации")),
             g.level_lock !== false ? (() => { const r = h("input", { class: "h3l-range", type: "range", min: 2, max: 48, step: 1, value: g.level_lock_frames ?? 12 });
               const v = h("div", { class: "h3l-val" }, T("{0} кадр.", g.level_lock_frames ?? 12));
               r.oninput = () => { v.textContent = T("{0} кадр.", r.value); set("level_lock_frames", Number(r.value), { coalesce: "lvl", render: "none" }); };
               return this.field(T("Окно перехода (каждая сторона)"), h("div", { class: "h3l-row" }, r, v)); })() : null])),
        extGroup("Замена персонажа",
        h("div", { class: "h3l-lbl" }, T("Маска замены персонажа"), h("em", null, T("только для отрезков с заменой"))),
        h("div", { class: "h3l-grid2" },
          num("swap_expand", T("Расширение маски, px"), 1, 0, 64),
          num("swap_feather", T("Мягкий край, px"), 1, 0, 48)),
        h("div", { class: "h3l-grid2" },
          num("swap_temporal_expand", T("Объединение по кадрам"), 1, 0, 8),
          this.toggle(T("Заливать дырки внутри силуэта"), g.swap_fill_holes !== false,
            (v) => set("swap_fill_holes", !!v), T("Очки, промежутки между руками: без заливки они попадут в замену."))),
        h("div", { class: "h3l-note" }, T("Расширение добавляет исходный контур к маске, мягкий край прячет стык вклейки, объединение по кадрам ловит быстрое движение. Значения по умолчанию — из проверенного воркфлоу."))),
        extGroup("Архивные способы и эксперименты",
          h("div",{class:"h3l-pills"},
            pill(g.continuation_method==="h3studio","Studio · Lab",T("Архивный режим цветокоррекции"),()=>{set("continuation_method","h3studio");set("lock_overlap",true);}),
            pill(g.continuation_method==="overlap",T("Оригинальный"),T("Совместимость старых проектов"),()=>set("continuation_method","overlap"))),
          nativeExt||nativePi?h("div",{class:"h3l-note"},T("Контекстные эксперименты недоступны вместе с нативным продлением. Для их настройки выберите архивный способ.")):h("div",null,
        this.toggle("Masked Hold (experimental)",g.motion_masked_hold===true,v=>set("motion_masked_hold",v),"Native video denoise mask instead of duplicate pinned video keyframes; exact kept overlap."),
        this.toggle("Disk Decode (resume, experimental)",g.motion_disk_decode===true,v=>set("motion_disk_decode",v),"Decode one temporal chunk at a time into a disk-mapped float32 cache; resume committed chunks. Uses extra disk space."),
        this.field("Sparse Hold: dense frames after join",h("select",{class:"h3l-sel",onchange:e=>set("motion_sparse_after",Number(e.target.value))},...[0,12,24,48,72,120].map(v=>h("option",{value:v,selected:Number(g.motion_sparse_after||0)===v},v?String(v)+" frames (SOL/SLA only)":"Off")))),
        this.field("VAE context pre-roll",h("select",{class:"h3l-sel",onchange:e=>set("motion_decode_context",Number(e.target.value))},...[0,1,2].map(v=>h("option",{value:v,selected:Number(g.motion_decode_context||0)===v},v?String(v*17)+" frames (experimental)":"Off")))),
        this.toggle(T("Эксперимент · закрепить ОДИН голос"), g.self_anchor_voice === true,
          (v) => set("self_anchor_voice", v),
          T("Только для одного говорящего с чистой сольной репликой в начале сцены. Если голосов два или больше, выключите автоякорь и задайте аудиореференс каждому персонажу отдельно. Для 1 этапа и Low/High: первый голос становится <Audio 1> в последующих продолжениях. Нужна модель REF2VA. Ручные аудиореференсы приоритетнее. FLF и независимый второй проход не поддерживаются.")),
        ...(g.self_anchor_voice === true ? [h("div", { class: "h3l-note warn" },
          T("Автоякорь НЕ разделяет голоса. Если в первом отрезке говорят несколько персонажей, отключите эту функцию и используйте отдельный голосовой референс в карточке каждого персонажа."))] : []),
        this.field("LD Motion Context (experimental)",h("select",{class:"h3l-sel",onchange:e=>set("ld_context",e.target.value)},
          ...[["off","Off"],["native","LD Native (conditioning)"],["shifted","LD Shifted + seam anchor"]].map(([v,label])=>h("option",{value:v,selected:(g.ld_context||"off")===v},label)))),
        this.toggle("LD independent Pass 2",g.ld_refine_independent===true,v=>set("ld_refine_independent",v),"Refine current draft only. No previous final latent."),
        ...(g.ld_context&&g.ld_context!=="off"?[
          num("ld_audio_frames","LD audio context (frames)",1,0,192),
          ...(g.ld_context==="shifted"?[num("ld_shift_blocks","LD shift (17-frame blocks)",1,1,4)]:[]),
          num("ld_anchor_strength","LD scene latent statistics anchor",0.05,0,1),
          h("div",{class:"h3l-note warn"},"Pilot: use Original / Overlap, disable Lock Overlap, last-frame Picture, legacy anchor, Masked Hold and other context experiments. Ref2VA only. Low/High (Luna) is not supported.")
        ]:[]),
        (() => { const r = h("input", { class: "h3l-range", type: "range", min: 0, max: 1, step: 0.05, value: g.anchor ?? 0 });
          const v = h("div", { class: "h3l-val" }, Number(g.anchor ?? 0) > 0 ? T("сила {0}", Number(g.anchor).toFixed(2)) : T("выключен"));
          r.oninput = () => { v.textContent = Number(r.value) > 0 ? T("сила {0}", Number(r.value).toFixed(2)) : T("выключен"); set("anchor", Number(r.value), { coalesce: "anchor", render: "none" }); };
          return this.field(T("Якорь низкого разрешения"), h("div", { class: "h3l-row" }, r, v)); })(),
        h("div", { class: "h3l-note" }, T("Возвращает латент каждого продолжения к первому отрезку цепочки: на длинных цепочках (40+ отрезков) картинка больше не уползает по яркости и тону. Новая сцена начинает свой отсчёт. 0 — выключено.")),
        this.toggle(T("Фиксировать перекрытие"), g.lock_overlap, (v) => set("lock_overlap", v), T("Кадры перекрытия берутся из готового предыдущего отрезка")),
        this.field(T("Видеорампа перехода (эксперимент)"), (() => {
          const sel = h("select", { class: "h3l-sel", title: T("Конец зафиксированного перекрытия постепенно размораживается: модель может пересобрать переход вместо жёсткой склейки") },
            [0, 4, 8, 12, 16, 20].map((v) => h("option", { value: v, selected: Number(g.video_ramp_frames || 0) === v },
              v ? T("{0} кадр. перекрытия размораживается", v) : T("выкл · жёсткое перекрытие"))));
          sel.onchange = () => set("video_ramp_frames", Number(sel.value));
          return sel;
        })()),
        h("div", { class: "h3l-note" }, T("Рампа ослабляет фиксацию конца перекрытия: стык может стать мягче, но есть риск артефакта на шве — проверяйте на своём материале. 0 = как раньше.")),
        ...(g.continuation_method !== "overlap" ? [] : g.pi_scene_ref && [2,4].includes(g.piflow_steps) ? [h("div",{class:"h3l-note"},"Legacy: Fixed Scene Ref active; rolling Picture disabled.")] : [this.toggle(T("Последний кадр как <Picture N>"), g.continuity_ref, (v) => set("continuity_ref", v), T("Последний кадр предыдущего отрезка — референс"))]),
        h("div", null, h("div", { class: "h3l-lbl" }, T("Фраза-продолжение"), h("em", null, T("{n} — номер картинки")),
          this.peButton(() => ({ title: T("Фраза-продолжение (последний кадр прошлого отрезка)"), value: this.p.settings.continuity_phrase ?? "", ctx: { kind: "phrase" }, apply: (t) => { phrase.value = t; set("continuity_phrase", t); } }))), phrase),
        this.field(T("Размер референсов"), h("div", { class: "h3l-pills" }, pill(g.ref_size === "match", "match", T("быстрее"), () => set("ref_size", "match")), pill(g.ref_size === "max", "max 2048", T("точнее"), () => set("ref_size", "max")))))));
      const usageLabel = h("div", { class: "h3l-note" }, T("Размер кэша: нажмите «Обновить размер»"));
      const refreshUsage = async () => {
        if (!this.host.cacheUsage) return;
        try {
          const u = await this.host.cacheUsage(this.p.id);
          const gb = n => (Number(n || 0) / 1073741824).toFixed(2);
          usageLabel.textContent = T("Временные файлы: {0} ГиБ · полезный кэш: {1} ГиБ · дубли: {2} ГиБ · зафиксированные: {3} ГиБ", gb(u.temporary), gb(u.reusable), gb(u.takes), gb(u.frozen))
            + (u.legacy ? " · " + T("без метки владельца: {0} ГиБ", gb(u.legacy)) : "")
            + " · " + T("Логический размер; общие файлы могут учитываться дважды.");
        } catch (e) { usageLabel.textContent = T("Не удалось получить размер кэша") + ": " + e.message; }
      };
      const cache = det(T("Кэш"),
        usageLabel,
        h("button", { class: "h3l-btn sm", onclick: refreshUsage }, T("Обновить размер")),
        h("div", { class: "h3l-note" }, T("Временные файлы текущего запуска очищаются после завершения или отмены. Остатки завершившихся процессов очищаются при запуске.")),
        h("div", { class: "h3l-lbl" }, T("Раздельные операции")),
        h("div", { class: "h3l-note" }, T("Генерация сохраняет AV-чекпоинты без итогового MP4. Цветокоррекцию и сборку готовых отрезков запускает «Сохранить видео»; генерация модели при сохранении не повторяется.")),
        h("div", { class: "row" },
          h("button", { class: "h3l-btn primary sm", disabled: this.run.active || undefined, onclick: () => this.generate({ operation: "generate" }) }, T("▶ Генерировать / Продлить")),
          h("button", { class: "h3l-btn sm", disabled: this.run.active || g.continuation_method !== "h3studio" || undefined,
            title: T("Только Studio · Lab. Подготавливает и сохраняет цветокоррекцию готовых отрезков, не собирает фильм."),
            onclick: () => this.generate({ operation: "colour" }) }, T("🎨 Цветокоррекция"))),
        this.toggle(T("Кэш готовых отрезков"), g.cache, (v) => set("cache", v), T("Пропускать неизменённые отрезки")),
        h("div", { class: "h3l-note" }, T("Для сохранения нажмите «Сохранить видео»: Studio автоматически подготовит цвет, затем программа соберёт MP4 из кэша.")),
        h("button", { class: "h3l-btn sm danger", html: ICON.broom + T("<span>Очистить кэш проекта</span>"), title: T("Готовые дубли остаются (восстановятся без генерации)"), onclick: () => this.clearCache() }),
        h("button", { class: "h3l-btn sm danger", title: T("Кэш и все готовые дубли (кроме зафиксированных)"), onclick: () => this.clearCache(true) }, T("…и дубли")),
        h("button", { class: "h3l-btn sm", title: T("Общие файлы старых версий (input/h3labstudio, _thumbs), на которые не ссылается ни один сохранённый проект"), onclick: () => this.cleanUnused() }, T("Очистить неиспользуемое")));
      const taes = ["auto", "none", ...((this.opts.tiny_vaes || []).filter((x) => x !== "auto" && x !== "none"))];
      const taeSel = h("select", { class: "h3l-sel" }, (taes.includes(g.preview_tiny_vae) ? taes : [g.preview_tiny_vae, ...taes]).map((x) => h("option", { value: x, selected: x === g.preview_tiny_vae }, x === "auto" ? T("авто (taeh3, если есть)") : x === "none" ? T("нет — latent2rgb") : x)));
      taeSel.onchange = () => set("preview_tiny_vae", taeSel.value);
      const pv = det(T("Живое превью и лог"),
        this.field("tiny VAE (models/vae_approx)", taeSel),
        h("div", { class: "h3l-grid2" }, num("preview_max_res", T("max_res (0 = полное)"), 8, 0, 4096), num("preview_quality", "jpeg", 1, 30, 100)),
        h("div", { class: "h3l-grid2" }, num("preview_frames", T("кадров"), 1, 1, 240), num("preview_fps", T("fps (0 = реал.)"), 1, 0, 60)),
        this.toggle(T("Скрыть стандартное превью ComfyUI"), g.preview_suppress, (v) => set("preview_suppress", v), T("Только превью редактора")),
        this.toggle(T("Подробный лог в консоли"), g.verbose_log, (v) => set("verbose_log", v), T("[H3ZS] в консоли ComfyUI: запуск, отрезки, шаги, стыки и звук")),
        this.toggle(T("Собирать ролик сразу после последнего отрезка"), g.auto_assemble !== false, (v) => set("auto_assemble", !!v),
          T("Без цветокоррекции: как только готов последний отрезок, фильм сам собирается из дублей — «Сохранить видео» нажимать не нужно. Выключите, если хотите доснять отрезки и собрать позже.")),
        h("div", { class: "h3l-lbl" }, T("Экспорт MP4"), h("em", null, T("только итоговый файл — кэш и дубли не меняются"))),
        h("div", { class: "h3l-grid2" },
          (() => {
            const gr = h("input", { class: "h3l-in sm", type: "number", step: "0.001", min: "0", max: "0.02", value: Number(g.export_grain || 0) });
            gr.onchange = () => set("export_grain", Math.max(0, Math.min(0.02, Number(gr.value) || 0)));
            return this.field(T("Плёночное зерно (0 = выкл)"), gr);
          })(),
          this.field(T("Пресет кодировщика"), (() => {
            const ps = h("select", { class: "h3l-sel" },
              h("option", { value: "", selected: !g.export_preset }, T("по умолчанию · medium")),
              ...["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"].map((v) =>
                h("option", { value: v, selected: g.export_preset === v }, v)));
            ps.onchange = () => set("export_preset", ps.value);
            return ps;
          })())),
        h("div", { class: "h3l-note" }, T("Зерно маскирует блочность H3 на 24 fps: 0.005 — хороший старт, 0.01 — заметно. Пресеты slow/veryslow дают лучшее сжатие за большее время; на NVENC пресет не влияет.")));
      // models
      const known = this.upKnown(), paths = this.opts.paths || {};
      const taeh3 = (this.opts.tiny_vaes || []).some((x) => /taeh3/i.test(x));
      const row = (ok, name, detail) => h("div", { class: "h3l-modrow" + (ok === null ? "" : ok ? " ok" : " bad") }, h("b", null, ok === null ? "…" : ok ? "✓" : "✕"), h("div", null, h("div", null, name), detail ? h("small", null, detail) : null));
      const presetsDet = h("div", { class: "h3l-note" }, T("Пресеты моделей и стек LoRA — во вкладке "), h("a", { href: "#", onclick: (e) => { e.preventDefault(); this.tool = "models"; this.renderTools(); this.renderLeft(); } }, T("«Модели»")), T(" слева (быстрый доступ)."));
      const models = det(T("Компоненты и VRAM"),
        row(known ? uc.learned : null, T("Обученный латентный апскейлер H3"), known ? (uc.learned ? uc.learned_models.join(", ") : !uc.learned_node ? T("нет ноды (встроенная / Pixaroma / LBH)") : T("нет модели minimax_h3_latent_upscaler_3d_bf16.safetensors")) : T("проверка…")),
        (paths.latent_upscale_models || []).length ? h("div", { class: "h3l-note mono" }, (paths.latent_upscale_models || []).join("\n")) : null,
        row(this.opts.tiny_vaes ? taeh3 : null, T("taeh3 — живое превью"), taeh3 ? (this.opts.tiny_vaes || []).filter((x) => /taeh3/i.test(x)).join(", ") : T("нет — превью latent2rgb")),
        (paths.vae_approx || []).length ? h("div", { class: "h3l-note mono" }, (paths.vae_approx || []).join("\n")) : null,
        h("div", { class: "h3l-note" }, T("Папки — стандартные ComfyUI (и extra_model_paths.yaml). После установки модели перезапустите ComfyUI.")),
        num("vram_headroom_gb", T("Запас VRAM во время генерации, ГБ"), 0.25, 0, 8),
        h("div", { class: "h3l-note" }, T("Столько видеопамяти ComfyUI оставляет свободной, пока идёт генерация (штатный резерв --reserve-vram, поднимается только на время запуска и никогда не уменьшается). Помогает, когда открыт браузер / запись: иначе Windows выгружает VRAM в RAM и шаги идут в разы медленнее. 1 ГБ — голый рабочий стол, 2–3 ГБ — с браузером. 0 — выключено.")));
      const upS = this._safeSection(T("Апскейл"), () => this.upscaleSection(g, set));
      const accelS = this._safeSection(T("Ускорение"), () => this.accelSection(g, set, det));
      const memS = this._safeSection(T("Экономия памяти"), () => this.memsaveSection(g, set, det));
      const dlPanel = this._safeSection(T("Загрузка моделей"), () => this.mdlDownloadsPanel());
      const genPresets = this._setTab === "gen" ? this.generationPresetsPanel() : null;
      const TABS = [
        ["general", T("Общие"), []], ["dl", T("Загрузка моделей"), [dlPanel]],
        ["gen", T("Генерация"), [genPresets, stages, normalControls ? st1 : null, uiTwo ? st2 : null, uiTwo ? hiresAdvanced : null, uiUltra ? null : accelS, uiUltra ? null : memS, models, presetsDet]],
        ["up", T("Апскейл"), [upS]], ["ext", T("Продление и звук"), [ext]],
        ["prev", T("Превью и кэш"), [pv, cache]], ["appearance", T("Внешний вид"), []],
      ];
      const titleOf = (d) => (d?.querySelector(":scope > summary")?.firstChild?.textContent || "").trim();
      if (this._setOpen) {
        // Several tabs share section names (e.g. acceleration or memory).
        // Prefer the current tab so editing one section never throws the user elsewhere.
        const t = TABS.find(([id, , ds]) => id === this._setTab && ds.some((d) => titleOf(d) === this._setOpen))
          || TABS.find(([, , ds]) => ds.some((d) => titleOf(d) === this._setOpen));
        if (t) this._setTab = t[0];
      }
      if (this._setTab === "hires" || this._setTab === "hires_advanced") this._setTab = "gen";
      const cur = TABS.find((t) => t[0] === this._setTab) || TABS[0];
      this._setTab = cur[0];
      const tabs = h("div", { class: "h3l-settabs" }, ...TABS.map(([id, label]) => h("div", { class: "h3l-settab" + (id === cur[0] ? " on" : ""), onclick: () => { if (this._setTab === id) return; this._setTab = id; this._setOpen = null; this.renderLeft(); } }, label)));
      cur[2].forEach((d) => { if (d && d.tagName === "DETAILS") d.open = true; });   // sections start open; download panel is a plain div
      // UI language (global, every project): Auto follows ComfyUI's language (Comfy.Locale); a switch reloads the page
      const lsel = h("select", { class: "h3l-sel sm" }, [["auto", T("Авто (как в ComfyUI)")], ["ru", T("Русский")], ["en", "English"], ["th", "ไทย"], ["zh", "中文"]].map(([v, l]) => h("option", { value: v, selected: langSetting() === v }, l)));
      lsel.onchange = () => { if (setLangSetting(lsel.value)) this.toast(T("Язык сменится после перезагрузки страницы"), false, { label: T("Перезагрузить"), fn: () => location.reload() }); };
      const langRow = h("div", { class: "h3l-langrow" }, h("span", { class: "h3l-lbl" }, "" + T("Язык интерфейса")), lsel);
      const welcomeLink = h("button", { class: "h3l-btn sm", style: "margin-left:8px", title: T("Показать приветствие и статус моделей"),
        onclick: () => this.reopenWelcome() }, T("Показать приветствие"));
      langRow.append(welcomeLink);
      const themeRow = this._safeSection(T("Тема интерфейса"), () => {
        const themes = allThemes();
        const themeGrid = h("div", { class: "h3l-themegrid" }, themes.map((theme) => h("button", {
          type: "button", class: "h3l-theme" + (themeSetting() === theme.id ? " on" : "") + (theme.plugin ? " plugin" : ""), title: theme.description || theme.name,
          "aria-label": T("Тема: {0}", theme.name), "aria-pressed": themeSetting() === theme.id ? "true" : "false",
          onclick: () => {
            applyTheme(theme.id, true);
            this.drawDyn?.();
            themeGrid.querySelectorAll(".h3l-theme").forEach((button) => {
              const on = button.getAttribute("aria-label") === T("Тема: {0}", theme.name);
              button.classList.toggle("on", on); button.setAttribute("aria-pressed", String(on));
            });
          } },
          h("span", { class: "swatches", "aria-hidden": "true" }, (theme.swatches || []).map((color) => h("i", { style: `background:${color}` }))), theme.name)));
        const themeWarn = themeWarnings().length ? h("div", { class: "h3l-note warn" }, T("Темы: {0}", themeWarnings().slice(0, 3).join("; "))) : null;
        return h("div", { class: "h3l-themerow" }, h("span", { class: "h3l-lbl" }, T("Тема интерфейса"), h("em", null, T("темы из папки themes — после обновления страницы"))), themeGrid, themeWarn);
      });
      const blurRow = this._safeSection(T("Размытие панелей"), () => this.toggle(
        T("Размытие панелей"),
        uiBlurEnabled(),
        (v) => { applyUiBlur(v, true); this.renderLeft(); },
        T("Стеклянный эффект панелей. Выключение может сделать интерфейс чуть быстрее.")
      ));
      const fxRow = this._safeSection(T("Эффекты Lab"), () => labFx.settingsSection(h, T));
      TABS.find((t) => t[0] === "appearance")[2].push(themeRow, fxRow, blurRow);
      // LAB: settings live in their own window (macOS System Settings style): sections left, form right
      const general = [langRow, resetBtn];
      const side = h("nav", { class: "h3l-setside", "aria-label": T("Разделы настроек") }, tabs);
      const paneTitle = h("h2", { class: "h3l-settitle" }, cur[1]);
      const body = h("div", { class: "h3l-scroll h3l-setbody" }, paneTitle, cur[0] === "appearance" ? null : scope, ...(cur[0] === "general" ? general : cur[2]));
      const oldWin = this.$.setWin, keep = oldWin && oldWin.dataset.tab === cur[0] ? oldWin.querySelector(".h3l-setbody")?.scrollTop || 0 : 0;
      oldWin?.remove();
      const closeWin = () => { this._pendingGenerationMode = null; this.$.setWin?.remove(); this.$.setWin = null; this.tool = this._preSetTool && this._preSetTool !== "settings" ? this._preSetTool : "assets"; this.renderTools(); this.renderLeft(); };
      const win = h("div", { class: "h3l-modal h3l-setmodal", "data-tab": cur[0] },
        h("div", { class: "h3l-setwin h3l-glass", role: "dialog", "aria-label": T("Настройки") },
          h("div", { class: "h3l-setwin-hd" }, h("b", null, T("Настройки")), h("i", { class: "grow" }),
            h("button", { class: "h3l-btn sm icon", title: T("Закрыть"), "aria-label": T("Закрыть"), html: '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>', onclick: closeWin })),
          h("div", { class: "h3l-setcols" }, side, body)));
      win.addEventListener("pointerdown", (e) => { if (e.target === win) closeWin(); });
      this.$.setWin = win; this.root.append(win);
      if (keep) body.scrollTop = keep;
      // the panel underneath keeps showing the tool that was open before (the window floats over it)
      const prev = this._preSetTool && this._preSetTool !== "settings" ? this._preSetTool : "assets";
      { const t = this.tool; this.tool = prev; try { this.renderLeftTool(L); } catch (e) { L.append(head); } finally { this.tool = t; } }
      this._setOpen = null;
      this.keepDetails(win);
    },
  });
}
