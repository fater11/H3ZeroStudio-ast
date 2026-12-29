// Series — one idea plus a running time becomes a chain of connected segments with written prompts.
// The split (frames, overlap, token budget) is computed on the server (/h3lab/series/*); the prompts come
// from the assistant model when it is configured, and from the template writer when it is not.
import { T } from "./h3s_i18n.js";
import { recall as recallAssistant } from "./h3s_assist_conn.js";

// Show explicit director changes only. Inherited cues stay on the preceding shots.
export function seriesStageNotes(beat) {
  const cue = beat?.staging;
  if (!cue) return "";
  const parts = [cue.place, cue.layout, cue.shot, cue.move];
  for (const [field, label] of [["positions", "\u041f\u043e\u0437\u0438\u0446\u0438\u044f"], ["outfits", "\u041a\u043e\u0441\u0442\u044e\u043c"]]) {
    for (const [id, value] of Object.entries(cue[field] || {})) {
      if (typeof value === "string") parts.push(T(label)+" #"+id+" "+value);
    }
  }
  return parts.filter(v => typeof v === "string" && v.trim()).join(" \u00b7 ");
}

const CSS_ID = "h3l-series-css";
// Ассеты-картинки в проекте не имеют категории "image": они делятся на character / location / other
// (h3s_core.ASSET_CATEGORIES). Всё, что не звук и не видео, — картинка.
const isImg = (a) => Boolean(a) && a.category !== "audio" && a.category !== "video";

// типы планов кадра в клипе под песню (зеркало h3s_series.SHOTS)
const shotLabel = (shot) => shot === "close" ? T("крупный план") : shot === "medium" ? T("средний план")
  : shot === "wide" ? T("общий план") : shot === "detail" ? T("деталь") : "";

/** Волна трека в canvas: пики из ответа сервера, ширина — по фактическому размеру элемента. */
function drawWave(canvas, wave, pauses) {
  const peaks = (wave && wave.peaks) || [];
  if (!canvas || !peaks.length) return canvas;
  const peakMax=peaks.reduce((m,p)=>Math.max(m,Math.abs(p[0]),Math.abs(p[1])),0);
  const gain=peakMax>0?Math.min(12,1/peakMax):1;
  const paint = () => {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(globalThis.devicePixelRatio || 1, 16000/Math.max(1,rect.width));
    const w = Math.max(1, Math.round(rect.width * dpr)), hgt = Math.max(1, Math.round(rect.height * dpr));
    canvas.width = w; canvas.height = hgt;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, w, hgt);
    ctx.fillStyle = "#578aca";
    const mid = hgt / 2;
    peaks.forEach((p, i) => {
      const x = (i / peaks.length) * w;
      const bw = Math.max(1, w / peaks.length);
      const amp = Math.max(Math.abs(p[0]), Math.abs(p[1]));
      ctx.globalAlpha = 0.55 + 0.45 * Math.min(1, amp);
      const half = Math.min(1,amp*gain) * mid * 0.88;
      ctx.fillRect(x, mid - half, bw, Math.max(1, half * 2));
    });
    ctx.globalAlpha = 1;
  };
  paint();
  // волна перерисовывается при изменении ширины панели, а не только при первом рендере
  if (typeof ResizeObserver !== "undefined") {
    const ro = new ResizeObserver(() => paint());
    ro.observe(canvas);
    canvas._h3WaveObserver=ro;
  }
  return canvas;
}


export function installSeries(Editor, { C, h, ICON }) {
  const ensureStyle = () => {
    if (document.getElementById(CSS_ID)) return;
    const s = document.createElement("style");
    s.id = CSS_ID;
    s.textContent = `
.h3l-sr{position:absolute;inset:48px 0 0 0;display:flex;flex-direction:column;background:var(--h3l-bg,#131417);color:#e8e8ea;z-index:40}
.h3l-sr-hd{display:flex;gap:10px;align-items:center;padding:10px 14px;border-bottom:1px solid #26282e}
.h3l-sr-hd b{font-size:15px}
.h3l-sr-hd .sp{flex:1}
.h3l-sr-body{display:flex;gap:14px;padding:14px;overflow:auto;align-items:flex-start}
.h3l-sr-col{background:#191b20;border:1px solid #26282e;border-radius:10px;padding:12px;min-width:300px}
.h3l-sr-col.wide{flex:1;min-width:380px}
.h3l-sr label{display:flex;justify-content:space-between;gap:10px;align-items:center;font-size:12px;color:#aab3bf;padding:3px 0}
.h3l-sr input,.h3l-sr select,.h3l-sr textarea{background:#23252b;color:#e8e8ea;border:1px solid #34373f;border-radius:6px;padding:4px 6px;max-width:170px}
.h3l-sr textarea{width:100%;max-width:none;min-height:90px;font-size:12px;line-height:1.45;resize:vertical}
.h3l-sr button{background:#23252b;color:#e8e8ea;border:1px solid #34373f;border-radius:7px;padding:5px 10px;cursor:pointer;font-size:12px;margin:3px 3px 0 0}
.h3l-sr button.pri{background:#3b5bdb;border-color:#3b5bdb}
.h3l-sr table{width:100%;border-collapse:collapse;font-size:12px}
.h3l-sr td,.h3l-sr th{padding:3px 5px;border-bottom:1px solid #23252b;text-align:left}
.h3l-sr tbody tr{cursor:pointer}
.h3l-sr tr.on{background:#2b2f3a}
.h3l-sr .err{color:#e2725b}.h3l-sr .ok{color:#63d471}
.h3l-sr .rep{font-size:12px;color:#aab3bf;margin-top:8px;white-space:pre-wrap;max-height:110px;overflow:auto}
.h3l-sr pre{background:#23252b;border:1px solid #34373f;border-radius:6px;padding:8px;font-size:11px;line-height:1.4;white-space:pre-wrap;max-height:460px;overflow:auto;margin:6px 0 0}
.h3l-sr-words{height:44px;position:relative;background:#141a22;border:1px solid #363b45;border-radius:6px;margin:8px 0;overflow:hidden}
.h3l-sr-words .word{position:absolute;top:13px;height:16px;min-width:1px;background:#578aca;border-radius:2px}
.h3l-sr-words .edge{position:absolute;top:3px;bottom:3px;width:2px;background:#f5bd59;z-index:2}
.h3l-sr-seams{padding:8px 0;border-bottom:1px solid #34373f}
.h3l-prog{position:relative;height:14px;background:#0f141b;border:1px solid #363b45;border-radius:7px;margin:6px 0;overflow:hidden}
.h3l-prog i{position:absolute;inset:0 auto 0 0;background:linear-gradient(90deg,#3f7d5a,#5ac08a);transition:width .4s linear}
.h3l-prog span{position:absolute;inset:0;font-size:10px;line-height:12px;text-align:center;color:#dfe6ee}
.h3l-sr-wave{position:relative;height:96px;background:#0f141b;border:1px solid #363b45;border-radius:6px;margin:8px 0;overflow:hidden}
.h3l-sr-wave canvas{position:absolute;inset:0;width:100%;height:100%}
.h3l-sr-wave .pause{position:absolute;top:0;bottom:0;background:rgba(86,200,120,.16);border-left:1px solid rgba(86,200,120,.35);border-right:1px solid rgba(86,200,120,.35)}
.h3l-sr-wave .word{position:absolute;bottom:4px;height:10px;min-width:1px;background:#578aca;border-radius:2px;opacity:.85}
.h3l-sr-wave .seamline{position:absolute;top:0;bottom:0;width:3px;margin-left:-1px;background:#f5bd59;cursor:ew-resize;z-index:3}
.h3l-sr-wave .seamline.unsafe{background:#e2694f}
.h3l-sr-wave .seamline.drag{background:#fff}
.h3l-sr .seam .listen{flex:0 0 auto}
.h3l-sr .seam{border:1px solid #363b45;border-radius:6px;padding:6px;margin-top:5px;display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.h3l-sr .seam input{max-width:90px}
.h3l-sr-body{display:grid;grid-template-columns:minmax(330px,clamp(360px,30vw,520px)) minmax(0,1fr);flex:1;min-height:0;overflow:hidden;align-items:stretch;gap:12px;padding:12px}
.h3l-sr-col{min-width:0;min-height:0;overflow:auto;scrollbar-gutter:stable;padding:14px;box-sizing:border-box}
.h3l-sr-col.wide{min-width:0}
.h3l-sr-col> b,.h3l-sr-section> b{display:block;font-size:14px;margin:0 0 8px}
.h3l-sr .h3l-sr-section{padding:12px 0;border-bottom:1px solid #34373f;display:flex;flex-direction:column;gap:5px}
.h3l-sr .h3l-sr-section:first-child{padding-top:0}
.h3l-sr .h3l-sr-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.h3l-sr .h3l-sr-grid label{display:flex;flex-direction:column;align-items:stretch;justify-content:flex-start;gap:4px;min-width:0}
.h3l-sr .h3l-sr-grid label input:not([type=checkbox]),.h3l-sr .h3l-sr-grid select,.h3l-sr .h3l-sr-section>select{width:100%;max-width:none;min-width:0;box-sizing:border-box}
.h3l-sr .h3l-sr-grid label input[type=checkbox]{align-self:flex-start}
.h3l-sr .h3l-sr-actions{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.h3l-sr .h3l-sr-actions button{margin:0}
.h3l-sr .h3l-sr-audio-main{flex:1;padding:9px 12px;font-weight:600}
.h3l-sr .h3l-sr-sticky{position:sticky;bottom:-14px;background:#191b20;border-top:1px solid #34373f;padding:10px 0;z-index:5}
.h3l-sr .h3l-sr-toolbar{display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:space-between}
.h3l-sr .h3l-sr-toolbar b{font-size:14px}
.h3l-sr .h3l-sr-metrics{display:flex;gap:12px;flex-wrap:wrap;font-size:12px;margin:6px 0}
.h3l-sr .h3l-sr-list{max-height:min(28vh,280px);overflow:auto;scrollbar-gutter:stable}
.h3l-sr .h3l-sr-table{max-height:32vh;overflow:auto;scrollbar-gutter:stable;margin:8px 0}
.h3l-sr .h3l-sr-table thead{position:sticky;top:0;background:#191b20;z-index:1}
.h3l-sr .h3l-sr-table td,.h3l-sr .h3l-sr-table th{padding:7px 6px}
.h3l-sr .h3l-sr-wave{height:210px;margin:4px 0 0}
.h3l-sr .h3l-sr-wave-scroll{overflow-x:auto;overflow-y:hidden;scrollbar-gutter:stable;background:#11151a;border-radius:6px}
.h3l-sr .h3l-sr-wave-scroll::-webkit-scrollbar{height:12px}
.h3l-sr .h3l-sr-wave-scroll::-webkit-scrollbar-thumb{background:#596577;border-radius:6px}
.h3l-sr .h3l-sr-wave-inner{min-width:100%}
.h3l-sr .h3l-sr-wave .word{bottom:5px;height:24px;line-height:24px;font-size:11px;color:#fff;padding:0;overflow:hidden;white-space:nowrap;box-sizing:border-box}
.h3l-sr .h3l-sr-wave .seamline{width:4px}
.h3l-sr .h3l-sr-wave-controls{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:8px 0 4px}
.h3l-sr .h3l-sr-wave-controls input[type=range]{flex:1;max-width:220px;min-width:80px}
.h3l-sr .h3l-sr-wave-inner .h3l-sr-legend{padding:0 4px}
.h3l-sr .seam{display:grid;grid-template-columns:auto 84px minmax(100px,1fr) minmax(100px,1.3fr) auto auto auto auto auto;gap:5px}
.h3l-sr .seam button{padding:5px 7px;margin:0;white-space:nowrap}
.h3l-sr .seam span{min-width:0;overflow-wrap:anywhere}
.h3l-sr .h3l-sr-seams{margin:8px 0}
.h3l-sr .h3l-sr-legend{font-size:11px;color:#aab3bf;display:flex;justify-content:space-between;margin:4px 0}
.h3l-sr .h3l-sr-summary{background:#23252b;border-radius:6px;padding:7px 9px;margin:6px 0}
@media(max-width:1150px){.h3l-sr .seam{display:flex;flex-wrap:wrap}.h3l-sr-body{grid-template-columns:minmax(310px,36%) minmax(0,1fr)}}
@media(max-width:780px){.h3l-sr-body{display:flex;flex-direction:column;overflow:auto}.h3l-sr-col,.h3l-sr-col.wide{width:100%;overflow:visible;flex:none}.h3l-sr .h3l-sr-sticky{bottom:0}.h3l-sr .h3l-sr-table{max-height:40vh}}
`;
    document.head.appendChild(s);
  };

  const field = (label, node) => h("label", null, h("span", null, label), node);
  const contains = (list, k) => !!(list || []).find((s) => s && s.index === k);
  const input = (value, oninput, type = "text") => h("input", { type, value: value ?? "", oninput: (e) => oninput(e.target.value) });
  const num = (value, oninput, extra={}) => h("input",{type:"number",value:value??"",oninput:e=>oninput(e.target.value),...extra});
  // Высоту, которую пользователь выставил мышью, запоминаем между перерисовками панели.
  const AREA_SIZES = {};
  const area = (value, oninput, key, extra) => {
    const el = h("textarea", Object.assign({ value: value ?? "", oninput: (e) => oninput(e.target.value) }, extra || {}));
    if (!key) return el;
    if (AREA_SIZES[key]) el.style.height = AREA_SIZES[key];
    const keep = () => { if (el.style.height || el.offsetHeight) AREA_SIZES[key] = el.style.height || el.offsetHeight + "px"; };
    el.addEventListener("pointerup", keep);
    el.addEventListener("mouseup", keep);
    el.addEventListener("blur", keep);
    return el;
  };

  Object.assign(Editor.prototype, {
    openSeries() {
      if (!this.root) return;
      ensureStyle();
      this.$.setWin?.remove(); this.$.setWin = null;
      this.helpHide?.(); this.galClose?.(); this.tvClose?.(); this.spClose?.();
      this.$.series?.querySelectorAll("canvas").forEach(c=>c._h3WaveObserver?.disconnect());
      this.$.series?.remove();
      const page = h("div", { class: "h3l-sr" });
      this.$.series = page;
      this.root.append(page);
      const [w, hh] = C.resolution(this.p.settings);
      // При переключении вкладок состояние «Серии» не теряется: возвращаемся к тем же словам и плану.
      const kept = this.srSaved && this.srSavedFor === (this.p?.id || "");
      this.srState = kept ? this.srSaved : { idea: "", seconds: 30, width: w, height: hh, beats: 0, overlap: 1, cutEvery: 3, refIds: [], refRoles: {},
                       cardIds: [], cardSnaps: {}, songId: "", lyrics: "", vocalLang: "auto", asrEngine: "auto",
                       splitMode: "vocal", minPause: 0.35, linkMode: "mixed", words: [], manualBreaks: null,
                       reviewSeam: 1, wordBusy: false,
                       style: "", sound: "", extra: "", useLlm: true, protectSeamFace: false, plan: null, written: null, shot: 0,
                       report: "", project: null, reviewAuto: true, reviewFix: true, reviewCycles: 2, reviewModel: "", reviewMode: "standard" };
      if (!kept) {
        const draft=this.srLoadDraft();
        if(draft)Object.assign(this.srState,draft);
      }
      if(this.srState.reviewAuto===undefined)this.srState.reviewAuto=true;
      if(this.srState.reviewFix===undefined)this.srState.reviewFix=true;
      if(this.srState.reviewCycles===undefined)this.srState.reviewCycles=2;
      if(this.srState.reviewModel===undefined)this.srState.reviewModel="";
      this.srSaved = this.srState;
      this.srSavedFor = this.p?.id || "";
      const saveDraft=()=>{if(this.srState&&this.srSavedFor===(this.p?.id||""))this.srSaveDraft();};
      page.addEventListener("input",saveDraft);
      page.addEventListener("change",saveDraft);
      if(this._srPageHide)globalThis.removeEventListener?.("pagehide",this._srPageHide);
      this._srPageHide=saveDraft;
      globalThis.addEventListener?.("pagehide",saveDraft);
      this.srRender();
      return page;
    },

    /** Закрыть панель, но не выбрасывать состояние: слова, текст и план доживают до возврата на вкладку.
     *  Фоновое распознавание продолжает писать в тот же объект состояния. */
    srDraftKey() {
      const id=this.p?.id;
      return id?"h3-series-draft-v1:"+id:null;
    },

    srLoadDraft() {
      try {
        const key=this.srDraftKey();
        let raw=null;
        try{raw=key&&globalThis.sessionStorage?.getItem(key);}catch(_){}
        if(!raw)try{raw=key&&globalThis.localStorage?.getItem(key);}catch(_){}
        const saved=raw&&JSON.parse(raw);
        if(!saved||typeof saved!=="object"||Array.isArray(saved)||typeof saved.idea!=="string")return null;
        if(saved.plan&&!Array.isArray(saved.plan.beats))return null;
        return saved;
      }catch(_){return null;}
    },

    srSaveDraft(st=this.srState) {
      if(!st||this.srState!==st)return;
      try {
        const key=this.srDraftKey();
        if(!key)return;
        const fields=["idea","seconds","width","height","beats","overlap","cutEvery","refIds","refRoles","cardIds","cardSnaps","songId","lyrics","vocalLang","asrEngine","detectedLang","splitMode","minPause","linkMode","words","activity","rhythm","manualBreaks","style","sound","extra","useLlm","plan","written","shot","used","adaptive","seamFilter","seamsCollapsed","writerPending","writerContext","planContext","waveZoom","writerProfile","protectSeamFace","director","directorKey","directorWarning","directorPartial","directorPartialKey","writerFailures","reviewAuto","reviewFix","reviewCycles","reviewModel","reviewMode","reviewContext","storyLocks","storyDirtyBeats"];
        const draft={};
        for(const k of fields)if(st[k]!==undefined)draft[k]=st[k];
        const raw=JSON.stringify(draft);
        try{globalThis.sessionStorage?.setItem(key,raw);}catch(_){}
        try{globalThis.localStorage?.setItem(key,raw);}catch(_){}
      }catch(_){/* Storage quota or private mode: in-memory state remains intact. */}
    },

    srClose() {
      this.srSaveDraft();
      if(this._srPageHide){globalThis.removeEventListener?.("pagehide",this._srPageHide);this._srPageHide=null;}
      this.srSaved = this.srState || null;
      this.srSavedFor = this.p?.id || "";
      this.$.series?.remove();
      this.$.series = null;
    },

    /** Панель «Серия»: строим новое содержимое целиком и подменяем его только при успехе.

    Раньше страница очищалась в начале отрисовки, и любой сбой посреди сборки оставлял серый пустой
    экран вместо панели — теперь при ошибке остаётся прежний вид и пользователь видит причину.
    */
    srRender() {
      const page = this.$.series;
      if (!page) return;
      if (!page.isConnected && this.root) this.root.append(page);   // панель вернули после перестройки окна
      try { this.srBuild(page); this.srSaveDraft(); }
      catch (e) {
        console.error("[H3ZeroStudio] series render", e);
        this.toast?.(T("Ошибка отрисовки «Серии»: {0}", (e && e.message) || String(e)), true);
      }
    },

    srBuild(page) {
      const st = this.srState;
      const head = h("div", { class: "h3l-sr-hd" }, h("b", null, T("Серия из одной идеи")), h("span", { class: "sp" }),
        h("button", { onclick: () => this.srClose() }, T("Закрыть")));
      const body = h("div", { class: "h3l-sr-body" });

      // Референсы серии: ассеты текущего проекта. Токены нумеруются в порядке выбора —
      // картинки отдельно от видео, как их ждёт H3 (<Picture N>, <Video N>).
      const refAssets = (this.p.assets || []).filter((a) => a.category !== "audio");
      const picked = this.srActiveRefIds(st).map((id) => refAssets.find((a) => a.id === id)).filter(Boolean);
      const tokens = new Map();
      let pics = 0, vids = 0;
      for (const a of [...C.orderedRefs({assets:refAssets},{refs:this.srActiveRefIds(st)}), ...C.videoRefs({assets:refAssets},{refs:this.srActiveRefIds(st)})]) tokens.set(a.id, a.category === "video" ? `<Video ${++vids}>` : `<Picture ${++pics}>`);
      const refChips = h("div", { class: "h3l-pills wrap" }, ...(refAssets.length ? refAssets.map((a) => {
        const on = st.refIds.includes(a.id), label = a.name || a.file;
        return h("div", { class: "h3l-pill" + (on ? " on" : ""), role: "button", tabindex: "0",
          title: label, "aria-pressed": on ? "true" : "false",
          onclick: () => {
            if (st.writeBusy) return;
            st.written = null; st.project = null;
            st.refIds = on ? st.refIds.filter((x) => x !== a.id) : [...st.refIds, a.id];
            this.srRender();
          } },
          on ? `${tokens.get(a.id)} · ${label}` : label);
      }) : [h("div", { class: "rep" }, T("В проекте нет изображений или видео — добавьте ассеты"))]));
      // Roles follow asset IDs, never the displayed Picture number.
      const roleOptions=[["","\u0411\u0435\u0437 \u0443\u0442\u043e\u0447\u043d\u0435\u043d\u0438\u044f"],["appearance","\u041e\u0431\u0449\u0438\u0439 \u043e\u0431\u0440\u0430\u0437"],["face","\u0422\u043e\u0447\u043d\u043e\u0435 \u043b\u0438\u0446\u043e"],["location","\u041b\u043e\u043a\u0430\u0446\u0438\u044f"],["prop","\u0420\u0435\u043a\u0432\u0438\u0437\u0438\u0442"],["style","\u0421\u0442\u0438\u043b\u044c"]];
      const refRolesPanel=h("div",{style:{display:"grid",gap:"4px"}},
        ...picked.filter(a=>a.category!=="video").map(a=>{
          const current=st.refRoles?.[a.id]||{};
          const role=current.role||"";
          const change=(next)=>{if(st.writeBusy)return;st.refRoles={...(st.refRoles||{}),[a.id]:next};
            if(!next.role)delete st.refRoles[a.id];
            st.director=null;st.directorKey=null;st.project=null;this.srRender();};
          const select=h("select",{class:"h3l-sel",disabled:!!st.writeBusy,onchange:e=>change({role:e.target.value,subject:current.subject||1})},
            ...roleOptions.map(([value,label])=>h("option",{value,selected:value===role},label)));
          const subject=["appearance","face"].includes(role)?h("input",{class:"h3l-in sm",type:"number",min:1,max:99,step:1,value:current.subject||1,
            title:"Subject number (same number = same person)",disabled:!!st.writeBusy,onchange:e=>change({role,subject:Math.max(1,Math.min(99,Math.trunc(Number(e.target.value)||1)))})}):null;
          return h("div",{class:"h3l-row"},h("span",{title:a.name||a.file},tokens.get(a.id)),select,subject);
        }));
      // Персонажи: метки карточек нумеруются ПОСЛЕ референсов (так же, как card_labels на сервере).
      if (!this._chars?.t && !this._chars?.loading && !this._srCharsAsked && this.charsLoad) {
        this._srCharsAsked = true;
        this.charsLoad().then(() => { if (this.tool === "series") this.srRender(); });
      }
      const libCards = (this._chars?.cards || []).filter((c) => c && c.id);
      const cardChips = h("div", { class: "h3l-pills wrap" }, ...(libCards.length ? libCards.map((c) => {
        const on = st.cardIds.includes(c.id);
        return h("div", { class: "h3l-pill" + (on ? " on" : ""), role: "button", tabindex: "0",
          title: c.name || c.id, "aria-pressed": on ? "true" : "false",
          onclick: () => {
            if (st.writeBusy) return;
            st.written = null; st.project = null;
            if (on) { st.cardIds = st.cardIds.filter((x) => x !== c.id); const s = { ...st.cardSnaps }; delete s[c.id]; st.cardSnaps = s; }
            else { st.cardIds = [...st.cardIds, c.id]; st.cardSnaps = { ...st.cardSnaps, [c.id]: C.cardSnap(c) }; }
            this.srRender();
          } }, on ? `★ ${c.name || c.id}` : (c.name || c.id));
      }) : [h("div", { class: "rep" }, T("В библиотеке нет персонажей — создайте их в разделе «Персонажи»"))]));
      // Клип под песню: трек задаёт длительность, текст — что поётся в каждом отрезке.
      const songAssets = (this.p.assets || []).filter((a) => a.category === "audio");
      const songAsset = songAssets.find((a) => a.id === st.songId) || null;
      const songSec = songAsset ? Number(songAsset.duration || 0) : 0;
      const mainAudio=h("button",{class:"pri h3l-sr-audio-main",disabled:!!(st.wordBusy||st.audioPreparing||st.writeBusy),
        onclick:()=>this.srPrepareAudio()},this.srAudioLabel(st));
      const songBlock = [
        h("b", null, T("Клип под песню")),
        h("select", { class: "h3l-sel", disabled:!!(st.wordBusy||st.audioPreparing||st.writeBusy), onchange: (e) => {
          st.songId = e.target.value; st.waveZoom=1; st.waveCenter=null; st.detectedLang=null; st.plan = null; st.words = []; st.activity=[]; st.rhythm={}; st.manualBreaks = null;
          this.srRender();
        } },
          h("option", { value: "" }, T("Нет — обычная серия")),
          ...songAssets.map((a) => h("option", { value: a.id, selected: a.id === st.songId },
            T("{0} · {1} с", a.name || a.file, Math.round(Number(a.duration || 0)))))),
        ...(songAsset ? [
          h("div", { class: "rep" }, T("Длительность взята у трека: {0} с. Видео идёт за звуком, липсинк по тексту.", songSec)),
          area(st.lyrics, (v) => { st.lyrics = v; mainAudio.textContent=this.srAudioLabel(st); }, "lyrics", { class: "h3l-in", rows: "6", disabled:!!(st.wordBusy||st.audioPreparing||st.writeBusy),
            placeholder: T("Строки песни, по строке на фразу. Метка [1:05] задаёт время строки, [Припев] — раздел") }),
          field(T("Язык вокала"), h("select", { class: "h3l-sel", disabled:!!(st.wordBusy||st.audioPreparing||st.writeBusy), onchange: (e) => {
            st.vocalLang = e.target.value; st.detectedLang=null; st.words = []; st.activity=[]; st.manualBreaks = null; st.plan = null; this.srRender();
          } },
            ...[["auto",T("Автоопределение")],...this.srLanguages()]
              .map(([v,t])=>h("option",{value:v,selected:v===(st.vocalLang||"auto")},t)))),
          field(T("Разбиение сегментов"), h("select", { class: "h3l-sel",
            onchange: (e) => { st.splitMode = e.target.value; st.manualBreaks = null; st.plan = null; this.srRender(); } },
            ...[["vocal", T("По паузам между словами")], ["time", T("Равномерно по времени")]]
              .map(([v, label]) => h("option", { value: v, selected: v === st.splitMode }, label)))),
          ...(st.splitMode === "vocal" ? [
            field(T("Минимальная пауза (сек.)"), num(st.minPause, (v) => {
              st.minPause = Math.max(0.2, Math.min(2, Number(v) || 0.35));
              st.plan = null; st.manualBreaks = null;
            })),
            field(T("Связи между сценами"), h("select", { class: "h3l-sel",
              onchange: (e) => { st.linkMode = e.target.value; st.plan = null; this.srRender(); } },
              ...[["mixed", T("Авто (mixed)")], ["extend", T("Продолжение")], ["cut", T("Монтаж")]]
                .map(([v, label]) => h("option", { value: v, selected: v === st.linkMode }, label)))),
          ] : []),
          h("div", {class:"rep"}, "Faster Whisper CPU"),
          field(T("\u0414\u0432\u0438\u0436\u043e\u043a \u0440\u0430\u0441\u043f\u043e\u0437\u043d\u0430\u0432\u0430\u043d\u0438\u044f"), h("select",{class:"h3l-sel",disabled:!!(st.wordBusy||st.audioPreparing||st.writeBusy),
            onchange:e=>{st.asrEngine=e.target.value;st.detectedLang=null;st.words=[];st.activity=[];st.rhythm={};st.audioCached=false;st.audioWarnings=[];st.manualBreaks=null;st.plan=null;this.srSaveDraft();this.srRender();}},
            ...[["auto","Auto (GigaAM RU/EN when installed)"],["gigaam","GigaAM-v4 RNN-T (CPU)"],["whisper","Faster Whisper (CPU)"],["hybrid","Hybrid (GigaAM + Whisper)"]]
            .map(([value,label])=>h("option",{value,selected:value===(st.asrEngine||"auto")},T(label))))),
          st.audioMore?field(T("Игнорировать кэш"),h("input",{type:"checkbox",checked:!!st.audioForce,onchange:e=>{st.audioForce=e.target.checked;}})):null,
          st.audioCached?h("div",{class:"rep ok"},"Audio cache HIT"):null,
          ...(st.audioWarnings||[]).map(w=>h("div",{class:"rep err"},w)),
          field(T("\u0410\u0434\u0430\u043f\u0442\u0438\u0432\u043d\u043e\u0435 \u0440\u0430\u0437\u0431\u0438\u0435\u043d\u0438\u0435"),h("input",{type:"checkbox",checked:st.adaptive!==false,onchange:e=>{st.adaptive=e.target.checked;}})),
          st.rhythm?.bpm ? h("div",{class:"rep"},"BPM: "+st.rhythm.bpm) : null,
          st.detectedLang?h("div",{class:"rep"},T("Язык аудио")+": "+(this.srLanguages().find(([id])=>id===st.detectedLang)?.[1]||st.detectedLang)):null,
          h("div",{class:"h3l-sr-actions h3l-sr-audio-actions"},mainAudio,
            h("button",{onclick:()=>{st.audioMore=!st.audioMore;this.srRender();}},
              st.audioMore?T("Скрыть ещё"):T("Ещё ▾"))),
          ...(st.audioMore?[h("div",{class:"h3l-sr-actions"},
            h("button",{disabled:!!(st.wordBusy||st.audioPreparing||st.writeBusy),onclick:()=>{st.audioForce=true;this.srPrepareAudio();}},T("Переанализировать аудио")),
            h("button",{onclick:()=>this.openModelDownloads?.()},T("Загрузить модели")))]:[]),
          st.stampMsg ? h("div", { class: "rep", style: "margin:4px 0" }, st.stampMsg) : null,
          st.wordBusy ? (() => {
            const bar = h("i", { style: "width:" + Math.max(2, Math.round((st.wordProgress || 0) * 100)) + "%" });
            const pct = h("span", null, Math.round((st.wordProgress || 0) * 100) + "%");
            st._prog = { bar, pct };                      // обновляем только их, не перестраивая панель
            return h("div", { class: "h3l-prog" }, bar, pct);
          })() : null,
          h("div", { class: "rep" }, st.words.length
            ? T("Слов с метками: {0}. Проверьте текст и перестройте план.", st.words.length)
            : T("Для точного определения слов нужна установленная CTranslate2-модель Whisper. Текст останется черновиком для проверки.")),
        ] : [h("div", { class: "rep" }, T("Выберите трек из аудио-ассетов проекта: план построится по длине песни, припев — крупный план, остальное чередуется."))]),
      ];
      const songSections = [];
      if (songAsset) {
        const smartAt=songBlock.findIndex(n=>n?.textContent==="Faster Whisper CPU");
        // Split the song settings into meaningful groups without recreating controls.
        const audioStart=smartAt>=0?smartAt:8;
        const controls=songBlock.slice(audioStart+1);
        const actionsAt=controls.findIndex(n=>n?.classList?.contains("h3l-sr-audio-actions"));
        const endSettings=actionsAt>=0?actionsAt:controls.length;
        const fields=controls.slice(0,endSettings).filter(n=>n?.tagName==="LABEL");
        const info=controls.slice(0,endSettings).filter(n=>n && n.tagName!=="LABEL");
        songSections.push(h("section",{class:"h3l-sr-section"},...songBlock.slice(0,4),
          h("div",{class:"h3l-sr-grid"},...songBlock.slice(4,audioStart))));
        songSections.push(h("section",{class:"h3l-sr-section"},
          h("b",null,T("\u0420\u0430\u0441\u043f\u043e\u0437\u043d\u0430\u0432\u0430\u043d\u0438\u0435 \u0430\u0443\u0434\u0438\u043e (CPU)")),h("div",{class:"h3l-sr-grid"},...fields),
          h("div",{class:"h3l-sr-actions"},...info),
          ...controls.slice(endSettings).filter(Boolean)));
      } else songSections.push(h("section",{class:"h3l-sr-section"},...songBlock));
      const plan = st.plan;
      const seamBeats = (plan?.song?.split_mode === "vocal" ? plan.beats.slice(1) : []);
      const wave = this.srWave(this.srSong());   // выбранный трек проекта; null — если песни ещё нет
      const pct = (t) => 100 * Math.max(0, Math.min(1, t / Math.max(0.001, plan.seconds))) + "%";
      // Паузы: настоящие зазоры между словами, а не любой тёмный участок волны
      const pauses = [];
      if (wave && (st.words || []).length && plan?.song) {
        const ws = st.words, minPause = Number(plan.song.min_pause) || 0.35;
        const occupied=[...ws,...(st.activity||[]).map(([start,end])=>({start,end}))].sort((a,b)=>a.start-b.start);
        let end=occupied[0]?.end||0;
        for(let k=1;k<occupied.length;k++){
          const gap=occupied[k].start-end;
          if(gap+1e-9>=minPause&&gap<=4.0)pauses.push({a:end,b:occupied[k].start,gap});
          end=Math.max(end,occupied[k].end);
        }
      }
      const waveZoom=Math.max(1,Math.min(8,Number(st.waveZoom)||1));
      const unsafeCount=seamBeats.filter(b=>!b.seam?.safe).length;
      const showAll=st.seamFilter==="all" || unsafeCount===0;
      const seamReview = seamBeats.length ? h("div", { class: "h3l-sr-seams" },
        h("div",{class:"h3l-sr-toolbar"},
          h("b",null,T("Стыки песни")),
          h("button",{onclick:()=>{st.seamsCollapsed=!st.seamsCollapsed;this.srRender();}},st.seamsCollapsed?T("Развернуть"):T("Свернуть"))),
        h("div",{class:"h3l-sr-metrics"},
          h("span",{class:"ok"},T("Безопасные: {0}",seamBeats.length-unsafeCount)),
          h("span",{class:unsafeCount?"err":"ok"},T("Требуют проверки: {0}",unsafeCount))),
        ...(st.seamsCollapsed?[]:[
        ...(plan.song?.warnings?.length?[h("details",null,h("summary",null,T("\u041f\u0440\u0435\u0434\u0443\u043f\u0440\u0435\u0436\u0434\u0435\u043d\u0438\u044f ({0})",plan.song.warnings.length)),h("div",{class:"rep"},plan.song.warnings.join("\n")))]:[]),
        h("div", { class: "rep" }, T("Границы привязаны к сетке 17 кадров (≈0,708 с); ")
          + T("жёлтые линии — стыки, синие полоски — распознанные слова.")),
        ...((plan.song?.alignment_weak || []).length ? [h("div", { class: "rep err", title: (plan.song?.alignment_weak || []).join(" / ") },
          T("Строки с ненадёжным выравниванием ({0}): проверьте их стыки вручную.", plan.song?.alignment_weak?.length || 0))] : []),
        h("div",{class:"h3l-sr-wave-controls"},
          h("span",null,T("\u041c\u0430\u0441\u0448\u0442\u0430\u0431")+": "+waveZoom+"x"),
          h("input",{type:"range",min:1,max:8,step:1,value:waveZoom,title:T("\u041c\u0430\u0441\u0448\u0442\u0430\u0431 \u043f\u043e \u0432\u0440\u0435\u043c\u0435\u043d\u0438"),onchange:e=>this.srWaveZoom(Number(e.target.value))}),
          h("button",{onclick:()=>this.srWaveZoom(1)},T("\u0412\u0435\u0441\u044c \u0442\u0440\u0435\u043a")),
          h("button",{onclick:()=>this.srWaveFocus(st.plan.beats[st.reviewSeam||1]?.start_frame/24||0)},T("\u041a \u0441\u0442\u044b\u043a\u0443"))),
        h("div",{class:"h3l-sr-wave-scroll"},
        h("div",{class:"h3l-sr-wave-inner",style:"width:"+waveZoom*100+"%"},
        h("div", { class: "h3l-sr-wave", title: T("Распознанные слова и границы") },
          drawWave(h("canvas", null), wave, pauses),
          ...pauses.map(p => h("div", { class: "pause", title: T("Пауза {0} с", p.gap.toFixed(2)),
            style: "left:" + pct(p.a) + ";width:" + (100 * (p.b - p.a) / Math.max(0.001, plan.seconds)) + "%" })),
          ...(st.words || []).map(w => h("div", { class: "word", title: w.word,
            style: "left:" + pct(w.start) + ";width:" + Math.max(0.01, 100 * (w.end - w.start) / Math.max(0.001, plan.seconds)) + "%" },waveZoom>=4?w.word:"")),
          ...seamBeats.map((b, i) => {
            const line = h("div", { class: "seamline" + (b.seam?.safe ? "" : " unsafe"),
              title: T("Стык {0}: {1} с · потяните, чтобы перенести (шаг 17 кадров)", i + 1,
                       (b.start_frame / 24).toFixed(2)),
              style: "left:" + pct(b.start_frame / 24) });
            // Волна тянет стык: во время движения — свободно, на отпускании — по сетке 17 кадров
            line.onpointerdown = (ev) => {
              ev.preventDefault();
              const box = line.parentElement.getBoundingClientRect();
              if(st.writeBusy||st.wordBusy)return;
              st.reviewSeam=i+1;
              line.setPointerCapture(ev.pointerId);
              line.classList.add("drag");
              const move = (e) => {
                const t = Math.max(0, Math.min(plan.seconds, (e.clientX - box.left) / Math.max(1, box.width) * plan.seconds));
                line.style.left = pct(t);
                line.dataset.at = String(t);
              };
              const up = () => {
                line.classList.remove("drag");
                line.removeEventListener("pointermove", move);
                line.removeEventListener("pointerup", up);
                const t = Number(line.dataset.at || b.start_frame / 24);
                const snapped = Math.round(t * 24 / 17) * 17 / 24;      // сетка H3
                this.srSetSeam(i, Math.max(0.1, snapped));
              };
              line.addEventListener("pointermove", move);
              line.addEventListener("pointerup", up);
            };
            return line;
          })),
        h("div",{class:"h3l-sr-legend"},...Array.from({length:4*waveZoom+1},(_,i)=>{const t=plan.seconds*i/(4*waveZoom);return h("span",null,Math.floor(t/60)+":"+String(Math.floor(t%60)).padStart(2,"0"));})))),
        h("div",{class:"h3l-sr-actions"},
          h("button",{class:!showAll?"pri":"",onclick:()=>{st.seamFilter="unsafe";this.srRender();}},T("Только проблемные")+" ("+unsafeCount+")"),
          h("button",{class:showAll?"pri":"",onclick:()=>{st.seamFilter="all";this.srRender();}},T("Все стыки")+" ("+seamBeats.length+")"),
          h("button",{disabled:st.writeBusy||st.wordBusy,onclick:()=>{st.manualBreaks=null;st.adaptive=true;this.srPlan();}},T("Исправить стыки"))),
        h("div",{class:"h3l-sr-list"},...seamBeats.map((b, i) => (showAll||!b.seam?.safe)?h("div", { class: "seam" },
          h("span", null, T("Стык ") + (i + 1) + " · "),
          h("input", { type: "number", step: "0.708333", min: "0.1", max: String(plan.seconds),
            value: (b.start_frame / 24).toFixed(3),
            onchange: (e) => this.srSetSeam(i, Number(e.target.value)) }),
          h("span", { class: b.seam?.safe ? "ok" : "err" },
            b.seam?.safe ? T(" ✓ вокальная пауза ") : T(" ⚠ проверьте слова ")),
          h("span", null, b.seam?.before ? (" " + b.seam.before + " | " + b.seam.after) : "",
            b.seam?.safe===false && st.protectSeamFace===true ? h("small",{class:"err",style:"display:block"},({hands:T("\u0420\u0430\u043a\u0443\u0440\u0441: \u0440\u0443\u043a\u0438"),feet:T("\u0420\u0430\u043a\u0443\u0440\u0441: \u043d\u043e\u0433\u0438"),silhouette:T("\u0420\u0430\u043a\u0443\u0440\u0441: \u0441\u0438\u043b\u0443\u044d\u0442")}[b.seam.camera_style]||T("\u0420\u0430\u043a\u0443\u0440\u0441 \u0441\u043e \u0441\u043f\u0438\u043d\u044b"))):null),
          h("span", null, b.seam?.safe ? "" : T("(пауза {0} с)", Number(b.seam?.gap || 0).toFixed(2))),
          h("button",{title:T("\u0423\u0432\u0435\u043b\u0438\u0447\u0438\u0442\u044c \u0441\u0442\u044b\u043a"),onclick:()=>{st.reviewSeam=i+1;this.srWaveFocus(b.start_frame/24);}}, "?"),
          h("button", { onclick: () => this.srListen(b.start_frame / 24) }, T("▶ 3 с")),
          h("button", { title: T("Убрать этот стык — два отрезка станут одним"), onclick: () => this.srDropSeam(i) }, T("✕ стык")),
          h("button", { onclick: () => this.srSetSeam(i, (b.start_frame - 17) / 24) }, T("−17 кадров")),
          h("button", { onclick: () => this.srSetSeam(i, (b.start_frame + 17) / 24) }, T("+17 кадров"))):null).filter(Boolean))]))
        : null;
      const ideaCol = h("div", { class: "h3l-sr-col" },
        ...songSections,
        h("b", null, T("Идея")),
        area(st.idea, (v) => { st.idea = v; }, "idea"),
        h("div",{class:"h3l-sr-grid"},field(T("Длительность, с"), num(songAsset?songSec:st.seconds, (v) => { if(!songAsset)st.seconds = Number(v) || 30; }, songAsset?{disabled:true}:{})),
        field(T("Ширина"), num(st.width, (v) => { st.width = Number(v) || 1344; })),
        field(T("Высота"), num(st.height, (v) => { st.height = Number(v) || 768; })),
        field(T("Отрезков (0 — авто)"), num(st.beats, (v) => { st.beats = Number(v) || 0; })),
        field(T("Перекрытие, блоков"), num(st.overlap, (v) => { st.overlap = Number(v) || 0; })),
        field(T("Новая сцена каждые N отрезков"), num(st.cutEvery, (v) => { st.cutEvery = Math.max(0, Math.min(50, Math.trunc(Number(v) || 0))); this.srSaveDraft(); }, {min:0,max:50,step:1,disabled:!!(st.writeBusy||st.wordBusy||st.audioPreparing||st.projectBusy)}))),
        h("div", { class: "rep" }, T("Отрезок длиннее 13 с не планируется: время генерации почти не зависит от длины отрезка, поэтому 2×10 с выходят быстрее и ровнее, чем 1×20 с.")),
        h("div", { class: "rep" }, T("Цепочка продолжений копит материал и постепенно пережаривает картинку. Каждый N-й отрезок начинается с новой сцены: без перекрытия, со сменой плана — накопление сбрасывается. 0 — тянуть одну сцену.")),
        h("b", null, T("Референсы")),
        refChips, refRolesPanel,
        h("div", { class: "rep" }, picked.length ? T("Выбрано: {0}", picked.length) : T("Без референсов")),
        h("div", { class: "rep" }, T("Метки <Picture N> / <Video N> идут и в промты, и во все отрезки серии. Референсы берутся из ассетов текущего проекта.")),
        h("b", null, T("Персонажи")),
        cardChips,
        h("div", { class: "rep" }, st.cardIds.length ? T("Выбрано: {0}", st.cardIds.length) : T("Без персонажей")),
        h("div", { class: "rep" }, T("Карточки идут после референсов и попадают во все отрезки: описание внешности и голоса берётся из библиотеки.")),
        field(T("Стиль"), input(st.style, (v) => { st.style = v; })),
        field(T("Звук сцены"), input(st.sound, (v) => { st.sound = v; })),
        field(T("Дополнительно"), input(st.extra, (v) => { st.extra = v; })),
        this.p.story_bible?.text ? h("button",{disabled:!!st.writeBusy,onclick:()=>{
          const bible="User-approved story bible (stable facts, not new dialogue): "+this.p.story_bible.text;
          if(!st.extra.includes(bible)){st.extra=[st.extra,bible].filter(Boolean).join("\n");this.srSaveDraft();this.srRender();}
        }},T("Добавить Story Bible проекта в указания режиссёру")):null,
        field(T("\u041f\u0440\u043e\u0444\u0438\u043b\u044c \u043f\u0438\u0441\u0430\u0442\u0435\u043b\u044f"),h("select",{value:st.writerProfile||"auto",disabled:!!st.writeBusy,onchange:e=>{st.writerProfile=e.target.value;st.director=null;st.directorKey=null;this.srSaveDraft();this.srRender();}},
          ...[["auto",T("\u0410\u0432\u0442\u043e")],["music",T("\u041c\u0443\u0437\u044b\u043a\u0430\u043b\u044c\u043d\u044b\u0439 \u043a\u043b\u0438\u043f")],["film",T("\u041a\u0438\u043d\u043e")],["advertising",T("\u0420\u0435\u043a\u043b\u0430\u043c\u0430")],["dialogue",T("\u0414\u0438\u0430\u043b\u043e\u0433")],["ambient",T("\u0410\u0442\u043c\u043e\u0441\u0444\u0435\u0440\u043d\u043e\u0435 \u0432\u0438\u0434\u0435\u043e")],["viral",T("\u0412\u0438\u0440\u0443\u0441\u043d\u043e\u0435 \u0432\u0438\u0434\u0435\u043e")]].map(([value,label])=>h("option",{value,selected:value===(st.writerProfile||"auto")},label)))),
        songAsset ? field(T("Скрывать лицо на проблемных стыках"), h("input", {type:"checkbox", checked:st.protectSeamFace===true, disabled:!!(st.writeBusy||st.wordBusy||st.audioPreparing||st.projectBusy), title:T("При отключении лицо и губы могут оставаться в кадре. Предупреждения о разрыве слов сохраняются."), onchange:e=>{st.protectSeamFace=e.target.checked;st.director=null;st.directorKey=null;st.directorPartial=null;st.directorPartialKey=null;if(st.plan&&!st.planContext)st.planContext="stale";if(st.written&&!st.writerContext)st.writerContext="stale";this.srSaveDraft();this.srRender();}})) : null,
        field(T("Писать промты моделью"), h("input", { type: "checkbox", checked: st.useLlm, onchange: (e) => { st.useLlm = e.target.checked; } })),
        h("details",{open:true},h("summary",null,T("Сценарный контролёр")),
          field(T("Автоматическая проверка"),h("input",{type:"checkbox",checked:st.reviewAuto!==false,disabled:!!st.writeBusy,onchange:e=>{st.reviewAuto=e.target.checked;this.srSaveDraft();}})),
          field(T("Автоматическое исправление"),h("input",{type:"checkbox",checked:st.reviewFix!==false,disabled:!!st.writeBusy,onchange:e=>{st.reviewFix=e.target.checked;this.srSaveDraft();}})),
          field(T("Циклы исправлений (макс.)"),h("select",{disabled:!!st.writeBusy,onchange:e=>{st.reviewCycles=Number(e.target.value);this.srSaveDraft();}},
            ...[0,1,2].map(n=>h("option",{value:n,selected:n===Number(st.reviewCycles??2)},String(n))))),
          field(T("Review mode"),h("select",{disabled:!!st.writeBusy,onchange:e=>{st.reviewMode=e.target.value;this.srSaveDraft();}},...[["fast","Fast"],["standard","Standard"],["deep","Deep"]].map(([value,label])=>h("option",{value,selected:value===(st.reviewMode||"standard")},T(label))))),
          field(T("LLM контролёра (пусто — модель писателя)"),h("input",{value:st.reviewModel||"",disabled:!!st.writeBusy,onchange:e=>{st.reviewModel=e.target.value.trim();this.srSaveDraft();}})),
          h("button",{disabled:!!(st.writeBusy||st.wordBusy||st.audioPreparing||!plan||!plan.beats.every(b=>String(st.written?.segments?.[b.index]?.prompt||"").trim())),onclick:()=>this.srReviewManual()},T("Проверить сценарий")),
          h("div",{class:"rep"},T("Контролёр не меняет монтажную сетку, аудио и таймкоды. Спорные замечания остаются для ручной проверки."))),
        h("div", {class:"h3l-sr-actions h3l-sr-sticky"},
          h("button", { class: "pri", disabled: !!(st.writeBusy||st.wordBusy||st.audioPreparing), onclick: () => this.srPlan() }, T("План отрезков")),
          h("button", { disabled: !!(st.writeBusy || st.wordBusy || st.audioPreparing), onclick: () => this.srWrite() }, T("Написать промты")), st.writeBusy ? h("button", {onclick: () => this.srStopWriter(st)}, T("\u041e\u0441\u0442\u0430\u043d\u043e\u0432\u0438\u0442\u044c")) : null),
        h("div", { class: "rep" }, plan ? T("Отрезков: {0} · всего {1} с · бюджет {2}k токенов", plan.beats.length, plan.seconds.toFixed(1), Math.round(plan.budget / 1000)) : T("Плана пока нет")),
        (() => {
          const el = h("div", { class: "rep" }, st.report || "");
          st._status = el;                       // сюда пишутся статусы вместо полной перерисовки
          return el;
        })());

      const rows = [];
      (plan ? plan.beats : []).forEach((b, i) => {
        rows.push(h("tr", { class: i === st.shot ? "on" : "", onclick: () => { st.shot = i; this.srRender(); } },
          h("td", null, String(i + 1)), h("td", null, b.role || ""),
          h("td", null, b.seconds.toFixed(1)), h("td", null, `${b.frames}`),
          h("td", null, b.new_scene ? T("новая сцена") : `${b.overlap_blocks || 0}`),
          h("td", null, `${Math.round(b.tokens / 1000)}k`),
          h("td", null, b.shot ? shotLabel(b.shot) : ""),
          h("td", null, (b.lyrics || []).length ? String((b.lyrics || []).length) : ""),
          h("td", { class: b.tokens > plan.budget ? "err" : "ok" }, b.link === "extend" ? T("продолжение") : b.new_scene ? T("новая сцена") : T("стык")),
          h("td", null, h("button", { title: T("Разделить этот отрезок: новый стык в его середине"),
            disabled: !!st.writeBusy, onclick: () => this.srSplitBeat(i) }, T("＋ стык")))));
      });
      const seg = st.written ? st.written.segments[st.shot] : null;
      const promptCol = h("div", { class: "h3l-sr-col wide" },
        h("b", null, T("Отрезки и промты")),
        st.report ? (() => {
          const el = h("div", { class: "rep err", style: "margin:4px 0" }, st.report);
          st._status2 = el;
          return el;
        })() : null,
        ...(st.director?[h("details",null,h("summary",null,T("\u0420\u0435\u0436\u0438\u0441\u0441\u0451\u0440\u0441\u043a\u0438\u0439 \u043f\u043b\u0430\u043d")),h("div",{class:"rep"},st.director.bible),
          ...st.director.beats.map(b=>h("div",{class:"rep"},(b.index+1)+". "+b.goal+" / "+b.handoff, b.staging ? h("div",{class:"muted"},seriesStageNotes(b)) : null,
            h("button",{disabled:!!st.writeBusy,onclick:()=>this.srLockBeat(b.index)},T(this.srLockedBeats(st).some(x=>x.index===b.index)?"🔒 Изменить цель":"Зафиксировать цель")),
            this.srLockedBeats(st).some(x=>x.index===b.index)?h("button",{disabled:!!st.writeBusy,onclick:()=>this.srUnlockBeat(b.index)},T("Снять фиксацию")):null)))]:[]),
        ...(st.directorWarning?[h("div",{class:"rep err"},st.directorWarning)]:[]),
        ...(st.written?.segments?.some(s=>s?.writer_metrics)?[h("details",null,h("summary",null,T("\u0421\u0442\u0430\u0442\u0438\u0441\u0442\u0438\u043a\u0430 \u043f\u0438\u0441\u0430\u0442\u0435\u043b\u044f")),
          h("div",{class:"rep"},this.srWriterStats(st)),
          ...st.written.segments.filter(s=>s?.writer_metrics).map(s=>h("div",{class:"rep"},(s.index+1)+": "+s.writer_metrics.attempts+" / "+s.writer_metrics.seconds+" s",
            ...s.writer_metrics.errors.map(e=>h("div",{class:"rep"},e.error)),...s.writer_metrics.warnings.map(w=>h("div",{class:"rep"},w)))),
          ...Object.entries(st.writerFailures||{}).map(([i,e])=>h("div",{class:"rep err"},(Number(i)+1)+": "+(e?.error||e))))]:[]),
        ...(st.written?.review?[this.srReviewPanel(st)]:[]),
        ...(seamReview ? [seamReview] : []),
        plan ? h("div",{class:"h3l-sr-table"},h("table", null, h("thead", null, h("tr", null, h("th", null, "#"), h("th", null, T("Роль")),
          h("th", null, T("Секунды")), h("th", null, T("Кадры")), h("th", null, T("Перекрытие")),
          h("th", null, T("Токены")), h("th", null, T("План кадра")), h("th", null, T("Строк")),
          h("th", null, T("Связь")), h("th", null, T("Сегменты")))), h("tbody", null, ...rows)))
          : h("div", { class: "rep" }, T("Нажмите «План отрезков»")),
        h("div", null,
          h("button", { onclick: () => this.srProject(false) }, T("Создать проект")),
          h("button", { class: "pri", onclick: () => this.srProject(true) }, T("Создать и сохранить"))),
        plan && st.written ? h("div", null,
          h("div", { class: "rep" }, `${st.written.title || ""} ${st.written.logline ? "· " + st.written.logline : ""}`
            + ` · ${T("писатель: {0}", st.used === "llm" ? T("модель") : T("шаблон"))}`
            + ((seg || {}).note ? ` · ${T(seg.note)}` : "")),
          h("pre", null, (seg || {}).prompt || (contains(st.written.segments, st.shot) ? "" : T("Промта пока нет"))),
          h("button", { onclick: () => this.srCopy((seg || {}).prompt) }, T("Копировать промпт")),
          h("button", { disabled: !!(st.writeBusy || st.wordBusy), onclick: () => this.srRewrite() }, T("Написать заново")))
          : h("span", null, ""));

      const selectors=[".h3l-sr-body",".h3l-sr-col:not(.wide)",".h3l-sr-col.wide",".h3l-sr-list",".h3l-sr-table"];
      const scrolls=selectors.map(sel=>page.querySelector?.(sel)?.scrollTop||0);
      const oldWave=page.querySelector(".h3l-sr-wave-scroll");
      const center=st.waveCenter??(oldWave?(oldWave.scrollLeft+oldWave.clientWidth/2)/Math.max(1,oldWave.scrollWidth):.5);
      body.append(ideaCol, promptCol);
      page.querySelectorAll("canvas").forEach(c=>c._h3WaveObserver?.disconnect());
      page.replaceChildren(head, body);
      const newWave=page.querySelector(".h3l-sr-wave-scroll");
      if(newWave){newWave.scrollLeft=center*newWave.scrollWidth-newWave.clientWidth/2;st.waveCenter=null;}
      selectors.forEach((sel,i)=>{const el=page.querySelector?.(sel);if(el)el.scrollTop=scrolls[i];});        // старая панель живёт до последней строки новой
    },

    srCopy(text) {
      try { navigator.clipboard?.writeText(String(text || "")); this.toast(T("Промпт скопирован")); }
      catch (e) { this.toast(String(e.message || e), true); }
    },

    /** Песня для сервера: {asset, seconds, lyrics, lang} или null в обычной серии. */
    srSong() {
      const st = this.srState, a = (this.p.assets || []).find((x) => x.category === "audio" && x.id === st.songId);
      if (!a) return null;
      return { asset: a.id, name: a.name || a.file, file: a.file, subfolder: a.subfolder || "",
               type: a.type || "input", seconds: Number(a.duration || 0) || undefined,
               lyrics: st.lyrics || "", lang: st.vocalLang==="auto" ? (st.detectedLang||"auto") : (st.vocalLang||"auto") };
    },

    // Метки серии: <Picture n> для картинок-референсов, затем <Video n> для видео,
    // дальше карточки персонажей — их изображения продолжают нумерацию картинок.
    srActiveRefIds(st=this.srState) {
      const available=new Set((this.p?.assets||[]).filter(a=>a.category!=="audio").map(a=>a.id));
      return [...new Set((st?.refIds||[]).filter(id=>available.has(id)))];
    },

    srReferenceProject() {
      const st = this.srState;
      return C.normalizeProject({
        settings: {...this.p.settings, continuation_method: st.plan?.overlap_blocks ? (["lf_protected","lf_guide"].includes(this.p.settings.continuation_method)?this.p.settings.continuation_method:"overlap") : "h3studio",
          continuity_ref: !!st.plan?.overlap_blocks && this.p.settings.continuity_ref !== false && !this.p.settings.pi_scene_ref, overlap_blocks: st.plan?.overlap_blocks || 0},
        assets: this.p.assets || [],
        cards: st.cardSnaps,
        segments: (st.plan?.beats || [{link:"cut",frames:124}]).map(b => ({
          frames:b.frames, link:b.link, overlap_blocks:b.overlap_blocks,
          refs:this.srActiveRefIds(st), cards:st.cardIds.map(id => ({id,w:1,on:true}))
        }))
      });
    },

    srReferenceAttachments(index = 0) {
      if(!this.srActiveRefIds().length && !(this.srState?.cardIds||[]).length)return [];
      const p=this.srReferenceProject(),i=Math.max(0,Math.min(index,p.segments.length-1)),seg=p.segments[i];
      const out=C.orderedRefs(p,seg).slice(0,C.MAX_REF_IMAGES).map((a,n)=>({
        kind:"asset",token:"<Picture "+(n+1)+">",label:a.name||"",
        asset:{file:a.file,subfolder:a.subfolder||"",type:a.type||"input"}}));
      for(const card of C.cardLabels(p,seg,i)){
        if(card.image.length)out.push({kind:"card",id:card.id,token:"<Picture "+card.image[0]+">",label:card.snap.name||card.id});
      }
      return out;
    },

    srNotes(index = 0) {
      const p = this.srReferenceProject(), i = Math.max(0,Math.min(index,p.segments.length-1)), seg = p.segments[i];
      const out = [];
      const put = (kind, list) => list.forEach((a,j) => {
        const value=this.srState.refRoles?.[a.id]||{};
        const role=kind==="Picture"&&["appearance","face","location","prop","style"].includes(value.role)?value.role:"";
        const subject=Math.max(1,Math.min(99,Math.trunc(Number(value.subject)||1)));
        const note=role?"role="+role+(["appearance","face"].includes(role)?"; subject="+subject:""):
          "Asset title (metadata only, not a scene object): "+(a.name||a.file||a.id);
        out.push("<"+kind+" "+(j+1)+"> - "+note);
      });
      put("Picture", C.orderedRefs(p,seg));
      put("Video", C.videoRefs(p,seg).slice(0,C.MAX_REF_VIDEOS));
      put("Audio", C.audioRefs(p,seg).slice(0,C.MAX_REF_AUDIOS));
      const continuity = C.continuityPicture(p,i);
      if (continuity) out.push("<Picture "+continuity+"> - previous segment's final frame, continuity only");
      for (const card of C.cardLabels(p,seg,i)) {
        const sn = card.snap, name = sn.name || card.id;
        const look = String(sn.appearance || "").trim().slice(0,400);
        for (const n of card.image) out.push("<Picture "+n+"> - "+name+(look ? ": "+look : ""));
        for (const n of card.video) out.push("<Video "+n+"> - "+name+(look ? ": "+look : ""));
        for (const n of card.audio) out.push("<Audio "+n+"> - "+name+(sn.voice_description ? ": "+String(sn.voice_description).slice(0,300) : ""));
      }
      return out;
    },

    srPayload() {
      const st = this.srState;
      const song = this.srSong();
      return { idea: st.idea, seconds: song ? song.seconds : st.seconds, width: st.width, height: st.height,
               beats: st.beats || undefined, overlap_blocks: st.overlap, cut_every: st.cutEvery,
               refs: this.srActiveRefIds(st), cards: st.cardIds,
               ref_images: (this.p.assets || []).filter(isImg).filter((a) => st.refIds.includes(a.id)).length
                           + st.cardIds.length,
               ...(song ? { song, split_mode: st.splitMode, min_pause: st.minPause,
                              link_mode: st.linkMode, word_timestamps: st.words, adaptive:st.adaptive!==false, activity:st.activity||[], rhythm:st.rhythm||{},
                              manual_breaks: st.manualBreaks, protect_seam_face:st.protectSeamFace===true } : {}) };
    },

    /** Пики волны трека: один запрос на трек, дальше из кэша состояния. */
    srWaveZoom(value) {
      this.srState.waveZoom=Math.max(1,Math.min(8,Math.round(value)||1));
      this.srRender();
    },

    srWaveFocus(at) {
      const st=this.srState;
      if(!st.plan)return;
      st.waveZoom=Math.max(4,Number(st.waveZoom)||1);
      st.waveCenter=Math.max(0,Math.min(1,at/st.plan.seconds));
      this.srRender();
    },

    srWave(song) {
      const st = this.srState;
      if (!song || !song.asset || !song.file) return null;
      const key = [song.file, song.subfolder || "", song.type || ""].join("|");
      if (st.waveKey === key) return st.wave || null;
      if (st.waveBusy === key) return null;
      st.waveBusy = key;
      this.host.call("/h3lab/series/wave", { song, buckets: Math.max(2000,Math.min(16000,Math.ceil((song.seconds||60)*70))) }).then((d) => {
        st.wave = d; st.waveKey = key; st.waveBusy = ""; this.srRender();
      }).catch(() => { st.waveBusy = ""; });
      return null;
    },

    /** Прослушать три секунды вокруг стыка: трек играется из ассета, генерация не участвует. */
    srListen(at) {
      const song = this.srSong();
      if (!song || !song.file) return;
      try {
        if (this._srAudio) { this._srAudio.pause(); this._srAudio = null; }
        const el = new Audio(this.assetUrl({ file: song.file, subfolder: song.subfolder || "",
                                            type: song.type || "input" }));
        el.currentTime = Math.max(0, Number(at) - 1.5);
        el.addEventListener("timeupdate", () => { if (el.currentTime >= Number(at) + 1.5) el.pause(); });
        el.play();
        this._srAudio = el;
      } catch (e) { /* звук не влияет на план: ошибка воспроизведения не должна ломать экран */ }
    },

    srLanguages() {
      const codes="af am ar as az ba be bg bn bo br bs ca cs cy da de el en es et eu fa fi fo fr gl gu ha haw he hi hr ht hu hy id is it ja jw ka kk km kn ko la lb ln lo lt lv mg mi mk ml mn mr ms mt my ne nl nn no oc pa pl ps pt ro ru sa sd si sk sl sn so sq sr su sv sw ta te tg th tk tl tr tt uk ur uz vi yi yo yue zh".split(" ");
      let names;
      try{names=new Intl.DisplayNames([document.documentElement.lang||"ru"],{type:"language"});}
      catch(_){try{names=new Intl.DisplayNames(["ru"],{type:"language"});}catch(_){}}
      return codes.map(id=>[id,names?.of(id)||id]).sort((a,b)=>a[1].localeCompare(b[1]));
    },

    srAudioLabel(st=this.srState) {
      if(st.wordBusy||st.audioPreparing)return T("Обрабатываю аудио...");
      return String(st.lyrics||"").trim()
        ?T("Разметить текст и паузы")
        :T("Получить текст и паузы");
    },

    async srPrepareAudio() {
      const st=this.srState;
      if(!st||st.wordBusy||st.audioPreparing||st.writeBusy||!this.srSong())return;
      const hadText=!!String(st.lyrics||"").trim();
      st.audioPreparing=true;
      this.srRender();
      try{
        const ok=await this.srAnalyzeWords();
        if(ok&&this.srState===st&&hadText&&st.words.length)await this.srStampLyrics();
      }finally{
        st.audioPreparing=false;
        if(this.srState===st)this.srRender();
      }
    },

    async srAnalyzeWords() {
      const st = this.srState, song = this.srSong();
      if (st.wordBusy) {                              // второй запуск поверх идущего запрещён
        this.toast?.(T("Распознавание уже идёт"), true);
        return;
      }
      if (!song) {                                   // кнопка больше не «молчит» без трека
        st.report = T("Сначала выберите аудиотрек проекта: без него распознавать нечего.");
        this.srRender();
        return;
      }
      st.wordBusy = true;
      st.wordProgress = 0;
      st.stampMsg = "";                               // старые сообщения не переезжают в новый прогон
      const t0 = Date.now();
      st.report = T("\u0420\u0430\u0441\u043f\u043e\u0437\u043d\u0430\u0432\u0430\u043d\u0438\u0435 \u0430\u0443\u0434\u0438\u043e (CPU)");
      this.srRender();
      const apply = (result) => {
        const current=this.srSong();
        if(this.srState!==st || !current || current.asset!==song.asset || current.file!==song.file || current.subfolder!==song.subfolder) return;
        st.words = result.words || [];
        st.detectedLang=result.language||null;
        st.wordModel=result.model||st.wordModel;
        st.activity=result.activity||[]; st.rhythm=result.rhythm||{}; st.audioCached=!!result.cached; st.audioWarnings=result.warnings||[]; st.audioForce=false;
        if (!st.lyrics.trim() && result.lyrics) {
          st.lyrics = result.lyrics;
          st.report = T("Текст песни заполнен распознанным черновиком. Проверьте ошибки и нажмите «План отрезков».");
        } else {
          st.report = st.words.length ? T("Метки слов готовы. Введённый текст сохранён.")
            : T("Whisper не нашёл слов. Попробуйте более чистую вокальную дорожку.");
        }
        st.manualBreaks = null;
        st.plan = null;
        return st.words.length>0;
      };
      try {
        const started = await this.host.call("/h3lab/series/words", { song, language: st.vocalLang||"auto", options:{mode:"fast",device:"cpu",batch:false,asr_engine:st.asrEngine||"auto",force:!!st.audioForce} });
        if (started && started.model) {                 // какая именно модель и на чём считается
          st.wordModel = started.model + " · " + (String(started.device||"").startsWith("cuda") ? T("GPU") : T("CPU"));
          st.report = T("Модель: {0}", st.wordModel);
          this.srRender();
        }
        if (!started || !started.job_id) { return apply(started || {}); }   // старый сервер отвечает сразу
        for (let i = 0; i < 400; i += 1) {                                   // ~13 минут ожидания
          await new Promise((r) => setTimeout(r, 2000));
          const s = await this.host.get("/h3lab/series/words/state", { id: started.job_id });
          if (s.status === "done") { return apply(s); }
          if (s.status === "error") throw new Error(s.error || T("ASR: ошибка распознавания"));
          if (s.status === "unknown") throw new Error(T("Задание не найдено — нажмите кнопку ещё раз"));
          st.wordProgress = Number(s.progress || 0);
          const el = Math.round((Date.now() - t0) / 1000);
          const eta = st.wordProgress > 0.02 ? Math.max(1, Math.round(el * (1 - st.wordProgress) / st.wordProgress)) : null;
          st.wordModel = [s.model, String(s.device||"").startsWith("cuda") ? T("GPU") : (s.device ? T("CPU") : "")]
            .filter(Boolean).join(" · ");
          st.report = T("ASR: {0}% · прошло {1} с{2}", Math.round(st.wordProgress * 100), el,
                        eta !== null ? T(" · осталось ~{0} с", eta) : "")
            + (st.wordModel ? " · " + st.wordModel : "");
          this.srTick();                                 // только полоска и процент, панель не перестраивается
        }
        throw new Error(T("Распознавание идёт слишком долго — остановите и проверьте модель Whisper"));
      } catch (e) {
        st.report = String(e.message || e);
        this.toast?.(st.report, true);                // ошибка видна, а не спрятана в строке статуса
      } finally {
        st.wordBusy = false;
        st._prog = null;                              // полоска убирается, панель возвращается в рабочее состояние
        if (st.words.length) st.wordProgress = 1;
        this.srRender();
      }
    },

    /** Время строк из Whisper: вставляем метки в текст, сам текст не трогаем. */
    /** Строка статуса: обновляем текстом, не перестраивая панель. */
    srStatus() {
      const st = this.srState;
      let alive = false;
      for (const el of [st?._status, st?._status2]) {
        if (el && el.isConnected) { el.textContent = st.report || ""; alive = true; }
      }
      if (!alive) this.srRender();
    },

    /** Обновить только полоску прогресса, не перестраивая панель (иначе нельзя ни печатать, ни тянуть размеры). */
    srTick() {
      const st = this.srState, ref = st && st._prog;
      const pct = Math.round((st?.wordProgress || 0) * 100);
      if (ref && ref.bar?.isConnected) {
        ref.bar.style.width = Math.max(2, pct) + "%";
        if (ref.pct) ref.pct.textContent = pct + "%";
        return;
      }
      this.srRender();
    },

    async srStampLyrics() {
      const st = this.srState;
      const say = (m) => { st.stampMsg = m; st.report = m; this.srRender(); };
      if (!st.lyrics.trim()) { say(T("Сначала введите текст песни")); this.toast?.(st.stampMsg, true); return; }
      if (!(st.words || []).length) {                 // нет меток — сначала распознаём, потом ставим время
        say(T("Сначала распознаю слова, потом проставлю время…"));
        await this.srAnalyzeWords();
        if (!(st.words || []).length) return;         // причина уже показана анализом
      }
      try {
        say(T("Проставляю время строк…"));
        const r = await this.host.call("/h3lab/series/align",
          { lyrics: st.lyrics, seconds: Number(this.srSong()?.seconds || st.seconds) || 0, words: st.words });
        if (!r || !r.text) throw new Error(T("Сервер вернул пустой текст"));
        st.lyrics = r.text;
        st.plan = null;
        say(r.stamped
          ? T("Метки времени поставлены: {0} строк{1}", r.stamped,
              (r.weak || []).length ? T(" · ненадёжных: {0}", r.weak.length) : "")
          : T("Не удалось сопоставить строки со словами — проверьте текст"));
      } catch (e) {
        say(String(e.message || e));
        this.toast?.(String(e.message || e), true);
      }
    },

    /** Разделить отрезок: новый стык в середине, дальше план пересчитывается по нему. */
    async srSplitBeat(i) {
      const st = this.srState, plan = st.plan;
      if (!plan || !plan.beats[i]) { this.toast?.(T("Сначала постройте план отрезков"), true); return; }
      const b = plan.beats[i];
      const mid = (Number(b.start_frame) + Number(b.frames) / 2) / 24;
      await this.srInsertSeam(mid);
    },

    async srInsertSeam(seconds) {
      const st = this.srState;
      const base = (st.plan?.beats || []).slice(1).map((b) => b.start_frame / 24);
      const list = [...(st.manualBreaks || base), seconds].sort((a, b) => a - b);
      st.manualBreaks = list;
      st.beats = list.length + 1;                 // сервер сверяет число ручных границ с числом отрезков
      this.toast?.(T("Добавлен стык {0} с → отрезков {1}", seconds.toFixed(2), list.length + 1));
      await this.srPlan();
    },

    /** Убрать стык: два отрезка сливаются в один. */
    async srDropSeam(index) {
      const st = this.srState;
      const base = (st.plan?.beats || []).slice(1).map((b) => b.start_frame / 24);
      const list = [...(st.manualBreaks || base)];
      if (index < 0 || index >= list.length) return;
      const natural = (st.plan?.beats || []).length;
      if (list.length < natural - 1) {          // меньше, чем помещается по длительности, план не собрать
        this.toast?.(T("План не даёт меньше {0} отрезков — увеличьте длительность", natural), true);
        return;
      }
      list.splice(index, 1);
      st.manualBreaks = list;
      st.beats = list.length + 1;
      this.toast?.(T("Стык убран → отрезков {0}", list.length + 1));
      await this.srPlan();
    },

    async srSetSeam(index, seconds) {
      const st = this.srState;
      const t = typeof seconds === "string" ? Number(String(seconds).replace(",", ".")) : seconds;
      if (!st.plan) { this.toast?.(T("Сначала постройте план отрезков"), true); return; }
      if (!Number.isFinite(t)) { this.toast?.(T("Введите время числом, например 8.5"), true); return; }
      this.toast?.(T("Стык {0}: {1} с", index + 1, t.toFixed(2)));
      seconds = t;
      const previous = st.manualBreaks || st.plan.beats.slice(1).map(b => b.start_frame / 24);
      st.manualBreaks = [...previous];
      st.manualBreaks[index] = seconds;
      await this.srPlan();
    },

    srPromptContext(st=this.srState) {
      return JSON.stringify([st.idea,st.style,st.sound,st.extra,st.refIds,st.cardIds,st.cardSnaps,this.srSong(),st.useLlm,...(Object.keys(st.refRoles||{}).length?[st.refRoles]:[]),...(st.protectSeamFace!==true&&this.srSong()?[false]:[])]);
    },

    srReusePrompts(oldPlan,newPlan,written) {
      if(!oldPlan||!written||oldPlan.beats.length!==newPlan.beats.length)return null;
      const count=newPlan.beats.length;
      const signature=(p,i)=>JSON.stringify([p.beats[i],p.beats[i+1]?.seam||null,p.beats[i+1]?.overlap||0]);
      const segments=[];
      for(let i=0;i<count;i++){
        const old=written.segments?.[i], b=newPlan.beats[i];
        const same=signature(oldPlan,i)===signature(newPlan,i);
        if(same&&old?.prompt&&(b.link!=="extend"||i===0||segments[i-1]))segments[i]=old;
        else segments[i]=null;
      }
      return {...written,segments};
    },

    srInvalidZeroCutPlan(st=this.srState) {
      // Old drafts may have automatic mixed cuts even with an explicit zero.
      return !!(st?.plan && Number(st.cutEvery)===0 &&
        !(this.srSong() && st.splitMode==="vocal" && st.linkMode==="cut") &&
        st.plan.beats?.some((b,i)=>i>0&&(b.new_scene||b.link!=="extend")));
    },

    async srPlan() {
      const st = this.srState;
      try {
        st.report = T("Считаю план…"); this.srRender();
        const payload=this.srPayload(), context=this.srPromptContext(st);
        const oldPlan=st.plan, oldWritten=st.written;
        const nextPlan=await this.host.call("/h3lab/series/plan",payload);
        if(this.srState!==st)return;
        st.plan=nextPlan;
        if(st.storyLocks&&st.storyLocks.key!==this.srStoryLockKey(st)){st.storyLocks=null;st.storyDirtyBeats=[];}
        st.planContext=JSON.stringify(payload);
        st.written=st.writerContext===context?this.srReusePrompts(oldPlan,nextPlan,oldWritten):null;
        if(oldPlan&&JSON.stringify(oldPlan.beats)!==JSON.stringify(nextPlan.beats))st.writerFailures={};
        st.project=null; delete st.writerPending; st.shot = Math.min(st.shot, st.plan.beats.length - 1);
        st.report = st.plan.over_budget.length ? T("Есть отрезки сверх бюджета: {0}", st.plan.over_budget.join(", ")) : "";
      } catch (e) { st.report = String(e.message || e); this.toast?.(st.report, true); }
      this.srRender();
    },

    // One segment per request: a long series never depends on one long answer, and a model that stalls
    // costs a single segment (that one falls back to the template writer) instead of the whole series.
    async srStopWriter(st=this.srState) {
      st.writeStop=true;
      const id=st.writerPending?.id;
      if(!id)return;
      try{await this.host.call("/h3lab/series/write/cancel",{id});}
      catch(e){this.toast?.(String(e.message||e),true);}
    },

    async srWriterRequest(body, st=this.srState) {
      const path="/h3lab/series/write";
      if(typeof this.host.get!=="function") return this.host.call(path,body);
      // Do not persist provider credentials. Hash the request identity, excluding its key.
      const {api_key, director_resume, ...identity}=body;
      const raw=JSON.stringify(identity);
      let hash=2166136261;
      for(let i=0;i<raw.length;i++)hash=Math.imul(hash^raw.charCodeAt(i),16777619);
      const key=body.only+":"+raw.length+":"+(hash>>>0).toString(16);
      const pending=st.writerPending;
      const id=pending?.key===key?pending.id:(globalThis.crypto?.randomUUID?.() || ("series-"+Date.now()+"-"+Math.random().toString(36).slice(2)));
      st.writerPending={key,id};
      this.srSaveDraft(st);
      const clear=()=>{if(st.writerPending?.id===id){delete st.writerPending;this.srSaveDraft(st);}};
      let job;
      const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
      // Start requests are idempotent. A lost response must not repeat the LLM call.
      for(let attempt=0;attempt<3;attempt++){
        try{job=await this.host.call(path,{...body,request_id:id});break;}
        catch(e){
          if(!e.transport || attempt===2)throw e;
          await sleep(1000*(attempt+1));
        }
      }
      if(job?.written||job?.director||job?.review){clear();return job;} // older server, synchronous response
      if(!job?.job_id)throw new Error("Series writer returned no job ID");
      const deadline=Date.now()+20*60*1000;
      let lost=0,cancelSent=false;
      while(Date.now()<deadline){
        if(body.writer_mode==="director" && this.srState===st){
          const p=job.progress;
          if(p){
            const key=this.srDirectorKey(st);
            if(p.checkpoint && key===st.directorPartialKey && JSON.stringify(p.checkpoint)!==JSON.stringify(st.directorPartial)){
              st.directorPartial=p.checkpoint;this.srSaveDraft(st);
            }
            const elapsed=Math.round(job.elapsed_seconds||0);
            st.report=T("\u0420\u0435\u0436\u0438\u0441\u0441\u0451\u0440: {0}/{1} \u00b7 \u0437\u0430\u043f\u0440\u043e\u0441 {2} \u00b7 {3} \u0441 (\u0432\u0441\u0435\u0433\u043e {4} \u0441) \u00b7 {5}",p.accepted||0,p.total||st.plan.beats.length,p.attempt||0,Math.round(p.request_seconds||0),elapsed,p.model||body.api_model||"");
            if(p.reason)st.report+=" | "+String(p.reason).slice(0,200);
            this.srStatus();
          }else if(job.state==="queued"){st.report=T("\u0420\u0435\u0436\u0438\u0441\u0441\u0451\u0440: \u0432 \u043e\u0447\u0435\u0440\u0435\u0434\u0438");this.srStatus();}
        }
        if(body.writer_mode==="review" && this.srState===st){
          const p=job.progress||{};
          st.report=T("Контролёр: {0}/{1} · цикл {2} · {3} с",p.checked||0,p.requested||st.plan.beats.length,p.cycle||0,Math.round(job.elapsed_seconds||0))+" · "+(p.phase==="repair"?T("Исправление"):T("Проверка"))+" · "+(p.model||body.review_model||body.api_model||"");
          if(job.state==="queued")st.report=T("Reviewer queued");
          else {
            if(p.indices?.length)st.report+=" | "+T("Segments")+": "+p.indices.map(i=>i+1).join(", ");
            st.report+=" | "+T("Requests")+": "+(p.requests||0)+" | "+T("Retries")+": "+(p.retries||0);
            if(p.request_seconds!=null&&p.indices?.length)st.report+=" | "+Math.round(p.request_seconds)+" s";
            if(p.cache_hits)st.report+=" | cache "+p.cache_hits;
            if(p.reason)st.report+=" | "+String(p.reason).slice(0,200);
          }
          this.srStatus();
        }
        if(st.writeStop&&!cancelSent&&["queued","running"].includes(job.state)){
          try{await this.host.call(path+"/cancel",{id});cancelSent=true;}catch(e){if(!e.transport)throw e;}
        }
        if(job.state==="done"){clear();return job.result;}
        if(job.state==="cancelled"){clear();throw new Error("Series writer cancelled");}
        if(job.state==="error"){clear();throw new Error(job.error||"LLM request failed");}
        if(job.state==="unknown"){clear();throw new Error(T("Сервер потерял задание записи промта. Возобновите запись."));}
        await sleep(1500);
        try{job=await this.host.get(path+"/state",{id:job.job_id});lost=0;}
        catch(e){
          if(!e.transport || ++lost>=20)throw e;
        }
      }
      // Do not leave a timed-out job occupying the only writer worker.
      try{await this.host.call(path+"/cancel",{id});}catch(_){}
      throw new Error("Series writer job exceeded 20 minutes; cancellation requested: "+id);
    },

    srWriterStats(st=this.srState) {
      const rows=(st.written?.segments||[]).filter(s=>s?.writer_metrics).map(s=>s.writer_metrics);
      const first=rows.filter(x=>x.attempts===1&&!x.prior_failed_jobs).length;
      const failures=Object.keys(st.writerFailures||{}).length;
      return T("\u0421 \u043f\u0435\u0440\u0432\u043e\u0439 \u043f\u043e\u043f\u044b\u0442\u043a\u0438: {0}/{1}; \u043e\u0448\u0438\u0431\u043e\u043a: {2}",first,rows.length+failures,failures);
    },

    srStoryLockKey(st=this.srState){
      return JSON.stringify([st.idea,st.plan?.beats?.map(b=>[b.index,b.frames,b.link,b.overlap,b.start_frame])]);
    },
    srLockedBeats(st=this.srState){
      return st.storyLocks?.key===this.srStoryLockKey(st)?(st.storyLocks.rows||[]):[];
    },
    srLockBeat(i){
      const st=this.srState,b=st.director?.beats?.[i];if(!b||st.writeBusy)return;
      const goal=window.prompt(T("Фиксированная цель отрезка"),b.goal);if(goal===null)return;
      const handoff=window.prompt(T("Фиксированное конечное состояние"),b.handoff);if(handoff===null)return;
      if(!goal.trim()||!handoff.trim()||goal.length>1200||handoff.length>1200)return this.toast(T("Заполните цель и конец (до 1200 символов)"),true);
      const row={index:i,goal:goal.trim(),handoff:handoff.trim(),...(goal.trim()===b.goal&&handoff.trim()===b.handoff&&b.staging?{staging:b.staging}:{})};
      const rows=this.srLockedBeats(st).filter(x=>x.index!==i).concat(row);
      st.storyLocks={key:this.srStoryLockKey(st),rows};
      st.director.beats[i]=row;
      // Do not delete existing prompts or takes. Mark the changed chain for explicit rewriting.
      if(row.goal!==b.goal||row.handoff!==b.handoff){
        const dirty=new Set(st.storyDirtyBeats||[]);for(let j=i;j<st.plan.beats.length;j++){
          if(j>i&&st.plan.beats[j].link!=="extend")break;
          if(st.written?.segments?.[j]?.prompt)dirty.add(j);
        }st.storyDirtyBeats=[...dirty];st.reviewContext=null;
      }
      st.report=T("Цель зафиксирована. Изменённые промпты необходимо переписать перед созданием проекта.");
      this.srSaveDraft(st);this.srRender();
    },
    srUnlockBeat(i){
      const st=this.srState;if(st.writeBusy)return;
      st.storyLocks={key:this.srStoryLockKey(st),rows:this.srLockedBeats(st).filter(x=>x.index!==i)};
      this.srSaveDraft(st);this.srRender();
    },
    srDirectorKey(st=this.srState) {
      return JSON.stringify(["visual-contract-v1",this.srPromptContext(st),st.writerProfile||"auto",st.plan?.beats]);
    },

    async srEnsureDirector(st,cfg) {
      if(!st.useLlm||st.writeStop||!st.plan)return;
      const key=this.srDirectorKey(st);
      if(st.directorKey===key&&st.director?.beats?.length===st.plan.beats.length)return true;
      st.director=null;st.directorWarning="";
      if(st.directorPartialKey!==key){st.directorPartial=null;st.directorPartialKey=key;}
      st.report=T("\u041f\u0438\u0448\u0443 \u0440\u0435\u0436\u0438\u0441\u0441\u0451\u0440\u0441\u043a\u0438\u0439 \u043f\u043b\u0430\u043d");this.srStatus();
      const body={plan:st.plan,writer_mode:"director",profile:st.writerProfile||(this.srSong()?"music":"auto"),
        style:st.style,extra:st.extra,song:this.srSong()||undefined,use_llm:true,allow_fallback:false,ref_notes:this.srNotes(0),attachments:this.srReferenceAttachments(0),word_timestamps:st.words||[],
        prior:(st.written?.segments||[]).filter(s=>s?.prompt).map(s=>({index:s.index,state:s.scene_state||{},summary:s.prompt.slice(0,900)})),
        api_base:cfg.api_base,api_key:cfg.api_key,api_model:cfg.api_model,temperature:cfg.temperature,
        director_resume:st.directorPartial||undefined,locked_beats:this.srLockedBeats(st),
        stream_timeout:Math.min(180,Math.max(30,Number(cfg.stream_timeout)||120))};
      try{
        const d=await this.srWriterRequest(body,st);
        if(this.srState!==st||st.writeStop||this.srDirectorKey(st)!==key)return;
        if(d.director?.beats?.length!==st.plan.beats.length)throw new Error("Invalid director plan");
        st.director=d.director;st.directorKey=key;st.directorPartial=null;st.directorPartialKey=null;
      }catch(e){
        if(!st.writeStop)st.directorWarning=T("\u041f\u043b\u0430\u043d \u0440\u0435\u0436\u0438\u0441\u0441\u0451\u0440\u0430 \u043d\u0435 \u0433\u043e\u0442\u043e\u0432: {0}",String(e.message||e));
      }
      this.srSaveDraft(st);
      if(st.directorKey===key&&st.director?.beats?.length===st.plan.beats.length)return true;
      if(!st.writeStop){
        st.report=(st.directorWarning||"Director plan incomplete")+" | "+(st.directorPartial?.beats?.length||0)+"/"+st.plan.beats.length;
        this.srStatus();
      }
      return false;
    },

    async srWriteOne(k, useLlm, st = this.srState, cfg = recallAssistant((this.p.assistant || {}).cfg || {}).cfg) {
      // один отрезок — это короткий ответ: не просим у модели 32k, иначе ответ не успевает дойти,
      // а стрим обрывается (так и появилось «Fetch timeout» на серии из девяти отрезков)
      // полный промт отрезка — это шесть секций на несколько тысяч знаков: на 6000 токенов thinking-модель
      // упиралась в потолок и отдавала обрезанный ответ, который не разбирался как JSON
      const cap = Math.max(2048, Math.min(8192, Number(cfg.max_tokens) || 4096));
      const refNotes = this.srNotes(k);
      const previous = k > 0 && st.plan.beats[k]?.link === "extend"
        ? (st.written?.segments?.[k - 1]?.prompt || "") : "";
      const body = { plan: st.plan, idea: st.idea, style: st.style, sound: st.sound, extra: st.extra,
                     previous_prompt: previous.replace(/<(Picture|Video|Audio) \d+>/g, "$1 reference from the preceding shot"),
                     only: k, use_llm: useLlm !== false, allow_fallback: false,
                     refs: this.srActiveRefIds(st), ref_notes: refNotes, attachments:this.srReferenceAttachments(k), word_timestamps:st.words||[],
                     song: this.srSong() || undefined,
                     language: this.srSong()?.lang || "auto",
                     api_base: cfg.api_base, api_key: cfg.api_key, api_model: cfg.api_model,
                     temperature: cfg.temperature, max_tokens: cap,
                     stream_timeout: Math.min(180, Math.max(15, Number(cfg.stream_timeout) || 120)) };
      const context=this.srPromptContext(st);
      body.profile=st.writerProfile||(this.srSong()?"music":"auto");
      body.writer_history=(st.written?.segments||[]).filter(s=>s?.writer_metrics && s.writer_metrics.model===cfg.api_model)
        .slice(-24).map(s=>({errors:s.writer_metrics.errors||[]}));
      for(const f of Object.values(st.writerFailures||{})){
        if(f && typeof f==="object" && f.model===cfg.api_model)body.writer_history.push({errors:[{error:f.error}]});
      }
      if(st.director&&st.directorKey===this.srDirectorKey(st))body.director=st.director;
      body.scene_history=(st.written?.segments||[]).slice(0,k).filter(s=>s?.prompt).slice(-5).map(s=>{
        const event=s.state_prompt===s.prompt?s.story_event:null;
        const subject=String(s.prompt).split("subject_definitions:")[1]?.split("summary:")[0]?.trim()||"";
        const summary=String(s.prompt).split("summary:")[1]?.split(/retention_analysis:|detailed_description:/)[0]?.trim()||"";
        return {index:s.index,...(event||{identity:subject,event:summary})};
      });
      const predecessor=st.written?.segments?.[k-1];
      if(previous&&predecessor?.scene_state&&predecessor.state_prompt===previous)body.scene_state=predecessor.scene_state;
      const d = await this.srWriterRequest(body,st);
      if (st.plan !== body.plan) throw new Error("Series plan changed while writing");
      if(useLlm!==false && d.used!=="llm")throw new Error("LLM unavailable; template not substituted automatically");
      const segs = (d.written && d.written.segments) || [];
      if (!segs.length) throw new Error(T("Отрезок {0} пришёл без промта", k + 1));
      if (segs.length > 1) {                 // an older server still writes the whole series in one answer
        for (const one of segs) if (one && one.index !== undefined) st.written.segments[one.index] = one;
        st.allAtOnce = true;
      }
      const seg = segs.find((s) => s && s.index === k);
      if (!seg || !String(seg.prompt || "").trim()) throw new Error("Missing or mismatched segment " + (k + 1));
      if(seg.scene_state)seg.state_prompt=seg.prompt;
      if(seg.writer_metrics){
        seg.writer_metrics.model=String(cfg.api_model||"");
        const failed=st.writerFailures?.[k];
        seg.writer_metrics.prior_failed_jobs=Number(failed?.cycles||(failed?1:0));
      }
      st.written.segments[k] = seg;
      if(st.storyDirtyBeats)st.storyDirtyBeats=st.storyDirtyBeats.filter(i=>i!==k);
      if(st.writerFailures)delete st.writerFailures[k];
      st.written.title = st.written.title || d.written.title || "";
      st.written.logline = st.written.logline || d.written.logline || "";
      st.writerContext=context;
      this.srSaveDraft(st);
      return d.used;
    },

    /** Один отрезок: модель, один повтор, затем шаблон. Возвращает true, если промт написан моделью. */
    async srWriteOneSafe(k, st = this.srState, cfg = recallAssistant((this.p.assistant || {}).cfg || {}).cfg) {
      // The server owns the single format retry. Never retry again in the UI.
      const used = await this.srWriteOne(k, st.useLlm, st, cfg);
      if (st.useLlm && used !== "llm") throw new Error("LLM unavailable; template not substituted automatically");
      return used === "llm";
    },

    srReviewKey(st=this.srState) {
      // No credentials; the report becomes stale if any story/plan/reference/prompt changes.
      const raw=JSON.stringify([this.srPromptContext(st),st.plan,st.director||null,
        (st.written?.segments||[]).map(s=>s?.prompt||"")]);
      let hash=2166136261;
      for(let i=0;i<raw.length;i++)hash=Math.imul(hash^raw.charCodeAt(i),16777619);
      return "v1:"+raw.length+":"+(hash>>>0).toString(16);
    },

    srReviewPanel(st=this.srState) {
      const r=st.written.review;
      const fresh=st.reviewContext===this.srReviewKey(st);
      const issues=Array.isArray(r.issues)?r.issues:[];
      return h("details",{open:true},h("summary",null,T("Отчёт контролёра")),
        h("div",{class:"rep "+(!fresh||r.status!=="passed"?"err":"ok")},
          !fresh?T("Отчёт устарел — проверьте сценарий повторно"):
          r.status==="passed"?T("Проверено: замечаний нет"):
          r.status==="static_only"?T("Только программная проверка — LLM не использовалась"):
          r.status==="incomplete"?T("Проверка не завершена"):T("Остались замечания")),
        h("div",{class:"rep"},T("Сегментов: {0} · исправлений: {1} · циклов: {2} · критических: {3} · замечаний: {4}",r.segments||0,(r.changed_indices||[]).length,r.cycles||0,r.critical||0,r.warnings||0)),
        r.model?h("div",{class:"rep"},r.model):null,
        h("div",{class:"rep"},"Verified: "+(r.checked_indices||[]).length+"/"+(r.segments||0)+" | Resumed: "+(r.resumed_indices||[]).length),
        (r.unverified_indices||[]).length?h("div",{class:"rep err"},"Unverified: "+r.unverified_indices.map(i=>i+1).join(", ")):null,
        (r.rolled_back_indices||[]).length?h("div",{class:"rep err"},"Reverted repairs: "+r.rolled_back_indices.map(i=>i+1).join(", ")):null,

        r.error?h("div",{class:"rep err"},r.error):null,
        r.rolled_back?h("div",{class:"rep err"},T("Исправления отменены: повторная проверка не завершена.")):null,
        r.file?h("div",{class:"rep"},r.file):null,
        ...issues.map(x=>h("div",{class:"rep "+(x.severity==="critical"?"err":"")},
          h("button",{onclick:()=>{st.shot=x.index;this.srRender();}},String(x.index+1)),
          " "+x.category+" · "+x.message)),
        ...(r.rejected||[]).map(x=>h("div",{class:"rep err"},String(x.index+1)+": "+x.reason)),
        ...(r.changes||[]).length?[h("details",null,h("summary",null,T("История исправлений")),
          ...(r.changes||[]).map(x=>h("details",null,h("summary",null,String(x.index+1)+" · "+x.message),
            h("div",{class:"rep"},T("До")),h("pre",null,x.before),
            h("div",{class:"rep"},T("После")),h("pre",null,x.after))))]:[],
        h("button",{onclick:()=>this.srCopy(JSON.stringify(r,null,2))},T("Копировать отчёт")));
    },

    async srReview(st=this.srState,cfg=recallAssistant((this.p.assistant||{}).cfg||{}).cfg) {
      if(!st?.plan||!st.written||!st.plan.beats.every(b=>String(st.written.segments[b.index]?.prompt||"").trim()))return false;
      if(st.storyDirtyBeats?.length){st.report=T("Сначала перепишите промпты, изменённые фиксированной целью.");this.srStatus();return false;}
      const context=this.srReviewKey(st);
      const plan=st.plan;
      const model=String(st.reviewModel||cfg.api_model||"").trim();
      const request={writer_mode:"review",plan,written:{...st.written,review:undefined},style:st.style,extra:st.extra,
        director:st.director&&st.directorKey===this.srDirectorKey(st)?st.director:undefined,
        review_refs:plan.beats.map(b=>this.srNotes(b.index)),
        // Direct asset slots have stable numbering throughout the series. Card slots may move
        // when an Extend inserts a continuity image; their descriptions remain in review_refs.
        attachments:this.srReferenceAttachments(0).filter(a=>a.kind==="asset"),
        song:this.srSong()||undefined,word_timestamps:st.words||[],
        review_mode:st.reviewMode||"standard",review_fix:st.reviewFix!==false,review_cycles:Math.max(0,Math.min(2,Number(st.reviewCycles??2)||0)),
        use_llm:!!model,api_base:cfg.api_base,api_key:cfg.api_key,api_model:model,
        stream_timeout:Math.min(st.reviewMode==="deep"?90:60,Math.max(15,Number(cfg.stream_timeout)||60))};
      if(st.written.review?.status==="incomplete"&&st.reviewContext===context)request.review_resume_id=st.written.review.id;
      st.report=T("Контролёр: проверка сценария");this.srStatus();
      try{
        const result=await this.srWriterRequest(request,st);
        if(this.srState!==st||st.writeStop||st.plan!==plan||this.srReviewKey(st)!==context)return false;
        if(!result?.review||!Array.isArray(result.written?.segments)||result.written.segments.length!==plan.beats.length)throw new Error("Incomplete review result");
        st.written=result.written;st.reviewContext=this.srReviewKey(st);
        st.project=null;
        st.report=T("Контролёр: исправлено {0}, критических {1}, замечаний {2}",(result.review.changed_indices||[]).length,result.review.critical||0,result.review.warnings||0);
        if(!result.review.complete)st.report+=" · "+T("Не завершена полная LLM-проверка");
        this.srSaveDraft(st);
        return true;
      }catch(e){
        if(!st.writeStop){st.report=T("Ошибка контролёра")+": "+String(e.message||e);this.toast?.(st.report,true);}
        return false;
      }
    },

    async srReviewManual(){
      const st=this.srState;
      if(!st||st.writeBusy||st.wordBusy||st.audioPreparing)return;
      st.writeBusy=true;st.writeStop=false;this.srRender();
      try{await this.srReview(st);}
      finally{st.writeBusy=false;if(this.srState===st)this.srRender();}
    },

    async srWrite() {
      const st = this.srState;
      if (!st || st.writeBusy || st.wordBusy || st.audioPreparing) return;
      st.writeBusy = true;
      st.writeStop = false;
      const cfg = recallAssistant((this.p.assistant || {}).cfg || {}).cfg;
      const render = () => { if (this.srState === st) this.srRender(); };
      const status = () => { if (this.srState === st) this.srStatus(); };
      try {
        if (!st.plan || this.srInvalidZeroCutPlan(st) || (st.planContext&&st.planContext!==JSON.stringify(this.srPayload()))) await this.srPlan();
        if (!st.plan || this.srState !== st || this.srInvalidZeroCutPlan(st)) return;
        const plan = st.plan, n = plan.beats.length;
        if(st.writerContext&&st.writerContext!==this.srPromptContext(st)){st.written=null;st.writerFailures={};}
        st.written ||= {segments: [], title: "", logline: ""};
        st.firstError = ""; st.allAtOnce = false;
        const blocked=[];
        if((st.written.segments.filter(x=>x?.prompt).length<n || st.storyDirtyBeats?.length) && (await this.srEnsureDirector(st,cfg))===false)return;
        if(st.writeStop||this.srState!==st||st.plan!==plan)return;
        render();
        for (let k = 0; k < n; k++) {
          if (st.writeStop || this.srState !== st || st.plan !== plan) break;
          if (String(st.written.segments[k]?.prompt || "").trim()&&!(st.storyDirtyBeats||[]).includes(k)) continue;
          if(k>0&&plan.beats[k].link==="extend"&&(!String(st.written.segments[k-1]?.prompt||"").trim()||(st.storyDirtyBeats||[]).includes(k-1))){
            blocked.push(k+1);continue;
          }
          st.report = "LLM: " + (k + 1) + "/" + n;
          status();
          const started = Date.now();
          const timer = setInterval(() => {
            st.report = "LLM: " + (k + 1) + "/" + n + " | " + Math.round((Date.now()-started)/1000) + " s";
            status();
          }, 1000);
          try {
            await this.srWriteOneSafe(k, st, cfg);
          } catch (e) {
            if(st.writeStop)break;
            const detail=String(e.message || e);
            if(!st.firstError)st.firstError=detail;
            const last=st.writerFailures?.[k];
            (st.writerFailures||={})[k]={error:detail,model:String(cfg.api_model||""),cycles:Number(last?.cycles||(last?1:0))+1};
            this.srSaveDraft(st);
            st.report = "Segment " + (k+1) + ": " + detail;
            if (this.srState === st) this.toast?.(st.report, true);
            // A new scene can still be written; dependent continuations wait.
            continue;
          } finally { clearInterval(timer); }
          if (st.allAtOnce) break;
        }
        st.doneCount = st.written.segments.filter(x => String(x?.prompt || "").trim()).length;
        st.used = st.useLlm ? "llm" : "template";
        if(st.firstError||blocked.length){
          st.report=T("\u0413\u043e\u0442\u043e\u0432\u043e: {0}/{1}. \u041e\u0448\u0438\u0431\u043e\u043a: {2}. \u0416\u0434\u0443\u0442 \u043f\u0440\u0435\u0434\u044b\u0434\u0443\u0449\u0438\u0439 \u043e\u0442\u0440\u0435\u0437\u043e\u043a: {3}",st.doneCount,n,Object.keys(st.writerFailures||{}).length,blocked.length)
            +(st.firstError?" | "+st.firstError:"");
        }else st.report = (st.writeStop ? "Stopped: " : "Prompts: ") + st.doneCount + "/" + n;
        st.project = null;
        if(st.reviewAuto===true&&!st.writeStop&&this.srState===st&&st.plan===plan&&st.doneCount===n&&!st.storyDirtyBeats?.length)
          await this.srReview(st,cfg);
      } finally {
        st.writeBusy = false;
        render();
      }
    },

    async srRewrite() {
      const st = this.srState, k = st.shot;
      if (!st.plan || !st.written || st.writeBusy || st.wordBusy || st.audioPreparing) return;
      if(k>0&&st.plan.beats[k]?.link==="extend"&&(st.storyDirtyBeats||[]).includes(k-1)){this.toast(T("Сначала перепишите предыдущий изменённый отрезок"),true);return;}
      st.writeStop=false;
      st.writeBusy = true;
      st.report = "LLM: " + (k+1) + "/" + st.plan.beats.length;
      this.srRender();
      try {
        st.used = await this.srWriteOne(k, st.useLlm);
        st.report = "Segment " + (k+1) + ": OK";
        st.project = null;
        if(st.reviewAuto===true&&!st.writeStop&&st.plan.beats.every(b=>String(st.written.segments[b.index]?.prompt||"").trim()))await this.srReview(st);
      } catch (e) {
        st.report = String(e.message || e);
        this.toast?.(st.report, true);
      } finally {
        st.writeBusy = false;
        if (this.srState === st) this.srRender();
      }
    },

    async srProject(save) {
      const st = this.srState;
      if (st.writeBusy || st.wordBusy || st.audioPreparing || st.projectBusy) return;
      if (!st.plan) { st.report = T("Сначала посчитайте план"); this.srRender(); return; }
      if(this.srInvalidZeroCutPlan(st)||(st.planContext&&st.planContext!==JSON.stringify(this.srPayload()))||
         (st.writerContext&&st.writerContext!==this.srPromptContext(st))){
        st.report=T("\u041f\u0430\u0440\u0430\u043c\u0435\u0442\u0440\u044b \u0441\u0435\u0440\u0438\u0438 \u0438\u0437\u043c\u0435\u043d\u0438\u043b\u0438\u0441\u044c. \u041e\u0431\u043d\u043e\u0432\u0438\u0442\u0435 \u043f\u043b\u0430\u043d \u0438 \u043f\u0440\u043e\u043c\u0442\u044b.");
        this.srRender();return;
      }
      if(st.storyDirtyBeats?.length){st.report=T("Перепишите промпты после изменения зафиксированной цели: ")+st.storyDirtyBeats.map(i=>i+1).join(", ");this.srRender();return;}
      const missing = st.plan.beats.filter(b => !String(st.written?.segments?.[b.index]?.prompt || "").trim());
      if (missing.length) { st.report = "Missing prompts: "+missing.map(b=>b.index+1).join(", "); this.srRender(); return; }
      st.projectBusy = true;
      try {
        st.report = T("Собираю проект…"); this.srRender();
        const written={...(st.written||{})};
        if(st.reviewContext!==this.srReviewKey(st))delete written.review;
        const d = await this.host.call("/h3lab/series/project", { plan: st.plan, written,
          settings: this.p.settings, model_presets:this.p.model_presets || {}, name: (st.idea || "").slice(0, 60) || undefined, save: !!save,
          refs: this.srActiveRefIds(st),
          assets: (this.p.assets || []).filter((a) => st.refIds.includes(a.id)),
          cards: st.cardIds.map((id) => ({ id, w: 1, on: true })), card_snaps: st.cardSnaps,
          song: this.srSong() || undefined });
        st.project = d.project;
        st.report = save ? T("Проект сохранён: {0}", d.saved.id) : T("Проект создан (не сохранён)");
      } catch (e) { st.report = String(e.message || e); }
      st.projectBusy = false;
      if (this.srState === st) this.srRender();
    },
  });
}
