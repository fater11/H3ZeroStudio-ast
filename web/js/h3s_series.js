// Series — one idea plus a running time becomes a chain of connected segments with written prompts.
// The split (frames, overlap, token budget) is computed on the server (/h3lab/series/*); the prompts come
// from the assistant model when it is configured, and from the template writer when it is not.
import { T } from "./h3s_i18n.js";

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
  if (!canvas || !peaks.length) return;
  const paint = () => {
    const rect = canvas.getBoundingClientRect();
    const dpr = globalThis.devicePixelRatio || 1;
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
      const half = amp * mid * 0.9;
      ctx.fillRect(x, mid - half, bw, Math.max(1, half * 2));
    });
    ctx.globalAlpha = 1;
  };
  paint();
  // волна перерисовывается при изменении ширины панели, а не только при первом рендере
  if (typeof ResizeObserver !== "undefined") {
    const ro = new ResizeObserver(() => paint());
    ro.observe(canvas);
  }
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
`;
    document.head.appendChild(s);
  };

  const field = (label, node) => h("label", null, h("span", null, label), node);
  const contains = (list, k) => !!(list || []).find((s) => s && s.index === k);
  const input = (value, oninput, type = "text") => h("input", { type, value: value ?? "", oninput: (e) => oninput(e.target.value) });
  const num = (value, oninput) => input(value, oninput, "number");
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
      this.$.series?.remove();
      const page = h("div", { class: "h3l-sr" });
      this.$.series = page;
      this.root.append(page);
      const [w, hh] = C.resolution(this.p.settings);
      // При переключении вкладок состояние «Серии» не теряется: возвращаемся к тем же словам и плану.
      const kept = this.srSaved && this.srSavedFor === (this.p?.id || "");
      this.srState = kept ? this.srSaved : { idea: "", seconds: 30, width: w, height: hh, beats: 0, overlap: 1, cutEvery: 3, refIds: [],
                       cardIds: [], cardSnaps: {}, songId: "", lyrics: "", vocalLang: "ru",
                       splitMode: "vocal", minPause: 0.35, linkMode: "mixed", words: [], manualBreaks: null,
                       reviewSeam: 1, wordBusy: false,
                       style: "", sound: "", extra: "", useLlm: true, plan: null, written: null, shot: 0,
                       report: "", project: null };
      this.srRender();
      return page;
    },

    /** Закрыть панель, но не выбрасывать состояние: слова, текст и план доживают до возврата на вкладку.
     *  Фоновое распознавание продолжает писать в тот же объект состояния. */
    srClose() {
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
      try { this.srBuild(page); }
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
      const picked = st.refIds.map((id) => refAssets.find((a) => a.id === id)).filter(Boolean);
      const tokens = new Map();
      let pics = 0, vids = 0;
      for (const a of picked) tokens.set(a.id, a.category === "video" ? `<Video ${++vids}>` : `<Picture ${++pics}>`);
      const refChips = h("div", { class: "h3l-pills wrap" }, ...(refAssets.length ? refAssets.map((a) => {
        const on = st.refIds.includes(a.id), label = a.name || a.file;
        return h("div", { class: "h3l-pill" + (on ? " on" : ""), role: "button", tabindex: "0",
          title: label, "aria-pressed": on ? "true" : "false",
          onclick: () => {
            st.refIds = on ? st.refIds.filter((x) => x !== a.id) : [...st.refIds, a.id];
            this.srRender();
          } },
          on ? `${tokens.get(a.id)} · ${label}` : label);
      }) : [h("div", { class: "rep" }, T("В проекте нет изображений или видео — добавьте ассеты"))]));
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
            if (on) { st.cardIds = st.cardIds.filter((x) => x !== c.id); const s = { ...st.cardSnaps }; delete s[c.id]; st.cardSnaps = s; }
            else { st.cardIds = [...st.cardIds, c.id]; st.cardSnaps = { ...st.cardSnaps, [c.id]: C.cardSnap(c) }; }
            this.srRender();
          } }, on ? `★ ${c.name || c.id}` : (c.name || c.id));
      }) : [h("div", { class: "rep" }, T("В библиотеке нет персонажей — создайте их в разделе «Персонажи»"))]));
      // Клип под песню: трек задаёт длительность, текст — что поётся в каждом отрезке.
      const songAssets = (this.p.assets || []).filter((a) => a.category === "audio");
      const songAsset = songAssets.find((a) => a.id === st.songId) || null;
      const songSec = songAsset ? Number(songAsset.duration || 0) : 0;
      const songBlock = [
        h("b", null, T("Клип под песню")),
        h("select", { class: "h3l-sel", onchange: (e) => {
          st.songId = e.target.value; st.plan = null; st.words = []; st.manualBreaks = null;
          this.srRender();
        } },
          h("option", { value: "" }, T("Нет — обычная серия")),
          ...songAssets.map((a) => h("option", { value: a.id, selected: a.id === st.songId },
            T("{0} · {1} с", a.name || a.file, Math.round(Number(a.duration || 0)))))),
        ...(songAsset ? [
          h("div", { class: "rep" }, T("Длительность взята у трека: {0} с. Видео идёт за звуком, липсинк по тексту.", songSec)),
          area(st.lyrics, (v) => { st.lyrics = v; }, "lyrics", { class: "h3l-in", rows: "6",
            placeholder: T("Строки песни, по строке на фразу. Метка [1:05] задаёт время строки, [Припев] — раздел") }),
          field(T("Язык вокала"), h("select", { class: "h3l-sel", onchange: (e) => {
            st.vocalLang = e.target.value; st.words = []; st.manualBreaks = null; st.plan = null;
          } },
            ...[["ru", "Русский"], ["en", "English"], ["th", "ไทย"], ["zh", "中文"], ["ko", "한국어"], ["es", "Español"]]
              .map(([v, t]) => h("option", { value: v, selected: v === st.vocalLang }, t)))),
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
          h("button", { disabled: st.wordBusy, onclick: () => this.srStampLyrics(),
            title: T("Дописать начало каждой строки из распознанных слов: [1:05.20] текст") },
            T("Подставить время в текст")),
          h("button", { disabled: st.wordBusy, onclick: () => this.srAnalyzeWords() },
            st.wordBusy ? T("Анализирую слова…") : (st.lyrics.trim()
              ? T("Найти паузы между словами (CPU)") : T("Получить текст песни и паузы (CPU)"))),
          h("button", { onclick: () => this.openModelDownloads?.() }, T("Загрузить Whisper")),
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
      const plan = st.plan;
      const seamBeats = (plan?.song?.split_mode === "vocal" ? plan.beats.slice(1) : []);
      const wave = this.srWave(this.srSong());   // выбранный трек проекта; null — если песни ещё нет
      const pct = (t) => 100 * Math.max(0, Math.min(1, t / Math.max(0.001, plan.seconds))) + "%";
      // Паузы: настоящие зазоры между словами, а не любой тёмный участок волны
      const pauses = [];
      if (wave && (st.words || []).length && plan?.song) {
        const ws = st.words, minPause = Number(plan.song.min_pause) || 0.35;
        for (let k = 1; k < ws.length; k += 1) {
          const gap = ws[k].start - ws[k - 1].end;
          if (gap >= minPause) pauses.push({ a: ws[k - 1].end, b: ws[k].start, gap });
        }
      }
      const seamReview = seamBeats.length ? h("div", { class: "h3l-sr-seams" },
        h("b", null, T("Стыки песни · проверка и ручная коррекция")),
        h("div", { class: "rep" }, T("Границы привязаны к сетке 17 кадров (≈0,708 с); ")
          + T("жёлтые линии — стыки, синие полоски — распознанные слова.")),
        ...((plan.song?.alignment_weak || []).length ? [h("div", { class: "rep err", title: (plan.song?.alignment_weak || []).join(" / ") },
          T("Строки с ненадёжным выравниванием ({0}): проверьте их стыки вручную.", plan.song?.alignment_weak?.length || 0))] : []),
        h("div", { class: "h3l-sr-wave", title: T("Распознанные слова и границы") },
          drawWave(h("canvas", null), wave, pauses),
          ...pauses.map(p => h("div", { class: "pause", title: T("Пауза {0} с", p.gap.toFixed(2)),
            style: "left:" + pct(p.a) + ";width:" + (100 * (p.b - p.a) / Math.max(0.001, plan.seconds)) + "%" })),
          ...(st.words || []).slice(0, 900).map(w => h("div", { class: "word", title: w.word,
            style: "left:" + pct(w.start) + ";width:" + Math.max(0.1, 100 * (w.end - w.start) / Math.max(0.001, plan.seconds)) + "%" })),
          ...seamBeats.map((b, i) => {
            const line = h("div", { class: "seamline" + (b.seam?.safe ? "" : " unsafe"),
              title: T("Стык {0}: {1} с · потяните, чтобы перенести (шаг 17 кадров)", i + 1,
                       (b.start_frame / 24).toFixed(2)),
              style: "left:" + pct(b.start_frame / 24) });
            // Волна тянет стык: во время движения — свободно, на отпускании — по сетке 17 кадров
            line.onpointerdown = (ev) => {
              ev.preventDefault();
              const box = line.parentElement.getBoundingClientRect();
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
        ...((plan.song?.warnings || []).map(w => h("div", { class: "rep err" }, w))),
        ...seamBeats.map((b, i) => h("div", { class: "seam" },
          h("span", null, T("Стык ") + (i + 1) + " · "),
          h("input", { type: "number", step: "0.708333", min: "0.1", max: String(plan.seconds),
            value: (b.start_frame / 24).toFixed(3),
            onchange: (e) => this.srSetSeam(i, Number(e.target.value)) }),
          h("span", { class: b.seam?.safe ? "ok" : "err" },
            b.seam?.safe ? T(" ✓ вокальная пауза ") : T(" ⚠ проверьте слова ")),
          h("span", null, b.seam?.before ? (" " + b.seam.before + " | " + b.seam.after) : ""),
          h("span", null, b.seam?.safe ? "" : T("(пауза {0} с)", Number(b.seam?.gap || 0).toFixed(2))),
          h("button", { onclick: () => this.srListen(b.start_frame / 24) }, T("▶ 3 с")),
          h("button", { title: T("Убрать этот стык — два отрезка станут одним"), onclick: () => this.srDropSeam(i) }, T("✕ стык")),
          h("button", { onclick: () => this.srSetSeam(i, (b.start_frame - 17) / 24) }, T("−17 кадров")),
          h("button", { onclick: () => this.srSetSeam(i, (b.start_frame + 17) / 24) }, T("+17 кадров")))))
        : null;
      const ideaCol = h("div", { class: "h3l-sr-col" },
        ...songBlock,
        h("b", null, T("Идея")),
        area(st.idea, (v) => { st.idea = v; }, "idea"),
        field(T("Длительность, с"), num(st.seconds, (v) => { st.seconds = Number(v) || 30; })),
        field(T("Ширина"), num(st.width, (v) => { st.width = Number(v) || 1344; })),
        field(T("Высота"), num(st.height, (v) => { st.height = Number(v) || 768; })),
        field(T("Отрезков (0 — авто)"), num(st.beats, (v) => { st.beats = Number(v) || 0; })),
        field(T("Перекрытие, блоков"), num(st.overlap, (v) => { st.overlap = Number(v) || 0; })),
        field(T("Новая сцена каждые N отрезков"), num(st.cutEvery, (v) => { st.cutEvery = Number(v) || 0; })),
        h("div", { class: "rep" }, T("Отрезок длиннее 13 с не планируется: время генерации почти не зависит от длины отрезка, поэтому 2×10 с выходят быстрее и ровнее, чем 1×20 с.")),
        h("div", { class: "rep" }, T("Цепочка продолжений копит материал и постепенно пережаривает картинку. Каждый N-й отрезок начинается с новой сцены: без перекрытия, со сменой плана — накопление сбрасывается. 0 — тянуть одну сцену.")),
        h("b", null, T("Референсы")),
        refChips,
        h("div", { class: "rep" }, st.refIds.length ? T("Выбрано: {0}", st.refIds.length) : T("Без референсов")),
        h("div", { class: "rep" }, T("Метки <Picture N> / <Video N> идут и в промты, и во все отрезки серии. Референсы берутся из ассетов текущего проекта.")),
        h("b", null, T("Персонажи")),
        cardChips,
        h("div", { class: "rep" }, st.cardIds.length ? T("Выбрано: {0}", st.cardIds.length) : T("Без персонажей")),
        h("div", { class: "rep" }, T("Карточки идут после референсов и попадают во все отрезки: описание внешности и голоса берётся из библиотеки.")),
        field(T("Стиль"), input(st.style, (v) => { st.style = v; })),
        field(T("Звук сцены"), input(st.sound, (v) => { st.sound = v; })),
        field(T("Дополнительно"), input(st.extra, (v) => { st.extra = v; })),
        field(T("Писать промты моделью"), h("input", { type: "checkbox", checked: st.useLlm, onchange: (e) => { st.useLlm = e.target.checked; } })),
        h("div", null,
          h("button", { class: "pri", onclick: () => this.srPlan() }, T("План отрезков")),
          h("button", { onclick: () => this.srWrite() }, T("Написать промты"))),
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
            onclick: () => this.srSplitBeat(i) }, T("＋ стык")))));
      });
      const seg = st.written ? st.written.segments[st.shot] : null;
      const promptCol = h("div", { class: "h3l-sr-col wide" },
        h("b", null, T("Отрезки и промты")),
        st.report ? (() => {
          const el = h("div", { class: "rep err", style: "margin:4px 0" }, st.report);
          st._status2 = el;
          return el;
        })() : null,
        ...(seamReview ? [seamReview] : []),
        plan ? h("table", null, h("thead", null, h("tr", null, h("th", null, "#"), h("th", null, T("Роль")),
          h("th", null, T("Секунды")), h("th", null, T("Кадры")), h("th", null, T("Перекрытие")),
          h("th", null, T("Токены")), h("th", null, T("План кадра")), h("th", null, T("Строк")),
          h("th", null, T("Связь")), h("th", null, T("Сегменты")))), h("tbody", null, ...rows))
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
          h("button", { onclick: () => this.srRewrite() }, T("Написать заново")))
          : h("span", null, ""));

      body.append(ideaCol, promptCol);
      page.replaceChildren(head, body);        // старая панель живёт до последней строки новой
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
               lyrics: st.lyrics || "", lang: st.vocalLang || "ru" };
    },

    // Метки серии: <Picture n> для картинок-референсов, затем <Video n> для видео,
    // дальше карточки персонажей — их изображения продолжают нумерацию картинок.
    srNotes() {
      const st = this.srState, assets = (this.p.assets || []).filter((a) => st.refIds.includes(a.id));
      const imgs = assets.filter(isImg), vidsA = assets.filter((a) => a.category === "video");
      const audsA = assets.filter((a) => a.category === "audio");
      let pics = imgs.length, vids = vidsA.length;
      const out = [...imgs.map((a, i) => `<Picture ${i + 1}> — ${a.name || a.file}`),
                   ...vidsA.map((a, i) => `<Video ${i + 1}> — ${a.name || a.file}`),
                   ...audsA.map((a, i) => `<Audio ${i + 1}> — ${a.name || a.file}`)];
      for (const id of st.cardIds) {
        const sn = st.cardSnaps[id] || {}, name = sn.name || id;
        const token = sn.vkind === "video" ? `<Video ${++vids}>` : `<Picture ${++pics}>`;
        const look = String(sn.appearance || "").trim();
        out.push(`${token} — ${name}${look ? ": " + look.slice(0, 400) : ""}`);
      }
      return out;
    },

    srPayload() {
      const st = this.srState;
      const song = this.srSong();
      return { idea: st.idea, seconds: song ? song.seconds : st.seconds, width: st.width, height: st.height,
               beats: st.beats || undefined, overlap_blocks: st.overlap, cut_every: st.cutEvery,
               refs: st.refIds, cards: st.cardIds,
               ref_images: (this.p.assets || []).filter((a) => st.refIds.includes(a.id) && isImg(a)).length
                           + st.cardIds.length,
               ...(song ? { song, split_mode: st.splitMode, min_pause: st.minPause,
                              link_mode: st.linkMode, word_timestamps: st.words,
                              manual_breaks: st.manualBreaks } : {}) };
    },

    /** Пики волны трека: один запрос на трек, дальше из кэша состояния. */
    srWave(song) {
      const st = this.srState;
      if (!song || !song.asset || !song.file) return null;
      const key = [song.file, song.subfolder || "", song.type || ""].join("|");
      if (st.waveKey === key) return st.wave || null;
      if (st.waveBusy === key) return null;
      st.waveBusy = key;
      this.host.call("/h3lab/series/wave", { song, buckets: 900 }).then((d) => {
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
      st.report = T("Whisper анализирует вокал (CPU int8); видеокарта не используется.");
      this.srRender();
      const apply = (result) => {
        st.words = result.words || [];
        if (!st.lyrics.trim() && result.lyrics) {
          st.lyrics = result.lyrics;
          st.report = T("Текст песни заполнен распознанным черновиком. Проверьте ошибки и нажмите «План отрезков».");
        } else {
          st.report = st.words.length ? T("Метки слов готовы. Введённый текст сохранён.")
            : T("Whisper не нашёл слов. Попробуйте более чистую вокальную дорожку.");
        }
        st.manualBreaks = null;
        st.plan = null;
      };
      try {
        const started = await this.host.call("/h3lab/series/words", { song, language: st.vocalLang });
        if (started && started.model) {                 // какая именно модель и на чём считается
          st.wordModel = started.model + " · " + (started.device === "cuda" ? T("GPU") : T("CPU"));
          st.report = T("Модель: {0}", st.wordModel);
          this.srRender();
        }
        if (!started || !started.job_id) { apply(started || {}); return; }   // старый сервер отвечает сразу
        for (let i = 0; i < 400; i += 1) {                                   // ~13 минут ожидания
          await new Promise((r) => setTimeout(r, 2000));
          const s = await this.host.get("/h3lab/series/words/state", { id: started.job_id });
          if (s.status === "done") { apply(s); return; }
          if (s.status === "error") throw new Error(s.error || T("Whisper: ошибка распознавания"));
          if (s.status === "unknown") throw new Error(T("Задание не найдено — нажмите кнопку ещё раз"));
          st.wordProgress = Number(s.progress || 0);
          const el = Math.round((Date.now() - t0) / 1000);
          const eta = st.wordProgress > 0.02 ? Math.max(1, Math.round(el * (1 - st.wordProgress) / st.wordProgress)) : null;
          st.wordModel = [s.model, s.device === "cuda" ? T("GPU") : (s.device ? T("CPU") : "")]
            .filter(Boolean).join(" · ");
          st.report = T("Whisper: {0}% · прошло {1} с{2}", Math.round(st.wordProgress * 100), el,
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
          { lyrics: st.lyrics, seconds: Number(st.seconds) || 0, words: st.words });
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

    async srPlan() {
      const st = this.srState;
      try {
        st.report = T("Считаю план…"); this.srRender();
        st.plan = await this.host.call("/h3lab/series/plan", this.srPayload());
        st.written = null; st.shot = Math.min(st.shot, st.plan.beats.length - 1);
        st.report = st.plan.over_budget.length ? T("Есть отрезки сверх бюджета: {0}", st.plan.over_budget.join(", ")) : "";
      } catch (e) { st.report = String(e.message || e); this.toast?.(st.report, true); }
      this.srRender();
    },

    // One segment per request: a long series never depends on one long answer, and a model that stalls
    // costs a single segment (that one falls back to the template writer) instead of the whole series.
    async srWriteOne(k, useLlm) {
      const st = this.srState, cfg = (this.p.assistant || {}).cfg || {};
      // один отрезок — это короткий ответ: не просим у модели 32k, иначе ответ не успевает дойти,
      // а стрим обрывается (так и появилось «Fetch timeout» на серии из девяти отрезков)
      // полный промт отрезка — это шесть секций на несколько тысяч знаков: на 6000 токенов thinking-модель
      // упиралась в потолок и отдавала обрезанный ответ, который не разбирался как JSON
      const cap = Math.max(4000, Math.min(32000, Number(cfg.max_tokens) || 16000));
      const refNotes = this.srNotes();
      const previous = k > 0 && st.plan.beats[k]?.link === "extend"
        ? (st.written?.segments?.[k - 1]?.prompt || "") : "";
      const body = { plan: st.plan, idea: st.idea, style: st.style, sound: st.sound, extra: st.extra,
                     previous_prompt: previous,
                     only: k, use_llm: useLlm !== false, allow_fallback: false,
                     refs: st.refIds, ref_notes: refNotes,
                     song: this.srSong() || undefined,
                     api_base: cfg.api_base, api_key: cfg.api_key, api_model: cfg.api_model,
                     temperature: cfg.temperature, max_tokens: cap,
                     stream_timeout: cfg.stream_timeout };
      const d = await this.host.call("/h3lab/series/write", body);
      const segs = (d.written && d.written.segments) || [];
      if (!segs.length) throw new Error(T("Отрезок {0} пришёл без промта", k + 1));
      if (segs.length > 1) {                 // an older server still writes the whole series in one answer
        for (const one of segs) if (one && one.index !== undefined) st.written.segments[one.index] = one;
        st.allAtOnce = true;
      }
      const seg = segs.find((s) => s && s.index === k) || segs[0];
      st.written.segments[k] = seg;
      st.written.title = st.written.title || d.written.title || "";
      st.written.logline = st.written.logline || d.written.logline || "";
      return d.used;
    },

    /** Один отрезок: модель, один повтор, затем шаблон. Возвращает true, если промт написан моделью. */
    async srWriteOneSafe(k) {
      const st = this.srState;
      try {
        if (await this.srWriteOne(k, st.useLlm) === "llm") { st.doneCount = (st.doneCount || 0) + 1; return true; }
      } catch (e) {
        if (!st.firstError) st.firstError = String(e.message || e);
        if (st.useLlm) {
          st.report = T("Повтор отрезка {0}…", k + 1); this.srStatus();
          await new Promise((r) => setTimeout(r, 4000));
          try {
            if (await this.srWriteOne(k, true) === "llm") { st.doneCount = (st.doneCount || 0) + 1; return true; }
          } catch (_e2) { /* шаблон ниже */ }
        }
      }
      try { await this.srWriteOne(k, false); } catch (_e) { /* план остаётся, промт пустой */ }
      return false;
    },

    async srWrite() {
      const st = this.srState;
      if (!st.plan) await this.srPlan();
      if (!st.plan) return;
      const n = st.plan.beats.length;
      st.written = { segments: [], title: "", logline: "" };
      st.firstError = ""; st.used = ""; st.doneCount = 0;
      let fromModel = 0;
      st.allAtOnce = false;
      // По одному: параллельные запросы к OmniRoute отваливаются мгновенно (проверено: 3 сразу → ответ
      // за 0.5 с вместо 20 с, то есть откат в шаблон и повторы). Последовательный ход работает стабильно.
      const done = new Array(n).fill(false);
      const ready = (k) => k === 0 || st.plan.beats[k]?.link !== "extend" || done[k - 1];
      const workers = 1;
      let next = 0, running = 0, finished = 0;
      await new Promise((resolve) => {
        const pump = () => {
          while (running < workers && next < n && ready(next)) {
            const k = next++;
            running += 1;
            st.report = T("Пишу промты… {0} из {1} готово, {2} в работе", finished, n, running);
            this.srStatus();
            this.srWriteOneSafe(k).then((byModel) => {
              if (byModel) fromModel += 1;
            }).catch(() => {}).finally(() => {
              done[k] = true; running -= 1; finished += 1;
              st.report = T("Пишу промты… {0} из {1} готово, {2} в работе", finished, n, running);
              this.srStatus();
              pump();
            });
          }
          if (finished >= n) resolve();
        };
        pump();
      });
      st.used = fromModel ? "llm" : "template";
      st.report = fromModel === n ? T("Промты написаны моделью")
        : T("Промты: модель {0} из {1}, остальные — шаблон", fromModel, n)
          + (st.firstError ? ` · ${st.firstError}` : "");
      st.project = null;
      this.srRender();
    },

    async srRewrite() {
      const st = this.srState, k = st.shot;
      if (!st.plan || !st.written) return;
      st.report = T("Пишу промты… {0}/{1}", k + 1, st.plan.beats.length); this.srRender();
      try {
        st.used = await this.srWriteOne(k, st.useLlm) === "llm" ? "llm" : "template";
        st.report = st.used === "llm" ? T("Отрезок {0} переписан моделью", k + 1) : T("Отрезок {0} собран шаблоном", k + 1);
      } catch (e) {
        try { await this.srWriteOne(k, false); st.report = T("Отрезок {0} собран шаблоном", k + 1); }
        catch (e2) { st.report = String(e2.message || e2); }
      }
      this.srRender();
    },

    async srProject(save) {
      const st = this.srState;
      if (!st.plan) { st.report = T("Сначала посчитайте план"); this.srRender(); return; }
      try {
        st.report = T("Собираю проект…"); this.srRender();
        const d = await this.host.call("/h3lab/series/project", { plan: st.plan, written: st.written || {},
          settings: this.p.settings, name: (st.idea || "").slice(0, 60) || undefined, save: !!save,
          refs: st.refIds,
          assets: (this.p.assets || []).filter((a) => st.refIds.includes(a.id)),
          cards: st.cardIds.map((id) => ({ id, w: 1, on: true })), card_snaps: st.cardSnaps,
          song: this.srSong() || undefined });
        st.project = d.project;
        st.report = save ? T("Проект сохранён: {0}", d.saved.id) : T("Проект создан (не сохранён)");
      } catch (e) { st.report = String(e.message || e); }
      this.srRender();
    },
  });
}
