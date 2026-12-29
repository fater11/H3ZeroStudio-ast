import { T, tServer } from "./h3s_i18n.js";
import { bibleContext } from "./h3s_memory.js";
import { CONN_KEYS, describe as describeConn, forced as forcedConn, forget as forgetConn, recall as recallConn,
         remember as rememberConn, setForced as setForcedConn, stored as storedConn } from "./h3s_assist_conn.js";
import { PORTABLE_H3, PROMPT_STYLES } from "./h3s_prompt_library.js";

const COMMON_RULES = `You are a senior MiniMax H3 prompt engineer, following the official MiniMax H3 prompt-writing guides. H3 generates 4–15 second video and 32 kHz stereo sound in one pass at 24 fps. Communicate with the user in Russian, but write the finished H3 prompt in English. Keep dialogue, lyrics, and visible scene text verbatim in their original language. Match the exact duration of the current segment from the context. Describe observable physical actions, expressions, object state changes, composition, lighting, camera, and synchronous sound; avoid plot summaries and abstract visual adjectives. Do not invent dialogue, references, or details absent from the input. When enough information is available, immediately provide the complete prompt in one code block without comments inside. Use only reference labels supplied by the context and keep each label's meaning unchanged throughout the output.`;
const BASE_RULES = `Use integrated_multimodal_description, overall_soundscape, and non_diegetic_music strictly in that order. Start integrated_multimodal_description with [Shot 1] and its overall style and initial composition; [Shot 1] has no timestamp. Later shots use sequential [Shot N] At MM:SS.mmm with strictly increasing cut times within the duration. Use a cut only to introduce new information; otherwise prefer camera motion. Write camera motion naturally inside the shot using official vocabulary: Zoom In/Out, Push In/Pull Out, Pan Left/Right, Truck Left/Right, Tilt Up/Down, Pedestal Up/Down, Arc Shot, Tracking Shot, Static Shot, Shake Slightly/Strongly, POV, Roll Clockwise/Counterclockwise. Add with small/large amplitude and at slow/fast speed only when meaningful; use one primary movement per shot.
Give speaking, singing, and off-screen voices stable (S1), (S2) IDs in target-video vocal-event order; joint speech uses (S1,S2). Establish vocal identity outside <d>. Inside <d>, put only [Language] and the exact spoken content: <d>[Language] ...</d>. Never put performance instructions inside <d>. Voiceover uses the exact phrase says in an off-screen voiceover, immediately followed after its <d> block by a statement that the corresponding visible character's lips remain completely closed. Use <scenetrans> in both connected parts and state that audio continues across the cut when speech or singing crosses a cut. Use <cutoff> for speech truncated by the ending. Put actual visible text in English double quotation marks without translating it.
overall_soundscape is one paragraph of 1–4 English sentences covering ambience, physical action sounds, and non-verbal human sounds across the video; do not repeat dialogue, singing, or diegetic music. Use N/A only for explicitly requested complete silence. non_diegetic_music is 1–3 English sentences about instrumentation, tempo, rhythm, and dynamics audible only to the audience; avoid abstract emotional-function descriptions. Put character-audible music in the multimodal description instead. Write N/A when no non-diegetic music is requested.`;
const REF_RULES = `Ref2VA output has exactly six sections in this order: subject_definitions, summary, retention_analysis, detailed_description, overall_soundscape, non_diegetic_music. In subject_definitions, give each tracked item its own line. <Subject N> denotes reusable visible content such as a person, object, environment, clothing, action, or style, and cites its source assets. A standalone <Picture N> is only a concrete first/key/last/edited frame or composition/storyboard anchor; an image used only to define a subject is cited inside that subject definition. <Video N> denotes an editing source, continuation source, or whole-video temporal structure, not a replacement for subject labels. <Audio N> denotes a copied or referenced signal. Picture, video, and audio labels are numbered independently.
Start summary with one bracketed prefix chosen from keyframe completion, reference generation, video editing, video continuation, audio reuse, audio reference; combine only actual roles with +. Do not infer video editing or continuation merely because video is attached. In retention_analysis, use one line per defined label. Visual markers: fully_preserved, partially_preserved, attribute_transfer, weak_reference. Audio markers: fully_copy, partially_copy, reference, weak_reference. Do not assign speaker IDs in retention_analysis.
For a voice reference, use the explicit definition <Audio N> is the voice-timbre reference for <Subject N> (Sx). The (Sx) comes from actual target-video vocal-event order and is never independently assigned or renumbered from the audio attachment order. detailed_description follows the shared shot, camera, dialogue, sound, and timing rules, but establishes visual style in 1–2 English sentences before [Shot 1]. Describe each shot's composition, subject appearance and position, environment and lighting, actions and state changes, camera, current sound, and exactly where each reference takes effect. For ordinary generation aim for approximately 350–500 English words without artificially stretching dialogue-dense scenes.`;

/** Official H3 preset rules adapted for the prompt editor's single-click rewrite.
 * Keep the original format and all user decisions even when a preset normally generates a new prompt. */
export function astImproveSystem(mode = "ref2va", field = "seg") {
  const isFragment = ["negative", "phrase", "global"].includes(field);
  const base = isFragment
    ? COMMON_RULES
    : (BUILTINS.find((p) => p.id === mode) || BUILTINS.find((p) => p.id === "ref2va")).cfg.sys;
  return `${base}

You are IMPROVING an existing MiniMax H3 prompt, not inventing a different scene. Return ONLY the rewritten prompt text, with no explanations, markdown fences, greetings, or questions.
Keep the original creative intent, visual identities, casting, action sequence, camera constraints, target duration, and user-specified music/silence. Improve clarity, physical actions and motion continuity, concrete visuals, camera, lighting, and synchronized sound only where useful. Never invent extra speech, shots, characters, music, or assets.
Preserve every reference label (<Picture N>, <Video N>, <Audio N>, <Subject N>), its exact number and its role. Never introduce labels not in the original/reference list.
Preserve EVERY dialogue/lyric block <d>[Language] ...</d> byte-for-byte; no translation, spelling fixes, or rewritten words. Preserve exact visible text in quotation marks.
If the input already has H3 section headings, preserve its section choice and ordering, all frame-alignment instructions, existing timestamps, and the number of shots. If it is plain prose, improve plain prose without imposing a new H3 schema. Short inputs should stay concise; do not inflate them with boilerplate.
${isFragment ? "This field is a standalone " + field + " fragment. Keep it a standalone fragment. For a negative prompt, retain negative/prohibitive wording; do not convert it into positive instructions." : "Apply the above official H3 rules only where compatible with the current prompt and existing format."}`;
}

const BUILTINS = [
  { id: "chat", icon: "", name: T("Свободный чат"), desc: T("Идеи, разбор сцены и ответы без обязательного шаблона."), suggestions: [T("Помоги придумать сцену для текущего отрезка"), T("Разбери мой промпт и предложи улучшения"), T("Как лучше использовать референсы в этой сцене?")], cfg: { mode: "chat", temperature: 0.7, top_p: 0.9, max_tokens: 1800, sys: `You are an assistant in the H3ZeroStudio video studio. Respond in Russian, clearly and concisely. Help conceive and improve MiniMax H3 scenes using the current segment context and the official H3 distinction between T2VA, keyframe I2VA/FL2VA/L2VA, and six-section Ref2VA workflows. Do not format the response as a finished prompt when the user asks for advice or discussion. If the user requests a finished prompt, ask which mode to use or select one based on the references and task.` } },
  { id: "t2va", icon: "", name: T("Текст → видео"), desc: T("Полная сцена из текстового описания без референсов."), suggestions: [T("Напиши промпт: утреннее кафе, бариста готовит кофе, мягкий свет"), T("Придумай динамичную сцену в киберпанк-городе"), T("Сделай спокойный природный кадр без музыки")], cfg: { mode: "t2va", temperature: 0.65, top_p: 0.9, max_tokens: 3000, sys: `${COMMON_RULES}\n\n${BASE_RULES}\n\nT2VA mode. Build the complete audiovisual timeline from text without an image-alignment instruction. Begin directly with integrated_multimodal_description; do not add subject_definitions or retention_analysis.` } },
  { id: "ref2va", icon: "", name: T("По референсам"), desc: T("Новая сцена с людьми, объектами и локациями из изображений."), suggestions: [T("Напиши промпт по референсам: герой идёт по ночной улице"), T("Сохрани внешность персонажа и добавь спокойное движение камеры"), T("Собери сцену из текущих изображений с естественным звуком")], cfg: { mode: "ref2va", temperature: 0.55, top_p: 0.9, max_tokens: 4200, sys: `${COMMON_RULES}\n\n${BASE_RULES}\n\n${REF_RULES}\n\nRef2VA full-reference generation mode. Usually use [reference generation], adding keyframe completion, video editing, video continuation, audio reuse, or audio reference only when the actual input roles require them. Retain distinctive identity and appearance details from every supplied visual reference.` } },
  { id: "i2va", icon: "", name: T("Первый кадр"), desc: T("Оживление изображения с развитием действия вперёд."), suggestions: [T("Оживи первый кадр: лёгкий ветер и естественная мимика"), T("Начни с текущего изображения и плавно приблизь камеру"), T("Развивай сцену из первого кадра без смены локации")], cfg: { mode: "i2va", temperature: 0.5, top_p: 0.9, max_tokens: 3200, sys: `${COMMON_RULES}\n\n${BASE_RULES}\n\nI2VA mode. The first line must always be exactly: For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced. Follow it with one blank line before the three core fields. Establish the source image's style, subjects, composition, and scene anchors, then use first-frame anchor → action onset → continuous development → result or reaction. Preserve character identity, clothing, colors, key objects, and spatial relationships.` } },
  { id: "fl2va", icon: "", name: T("Первый + последний"), desc: T("Непрерывный переход между двумя ключевыми кадрами."), suggestions: [T("Соедини первый и последний кадр одним плавным действием"), T("Опиши переход между кадрами без дополнительных монтажных склеек"), T("Сделай непрерывное движение камеры между двумя изображениями")], cfg: { mode: "fl2va", temperature: 0.45, top_p: 0.9, max_tokens: 3200, sys: `${COMMON_RULES}\n\n${BASE_RULES}\n\nFL2VA mode. The first line must be: How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot N) aligns with the S.SS-second mark of the target video. Replace N with the actual final shot index and S.SS with the exact duration to two decimal places. Follow it with one blank line before the three core fields. Prefer one continuous shot unless multiple shots are explicitly requested. Describe first-frame state → observable intermediate changes → progressively narrowing differences → last-frame state; the final shot must land exactly on Picture 2 at the end.` } },
  { id: "l2va", icon: "", name: T("Последний кадр"), desc: T("Сцена, которая логично приходит к заданному финалу."), suggestions: [T("Построй действие так, чтобы закончить текущим последним кадром"), T("Придумай плавный подход камеры к финальному изображению"), T("Сделай сцену с точной остановкой на последнем кадре")], cfg: { mode: "l2va", temperature: 0.5, top_p: 0.9, max_tokens: 3200, sys: `${COMMON_RULES}\n\n${BASE_RULES}\n\nL2VA mode. The first line must be: How the reference pictures align with the target video — <Picture 1> (from [Shot N]) aligns with the S.SS-second mark of the target video. Replace N with the actual final shot index and S.SS with the exact duration to two decimal places. Follow it with one blank line before the three core fields. Picture 1 belongs only to the final shot, not inherently Shot 1. Construct plausible preceding state → explicit action and transition path → gradual convergence in the final shot → exact last-frame landing on composition, pose, lighting, and object positions.` } },
  { id: "lipsync", icon: "", name: T("Липсинк и диалог"), desc: T("Речь, мимика и голосовые референсы с точными репликами."), suggestions: [T("Напиши сцену с липсинком: герой спокойно представляется зрителю"), T("Используй аудио-референс как тембр голоса персонажа"), T("Сделай короткий диалог двух персонажей с естественной мимикой")], cfg: { mode: "lipsync", temperature: 0.4, top_p: 0.85, max_tokens: 4200, sys: `${COMMON_RULES}\n\n${BASE_RULES}\n\n${REF_RULES}\n\nLipsync and dialogue mode uses the official Ref2VA structure, not a separate H3 checkpoint. Choose summary task types from the actual task, typically reference generation or video editing plus audio reference for voice timbre, or audio reuse only when the source signal itself is copied. Preserve every line verbatim inside <d>[Language] ...</d>. Describe observable articulation, pauses, breathing, gaze, eyebrows, and head movements in temporal alignment with speech. Do not promise exact lipsync in prose; define the physical sequence instead. Fit speech naturally into the segment duration; silence and pauses take time too.` } },
];
for (const preset of BUILTINS) preset.cfg.max_tokens = 32768;

const MODE_NAMES = { chat: T("Свободный чат"), t2va: T("Текст → видео"), ref2va: T("По референсам"), i2va: T("Первый кадр"), fl2va: T("Первый + последний"), l2va: T("Последний кадр"), lipsync: T("Липсинк и диалог") };

const ASSIST_CSS = `
/* Native H3 assistant — theme vars only; no hover reflow */
.h3l-ast-panel,.h3l-ast-panel *{box-sizing:border-box}
.h3l-panel > .h3l-ph:has(.h3l-ast-titlerow),.h3l-panel > .h3l-ph:has(.h3l-ast-status),
.h3l-ast-panel > .h3l-ph:has(.h3l-ast-titlerow),.h3l-ast-panel > .h3l-ph:has(.h3l-ast-status){min-width:0;max-width:100%;overflow:hidden;padding:0 0 2px;gap:6px;box-sizing:border-box;flex:0 0 auto}
.h3l-panel > .h3l-ph:has(.h3l-ast-titlerow) h3,.h3l-panel > .h3l-ph:has(.h3l-ast-status) h3,
.h3l-ast-panel > .h3l-ph:has(.h3l-ast-titlerow) h3,.h3l-ast-panel > .h3l-ph:has(.h3l-ast-status) h3{flex:1 1 auto;min-width:3.5em;height:28px;line-height:28px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;display:flex;align-items:center}

.h3l-ast-panel{position:relative;display:flex;flex-direction:column;gap:8px;min-width:0;min-height:0;flex:1 1 auto;width:100%;max-width:100%;height:auto;overflow:hidden;padding:10px 12px 8px;background:transparent;font-size:12.5px;font-weight:400;box-sizing:border-box}
.h3l-panel > .h3l-ast-panel{flex:1 1 auto;min-height:0;min-width:0;overflow:hidden;height:auto}
.h3l-panel:has(> .h3l-ast-panel){display:flex;flex-direction:column;min-height:0;overflow:hidden}
/* Title + mode + dialog are flex:none header rows — never shrink/scroll/overlap */
.h3l-ast-panel > .h3l-ph,
.h3l-ast-panel > .h3l-ast-moderow,
.h3l-ast-panel > .h3l-ast-histrow,
.h3l-ast-panel > .h3l-ast-compose,
.h3l-ast-panel > .h3l-settabs{flex:0 0 auto;flex-shrink:0;min-height:0;position:relative;z-index:1}
.h3l-panel .h3l-ast-panel .h3l-scroll,.h3l-ast-panel .h3l-scroll{flex:1 1 auto;min-height:0;min-width:0;width:100%;max-width:100%;overflow-x:hidden;overflow-y:auto;display:flex;flex-direction:column;gap:8px;padding:0;margin:0;border:none;background:transparent;box-shadow:none}
.h3l-ast-panel > .h3l-ph{display:flex;align-items:center;gap:8px;padding:0 0 2px;margin:0;min-width:0;width:100%;max-width:100%;overflow:hidden;min-height:28px}
.h3l-ast-panel > .h3l-ph h3{margin:0;flex:1 1 auto;min-width:3.5em;height:28px;line-height:28px;font-size:14px;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;display:flex;align-items:center}
.h3l-ast-titlerow{display:flex;align-items:center;gap:6px;flex:0 0 auto;flex-shrink:0;min-width:0;max-width:none;height:28px}
.h3l-ast-titlerow .h3l-btn.sm.icon,.h3l-ast-titlerow .h3l-ast-gear{flex:none;width:28px;min-width:28px;max-width:28px;height:28px;min-height:28px;max-height:28px;padding:0;margin:0;box-sizing:border-box;display:inline-flex;align-items:center;justify-content:center}
.h3l-ast-titlerow .h3l-btn.sm.icon svg,.h3l-ast-titlerow .h3l-ast-gear svg{width:14px;height:14px;display:block;flex:none}
.h3l-ast-moderow,.h3l-ast-histrow{border:none;box-shadow:none;background:transparent;overflow:hidden}
.h3l-ast-moderow{display:flex;align-items:center;gap:8px;min-width:0;width:100%;flex:0 0 auto}
.h3l-ast-moderow .h3l-lbl{flex:none;margin:0;color:var(--mut);font-size:11.5px;font-weight:600}
.h3l-ast-mode{flex:1;min-width:0;max-width:100%;font-size:12.5px}
.h3l-ast-histrow .h3l-lbl{flex:none;margin:0;color:var(--mut);font-size:11.5px;font-weight:600}
.h3l-ast-status{appearance:none;-webkit-appearance:none;display:inline-flex;align-items:center;gap:6px;height:28px;min-height:28px;max-height:28px;min-width:4.5em;max-width:11.5em;padding:0 8px;border:1px solid var(--line);border-radius:8px;background:var(--field);color:var(--mut);font:inherit;font-size:11px;font-weight:500;line-height:1;cursor:pointer;margin:0;overflow:hidden;flex:0 1 auto;box-sizing:border-box;vertical-align:middle}
.h3l-ast-status > span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;flex:1 1 auto;line-height:1}
.h3l-ast-status.ok{color:var(--ok);border-color:color-mix(in srgb,var(--ok) 35%,transparent)}
.h3l-ast-status.err{color:var(--err);border-color:color-mix(in srgb,var(--err) 35%,transparent)}
.h3l-ast-status.busy .h3l-ast-dot{background:var(--a2);animation:h3lAstPulse 1s infinite alternate}
.h3l-ast-dot{width:7px;height:7px;border-radius:50%;background:var(--mut);flex:none}
.h3l-ast-status.ok .h3l-ast-dot{background:var(--ok)}
.h3l-ast-status.err .h3l-ast-dot{background:var(--err)}
@keyframes h3lAstPulse{from{opacity:.45}to{opacity:1}}
.h3l-ast-histrow{display:flex;gap:5px;align-items:center;flex-wrap:nowrap;min-width:0;width:100%;max-width:100%;flex:0 0 auto}
.h3l-ast-histrow .h3l-sel{flex:1 1 auto;min-width:0;max-width:100%;height:28px;overflow:hidden}
.h3l-ast-histrow .h3l-sel .h3l-dd-lab{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.h3l-ast-histacts{display:flex;flex-wrap:nowrap;gap:3px;align-items:center;flex:0 0 auto;min-width:0}
.h3l-ast-histacts .h3l-btn.icon{width:28px;min-width:28px;height:28px;padding:0}
.h3l-ast-histrow .h3l-btn{flex:none;height:28px;font-weight:500}
.h3l-ast-main,.h3l-root .h3l-ast-main{display:flex;flex-direction:column;min-height:0;min-width:0;flex:1;margin:0;padding:0;border:none;background:transparent;box-shadow:none}
.h3l-ast-log{flex:1;min-height:0;min-width:0;overflow:auto;display:flex;flex-direction:column;gap:8px;padding:2px 0;margin:0;border:none;background:transparent;box-shadow:none}
.h3l-ast-log:has(.h3l-ast-empty){justify-content:stretch}
.h3l-ast-msg{min-width:0;width:100%;padding:10px;font-size:12.5px}
.h3l-ast-msg .h3l-card-h h4{font-size:12px;font-weight:650}
.h3l-ast-msg.user{border-color:color-mix(in srgb,var(--a1) 28%,transparent);background:color-mix(in srgb,var(--a1) 8%,var(--panel))}
.h3l-root .h3l-ast-bubble,.h3l-root .h3l-ast-bubble *,.h3l-root .h3l-ast-reasonbody,.h3l-root .h3l-ast-reasonbody *{user-select:text!important;-webkit-user-select:text!important}
.h3l-ast-bubble{white-space:normal;word-break:break-word;overflow-wrap:anywhere;font-size:12.5px;font-weight:400;line-height:1.5;min-width:0;background:transparent;border:none;padding:0;margin:0;box-shadow:none}
.h3l-ast-msg .h3l-row{gap:5px;flex-wrap:wrap;margin-top:6px}
.h3l-ast-msg .h3l-btn{font-weight:500}
.h3l-ast-empty{flex:1;min-height:0;min-width:0;display:flex;align-items:center;justify-content:center;padding:12px 16px;pointer-events:none}
.h3l-ast-emptyblurb{max-width:280px;margin:0;text-align:center;font-size:12px;font-weight:400;line-height:1.5;color:var(--mut);white-space:pre-line}
/* Composer card: textarea full width, toolbar below, never clipped */
.h3l-ast-compose{flex:0 0 auto;flex-shrink:0;position:relative;z-index:2;display:flex;flex-direction:column;gap:6px;padding:8px;margin:0;min-width:0;width:100%;max-width:100%;box-sizing:border-box;border:1px solid var(--line);border-radius:12px;background:var(--panel2);overflow:hidden}
.h3l-ast-compose textarea.h3l-ast-input,.h3l-ast-compose .h3l-ast-input{display:block;width:100%;max-width:100%;min-width:0;min-height:44px;max-height:140px;resize:none;overflow-y:auto;font-size:12.5px;font-weight:400;line-height:1.45;box-sizing:border-box;margin:0;flex:0 0 auto}
.h3l-ast-toolbar{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px;align-items:center;min-width:0;width:100%}
.h3l-ast-toolbar .h3l-ast-tools{display:flex;flex-wrap:nowrap;align-items:center;gap:5px;min-width:0;max-width:100%;overflow-x:auto;scrollbar-width:thin}
.h3l-ast-toolbar .h3l-ast-send{flex:none;grid-column:2;grid-row:1;align-self:center;margin:0;white-space:nowrap}
.h3l-ast-toolbar .h3l-pill,.h3l-ast-toolbar .h3l-ast-neighpill{flex:none;white-space:nowrap}
.h3l-ast-stylechips{display:flex;flex-wrap:wrap;gap:4px;align-items:center;min-width:0}
.h3l-ast-stylechips .h3l-pill{font-size:11px;font-weight:500;padding:3px 8px;flex:none}
.h3l-ast-neighpill{appearance:none;-webkit-appearance:none;font:inherit;font-size:11px;font-weight:600;padding:0 8px;height:26px;min-width:26px;flex:none;border:1px solid var(--line);border-radius:999px;background:var(--field);color:var(--mut);cursor:pointer;margin:0;display:inline-flex;align-items:center;justify-content:center;gap:0}
.h3l-ast-neighpill.on{color:var(--txt);border-color:color-mix(in srgb,var(--a1) 45%,var(--line));background:color-mix(in srgb,var(--a1) 14%,var(--field));box-shadow:0 0 0 1px color-mix(in srgb,var(--a1) 25%,transparent)}
.h3l-ast-uploads{display:flex;flex-wrap:wrap;gap:4px;min-width:0;width:100%}
.h3l-ast-settings .h3l-settabs{margin-left:-12px;margin-right:-12px}
.h3l-ast-presetlist{display:flex;flex-direction:column;gap:4px;min-width:0}
.h3l-ast-styletbar{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0;width:100%;margin:6px 0}
.h3l-ast-stylelist{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:8px;min-width:0;width:100%}
/* Style cards: reserved corner for ops — opacity only, never display/size changes */
.h3l-ast-stylecard{position:relative;cursor:pointer;padding:10px 64px 10px 10px;display:flex;flex-direction:column;gap:4px;min-width:0;min-height:72px}
.h3l-ast-stylecard.on{border-color:color-mix(in srgb,var(--a1) 55%,transparent);background:color-mix(in srgb,var(--a1) 12%,var(--panel))}
.h3l-ast-stylecard:hover,.h3l-ast-stylecard:focus-within{border-color:color-mix(in srgb,var(--a1) 40%,var(--line))}
.h3l-ast-stylecard-hd{display:flex;align-items:center;gap:6px;min-width:0;padding-right:0}
.h3l-ast-styleico{flex:none;display:inline-flex;align-items:center;color:var(--mut,currentColor)}
.h3l-ast-styleico-svg{display:inline-flex}
.h3l-ast-stylecard.on .h3l-ast-styleico{color:var(--a1)}
.h3l-ast-stylecheck{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;border-radius:50%;background:var(--a1);color:#fff;flex:none}
.h3l-ast-styleops{position:absolute;top:6px;right:6px;display:flex;gap:2px;opacity:.35;pointer-events:auto}
.h3l-ast-stylecard:hover .h3l-ast-styleops,.h3l-ast-stylecard:focus-within .h3l-ast-styleops{opacity:1}
.h3l-ast-styleops .h3l-btn{width:26px;height:26px;padding:0}
.h3l-ast-stylename{display:block;font-size:12.5px;font-weight:650;line-height:1.3;word-break:break-word}
.h3l-ast-styledesc{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:11px;font-weight:400;line-height:1.35}
.h3l-ast-content{display:flex;flex-direction:column;gap:6px;min-width:0;background:transparent}
.h3l-ast-bubble{background:transparent;border:none;padding:0;margin:0;box-shadow:none}
.h3l-ast-msg.user .h3l-ast-bubble{background:transparent;border:none}
.h3l-ast-bubble.plain{white-space:pre-wrap}
.h3l-ast-p{margin:0 0 .55em}
.h3l-ast-p:last-child{margin-bottom:0}
.h3l-ast-h{margin:.55em 0 .3em;font-weight:700;color:var(--txt);line-height:1.35}
.h3l-ast-h.h1{font-size:1.15em}.h3l-ast-h.h2{font-size:1.08em}.h3l-ast-h.h3{font-size:1.02em}
.h3l-ast-ul,.h3l-ast-ol{margin:.3em 0 .55em;padding-left:1.3em}
.h3l-ast-li{margin:.12em 0}
.h3l-ast-code{font-family:ui-monospace,Consolas,monospace;font-size:.92em;background:color-mix(in srgb,var(--a1) 12%,var(--field));color:var(--a1);padding:1px 5px;border-radius:5px}
.h3l-ast-pre{margin:.4em 0;padding:8px 10px;border-radius:8px;background:var(--field);border:1px solid var(--line);overflow-x:auto;max-width:100%;white-space:pre;box-sizing:border-box}
.h3l-ast-pre code{font-family:ui-monospace,Consolas,monospace;font-size:11.5px;color:var(--txt);background:transparent;padding:0;border-radius:0}
.h3l-ast-a{color:var(--a1);text-decoration:underline;word-break:break-all}
.h3l-ast-reason{margin:0;border-left:2px solid color-mix(in srgb,var(--a1) 40%,transparent);padding:4px 0 4px 8px;color:var(--mut);font-size:11px;min-width:0;background:transparent}
.h3l-ast-reason summary{display:flex;align-items:center;gap:0;cursor:pointer;list-style:none;user-select:none}
.h3l-ast-reason summary::-webkit-details-marker{display:none}
.h3l-ast-reasondot{display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--a1);margin-right:6px;vertical-align:middle;flex:none}
.h3l-ast-reason.live .h3l-ast-reasondot{animation:h3lAstPulse 1s infinite alternate}
.h3l-ast-reasonbody{max-height:120px;overflow:auto;white-space:normal;word-break:break-word;overflow-wrap:anywhere;background:transparent;contain:content}
@media (max-width:360px){.h3l-ast-stylelist{grid-template-columns:1fr}}
`;






/** Escape text for HTML text nodes / attributes. */
/** v6m: H3 prompt section names (Ref2VA / T2VA / FLF outputs). */
export const H3_SECTIONS = ["subject_definitions", "summary", "retention_analysis", "detailed_description", "integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"];
const H3_HEAD = new RegExp("^\\s*(?:[#>*_`\\-]+\\s*)*(" + H3_SECTIONS.join("|") + ")\\b[*_`]*\\s*:?", "i");
const h3Score = (t) => new Set(String(t).split("\n").map((l) => (H3_HEAD.exec(l) || [])[1]?.toLowerCase()).filter(Boolean)).size;
/** v6m: the H3 prompt of an assistant answer — «Применить к отрезку» / «Вставить и сгенерировать» send only it, not the
 *  advice around it. The fenced code block with the most H3 sections (ties: the later one); no such block — the
 *  unfenced run from the first section header to the end of the last section paragraph; no sections — the whole answer. */
/** v6m: ControlNet source frames sampled for the assistant (downscaled to 512 px on the server). */
export const AST_CTL_SAMPLES = 4;

export function astPromptOf(text) {
  const raw = String(text || "").replace(/\r\n?/g, "\n");
  let best = null;
  for (const m of raw.matchAll(/```[^\n]*\n([\s\S]*?)(?:```|$)/g)) {
    const body = m[1].trim(), sc = h3Score(body);
    if (sc && (!best || sc >= best.sc)) best = { sc, body };
  }
  if (best) return best.body;
  const lines = raw.split("\n"), first = lines.findIndex((l) => H3_HEAD.test(l));
  if (first < 0) return raw.trim().replace(/^```(?:\w+)?\s*\n?/, "").replace(/\n?```$/, "").trim();
  let last = first;
  for (let k = first; k < lines.length; k++) if (H3_HEAD.test(lines[k])) last = k;
  let end = last + 1;   // the last section runs to its first blank line (its own text may start on the next line)
  while (end < lines.length && (lines[end].trim() || end === last + 1 && !lines[last].replace(H3_HEAD, "").trim())) end++;
  return lines.slice(first, end).join("\n").trim();
}

export function astEsc(s) {
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function _astSafeHref(url) {
  const u = String(url || "").trim();
  if (!/^https?:\/\//i.test(u)) return "";
  if (/[\s<>"']/.test(u)) return "";
  return u.replace(/&/g, "&amp;").replace(/"/g, "&quot;");
}

/** Inline markdown on already-escaped text. Only closed markers render (stream-safe). */
function _astInline(s) {
  s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, (m, label, url) => {
    const href = _astSafeHref(url);
    if (!href) return m;
    return `<a class="h3l-ast-a" href="${href}" target="_blank" rel="noopener noreferrer">${label}</a>`;
  });
  // Bold first. Underscore forms require word boundaries (CommonMark: no intraword emphasis),
  // so snake_case keys like non_diegetic_music stay intact. Code is already parked by astMd.
  s = s.replace(/\*\*([^*\n]+?)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/(^|[^A-Za-z0-9_])__([^_\n]+?)__(?![A-Za-z0-9_])/g, "$1<strong>$2</strong>");
  s = s.replace(/(^|[^\w*])\*([^*\n]+?)\*(?![\w*])/g, "$1<em>$2</em>");
  s = s.replace(/(^|[^A-Za-z0-9_])_([^_\n]+?)_(?![A-Za-z0-9_])/g, "$1<em>$2</em>");
  return s;
}

function _astRenderLists(lists) {
  if (!lists?.length) return "";
  return lists.map((list) => {
    const tag = list.ordered ? "ol" : "ul";
    const cls = list.ordered ? "h3l-ast-ol" : "h3l-ast-ul";
    const body = list.items.map((li) => `<li class="h3l-ast-li">${li.html}${_astRenderLists(li.lists)}</li>`).join("");
    return `<${tag} class="${cls}">${body}</${tag}>`;
  }).join("");
}

/**
 * Small safe markdown → HTML. Escape first; no raw HTML passthrough.
 * Stream-friendly: unclosed ** / ` stay literal; an unclosed ``` fence becomes a trailing code block.
 */
export function astMd(raw) {
  if (raw == null || raw === "") return "";
  let text = astEsc(raw);
  const slots = [];
  const park = (html) => {
    const id = `\uE000${slots.length}\uE001`;
    slots.push(html);
    return id;
  };
  text = text.replace(/```([a-zA-Z0-9_-]*)\r?\n?([\s\S]*?)```/g, (_, _lang, code) =>
    park(`<pre class="h3l-ast-pre"><code>${code.replace(/^\r?\n/, "").replace(/\r?\n$/, "")}</code></pre>`));
  text = text.replace(/```([a-zA-Z0-9_-]*)\r?\n?([\s\S]*)$/g, (_, _lang, code) =>
    park(`<pre class="h3l-ast-pre"><code>${code}</code></pre>`));
  text = text.replace(/`([^`\n]+)`/g, (_, code) => park(`<code class="h3l-ast-code">${code}</code>`));

  const lines = text.split(/\r?\n/);
  const out = [];
  const para = [];
  let i = 0;
  const flushPara = () => {
    if (!para.length) return;
    out.push(`<p class="h3l-ast-p">${_astInline(para.join("<br>"))}</p>`);
    para.length = 0;
  };

  while (i < lines.length) {
    const ln = lines[i];
    if (/^\uE000\d+\uE001$/.test(ln.trim())) {
      flushPara();
      out.push(ln.trim());
      i++;
      continue;
    }
    const heading = ln.match(/^(#{1,6})\s+(.+)$/);
    if (heading) {
      flushPara();
      const level = Math.min(3, heading[1].length);
      out.push(`<div class="h3l-ast-h h${level}">${_astInline(heading[2])}</div>`);
      i++;
      continue;
    }
    if (/^(\s*)([-*]|\d+\.)\s+/.test(ln)) {
      flushPara();
      const items = [];
      while (i < lines.length) {
        const u = lines[i].match(/^(\s*)([-*])\s+(.+)$/);
        const o = lines[i].match(/^(\s*)(\d+)\.\s+(.+)$/);
        if (!(u || o)) break;
        const m = u || o;
        const indent = m[1].replace(/\t/g, "  ").length;
        items.push({ depth: Math.min(4, Math.floor(indent / 2)), ordered: !!o, html: _astInline(m[3]) });
        i++;
      }
      const root = { lists: [] };
      const stack = [{ depth: -1, node: root }];
      for (const it of items) {
        while (stack.length > 1 && stack[stack.length - 1].depth >= it.depth) stack.pop();
        const parent = stack[stack.length - 1].node;
        if (!parent.lists) parent.lists = [];
        let list = parent.lists[parent.lists.length - 1];
        if (!list || list.ordered !== it.ordered || list.depth !== it.depth) {
          list = { ordered: it.ordered, depth: it.depth, items: [] };
          parent.lists.push(list);
        }
        const li = { html: it.html, lists: [] };
        list.items.push(li);
        stack.push({ depth: it.depth, node: li });
      }
      out.push(_astRenderLists(root.lists));
      continue;
    }
    if (!ln.trim()) { flushPara(); i++; continue; }
    para.push(ln);
    i++;
  }
  flushPara();
  return out.join("").replace(/\uE000(\d+)\uE001/g, (_, n) => slots[Number(n)] || "");
}

function astFillMd(el, raw) {
  if (!el) return;
  const text = raw == null ? "" : String(raw);
  if (el._mdRaw === text) return;
  el._mdRaw = text;
  el.innerHTML = astMd(text);
}

export function installAssist(Editor, { C, h, ICON }) {
  const clone = (x) => JSON.parse(JSON.stringify(x));
  const id = (prefix) => prefix + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);

  Object.assign(Editor.prototype, {
    openAssist() {
      if (!document.getElementById("h3l-ast-style")) document.head.append(h("style", { id: "h3l-ast-style" }, ASSIST_CSS));
      if (!this._ast) {
        this._ast = { el: null, busy: false, abort: null, status: { state: "idle", models: [], error: "" }, setOpen: false,
          setTab: "connection", editPreset: "", presetDraft: null, sideOpen: false, connectSeq: 0,
          uploads: [], uploading: false, styleQuery: "", styleCategory: "all", drafts: this.astLoadDrafts() };
      } else if (!this._ast.drafts) this._ast.drafts = this.astLoadDrafts();
      if (!this.astPreset()) this.astSet((a) => { a.preset = "chat"; });
      if (this.tool === "assist" && this.$.left?.querySelector(".h3l-ast-panel")) {
        this.astConnect(true);
        return;
      }
      this.tool = "assist";
      this.renderTools();
      this.renderLeft();
      this.astConnect(true);
    },
    closeAssist() {
      if (this._ast) this._ast.connectSeq++;
      this.astCaptureDraft();
      this.astPersistDrafts();
      clearTimeout(this._astCfgT);
      clearTimeout(this._astUnloadT);
      clearTimeout(this._astDraftT);
      this._ast?.abort?.abort();
      this._ast = null;
      if (this.tool === "assist") {
        this.tool = "settings";
        if (this.root) { this.renderTools(); this.renderLeft(); }
      }
    },
    disposeAssist() {
      if (this._ast) this._ast.connectSeq++;
      this.astCaptureDraft();
      this.astPersistDrafts();
      clearTimeout(this._astCfgT);
      clearTimeout(this._astUnloadT);
      clearTimeout(this._astDraftT);
      this._ast?.abort?.abort();
      this._ast = null;
    },
    astSet(fn) {
      const a = clone(this.p.assistant || {});
      fn(a);
      this.p = C.normalizeProject({ ...this.p, assistant: a });
      this.flushSave();
    },
    astApplyCfg(patch) {
      this.astSet((a) => { a.cfg = { ...a.cfg, ...patch }; });
      // the connection follows the user between projects: remembered here, while the project keeps its own copy
      if (Object.keys(patch || {}).some((k) => CONN_KEYS.includes(k))) rememberConn({ ...this.p.assistant.cfg, ...patch });
    },

    /** Один раз за сессию: связь ассистента из параметров запуска ComfyUI (они главнее проекта). */
    astConnLoad() {
      if (this._astConnP) return this._astConnP;
      const get = this.host.getRaw || this.host.get;   // getRaw отдаёт тело целиком: маршрут возвращает {values, from}, а get() срезает только data
      this._astConnP = (get ? get("/h3lab/assist/defaults") : Promise.resolve(null))
        .then((r) => {
          const v = (r && r.values) || {};
          if (!Object.keys(v).length) return {};
          setForcedConn(v, r.from || {});
          if (this.astConnApply()) { this.renderAssistSettings?.(); this.renderAssistHead?.(); }
          return v;
        })
        .catch(() => ({}));
      return this._astConnP;
    },

    /** Fill this project's empty connection fields from the remembered ones (called when a project is opened). */
    astConnApply() {
      const got = recallConn((this.p.assistant || {}).cfg || {});
      if (!got.changed) return false;
      this.astSet((a) => { a.cfg = { ...a.cfg, ...got.cfg }; });
      return true;
    },

    astConnRememberNow() {
      const saved = rememberConn(this.p.assistant.cfg);
      const shown = describeConn(saved);
      this.toast(shown ? T("Адрес и ключ запомнены: {0}", shown) : T("Нечего запоминать: заполните адрес и модель"));
      this.renderAssistSettings();
    },

    astConnForgetNow() {
      forgetConn();
      this.toast(T("Запомненный адрес и ключ забыты (в открытом проекте они остались)"));
      this.renderAssistSettings();
    },
    astDraftId() { return this.p?.assistant?.active || "none"; },
    astLoadDrafts() {
      try {
        const raw = localStorage.getItem("h3ls.ast.drafts");
        const data = raw ? JSON.parse(raw) : {};
        return data && typeof data === "object" && !Array.isArray(data) ? data : {};
      } catch { return {}; }
    },
    astPersistDrafts() {
      try {
        const drafts = this._ast?.drafts;
        if (!drafts) return;
        // Keep only non-empty drafts; cap size
        const out = {};
        for (const [k, v] of Object.entries(drafts)) {
          if (!v || typeof v !== "object") continue;
          const text = String(v.text || "");
          if (!text) continue;
          out[String(k).slice(0, 80)] = { text: text.slice(0, 20000), height: Math.max(44, Math.min(220, Number(v.height) || 44)) };
        }
        localStorage.setItem("h3ls.ast.drafts", JSON.stringify(out));
      } catch {}
    },
    astScheduleDraftPersist() {
      clearTimeout(this._astDraftT);
      this._astDraftT = setTimeout(() => this.astPersistDrafts(), 250);
    },
    astCaptureDraft() {
      const A = this._ast; if (!A) return;
      const ta = A.el?.querySelector?.("textarea.h3l-ast-input");
      if (!ta) return;
      if (!A.drafts) A.drafts = this.astLoadDrafts();
      const id = this.astDraftId();
      if (!ta.value) delete A.drafts[id];
      else A.drafts[id] = { text: ta.value, height: parseInt(ta.style.height, 10) || 44 };
      clearTimeout(this._astDraftT);
      this.astPersistDrafts();
    },
    astRememberDraft(ta) {
      const A = this._ast; if (!A || !ta) return;
      if (!A.drafts) A.drafts = this.astLoadDrafts();
      const id = this.astDraftId();
      const text = ta.value;
      if (!text) delete A.drafts[id];
      else A.drafts[id] = { text, height: parseInt(ta.style.height, 10) || 44 };
      this.astScheduleDraftPersist();
    },
    astClearDraft(cid) {
      clearTimeout(this._astDraftT);
      this._astDraftT = null;
      const A = this._ast;
      const id = cid || this.astDraftId();
      if (A?.drafts) delete A.drafts[id];
      this.astPersistDrafts();
    },
    astText(k, e, connection = false) {
      clearTimeout(this._astCfgT);
      if (connection && this._ast) {
        this._ast.status = { state: "idle", models: [], error: "" };
        this.astPaintStatus();
      }
      this._astCfgT = setTimeout(() => this.astApplyCfg({ [k]: e.value.trim() }), 250);
    },
    astCommitText() {
      clearTimeout(this._astCfgT);
      const fields = this._ast?.el.querySelectorAll("[data-ast-cfg]");
      if (!fields?.length) return;
      const patch = {};
      fields.forEach((e) => { patch[e.dataset.astCfg] = e.value.trim(); });
      this.astApplyCfg(patch);
    },
    astPreset(idValue) {
      const wanted = idValue || this.p.assistant.preset || "chat";
      return [...BUILTINS, ...this.p.assistant.presets].find((p) => p.id === wanted) || null;
    },
    astPresetView(p) {
      return { ...p, name: T(p.name), desc: p.desc ? T(p.desc) : T("Пользовательский режим генерации промпта"), suggestions: (p.suggestions || []).map((s) => T(s)) };
    },
    astBaseSystem() { return (this.p.assistant.cfg.sys || "").trim() || this.astPreset()?.cfg.sys || BUILTINS[0].cfg.sys; },
    astStyles() {
      const a = this.p.assistant, deleted = new Set(a.style_deleted || []), overrides = new Map((a.style_defs || []).map((s) => [s.id, s]));
      return PROMPT_STYLES.filter((s) => !deleted.has(s.id)).map((s) => overrides.get(s.id) || s)
        .concat((a.style_defs || []).filter((s) => s.custom && !PROMPT_STYLES.some((base) => base.id === s.id) && !deleted.has(s.id)));
    },
    /** Shared active-style rules for normal Assistant chat AND inline prompt improvement. */
    astActiveStyleRules() {
      const ids = this.p.assistant.cfg.styles || [];
      const selected = this.astStyles().filter((s) => ids.includes(s.id))
        .sort((a, b) => Number(b.priority || 0) - Number(a.priority || 0));
      if (!selected.length) return "";
      let rules = "=== ACTIVE STYLES ===\nApply all of these styles together (listed by priority, highest first).";
      for (const style of selected) {
        rules += `\n[${style.name}] (priority ${Number(style.priority || 0)})${style.description ? ` - ${style.description}` : ""}`;
        for (const line of (Array.isArray(style.instructions) ? style.instructions : [style.instructions])) if (line) rules += `\n  * ${line}`;
      }
      return rules;
    },
    astSystem() {
      const cfg = this.p.assistant.cfg, base = this.astBaseSystem();
      const sys = cfg.mode === "chat" ? base : PORTABLE_H3 + "\n\n" + base;
      const styles = this.astActiveStyleRules();
      return sys + (styles ? "\n\n" + styles : "");
    },

    astNewChat(render = true) {
      this.astCaptureDraft();
      const cid = id("c");
      this.astSet((a) => { a.chats.unshift({ id: cid, title: "", created: Date.now(), msgs: [] }); a.active = cid; });
      if (render) this.renderAssist();
    },
    astSelectChat(cid) { this.astCaptureDraft(); this.astSet((a) => { a.active = cid; }); if (this._ast) this._ast.sideOpen = false; this.renderAssist(); },
    astRenameChat(cid) {
      const chat = this.p.assistant.chats.find((c) => c.id === cid); if (!chat) return;
      const title = prompt(T("Название чата"), chat.title || ""); if (title == null) return;
      this.astSet((a) => { const c = a.chats.find((x) => x.id === cid); if (c) c.title = title.trim().slice(0, 120); });
      this.renderAssist();
    },
    astDeleteChat(cid) {
      const chat = this.p.assistant.chats.find((c) => c.id === cid);
      if (chat?.msgs.length && !confirm(T("Удалить этот диалог?"))) return;
      this.astSet((a) => { a.chats = a.chats.filter((c) => c.id !== cid); if (a.active === cid) a.active = a.chats[0]?.id || ""; });
      if (!this.astChat()) this.astNewChat(); else this.renderAssist();
    },
    astChat() { const a = this.p.assistant; return a.chats.find((c) => c.id === a.active) || null; },

    astApplyPreset(pid) {
      const preset = this.astPreset(pid); if (!preset) return;
      const old = this.p.assistant.cfg;
      this.astSet((a) => {
        a.cfg = C.normalizeAssistCfg({ ...preset.cfg, backend: old.backend, comfy_encoder: old.comfy_encoder,
          api_base: old.api_base, api_key: old.api_key, api_model: old.api_model,
          engine_defaults: old.engine_defaults, show_reasoning: old.show_reasoning, stream_timeout: old.stream_timeout,
          unload_on_generate: old.unload_on_generate, unload_endpoint: old.unload_endpoint,
          auto_unload: old.auto_unload, auto_unload_delay: old.auto_unload_delay });
        a.preset = pid;
      });
      if (this._ast) { this._ast.editPreset = pid; this._ast.presetDraft = clone(preset); }
      this.renderAssist();
      if (this._ast?.setOpen) this.renderAssistSettings();
    },
    astEditPreset(pid) {
      const p = this.astPreset(pid); if (!p) return;
      this._ast.editPreset = pid;
      this._ast.presetDraft = clone(p);
      this.renderAssistSettings();
    },
    astNewPreset() {
      const base = this.astPreset() || BUILTINS[0];
      this._ast.editPreset = "";
      this._ast.presetDraft = { ...clone(base), id: "", name: base.name + T(" — копия"), cfg: { ...clone(this.p.assistant.cfg), sys: this.astBaseSystem() } };
      this.renderAssistSettings();
    },
    astPresetDraftValue(key, value) {
      const d = this._ast?.presetDraft; if (!d) return;
      if (key === "name") d.name = value;
      else d.cfg[key] = value;
    },
    astSavePreset() {
      const d = this._ast?.presetDraft;
      if (!d?.name.trim()) { this.toast(T("Введите название пресета"), true); return; }
      const current = this.p.assistant.cfg;
      const saved = { id: d.id && !BUILTINS.some((p) => p.id === d.id) ? d.id : id("p"), name: d.name.trim().slice(0, 80),
        cfg: C.normalizeAssistCfg({ ...d.cfg, styles: current.styles, backend: current.backend,
          comfy_encoder: current.comfy_encoder, api_base: current.api_base, api_key: current.api_key, api_model: current.api_model }) };
      this.astSet((a) => {
        const at = a.presets.findIndex((p) => p.id === saved.id);
        if (at >= 0) a.presets[at] = saved; else a.presets.unshift(saved);
        a.preset = saved.id; a.cfg = clone(saved.cfg);
      });
      this._ast.editPreset = saved.id;
      this._ast.presetDraft = clone(saved);
      this.renderAssist();
      this.renderAssistSettings();
      this.toast(T("Пресет сохранён"));
    },
    astDeletePreset(pid) {
      if (BUILTINS.some((p) => p.id === pid) || !confirm(T("Удалить этот пресет?"))) return;
      this.astSet((a) => { a.presets = a.presets.filter((p) => p.id !== pid); if (a.preset === pid) { a.preset = "chat"; a.cfg = C.normalizeAssistCfg({ ...BUILTINS[0].cfg, backend: a.cfg.backend, comfy_encoder: a.cfg.comfy_encoder,
          api_base: a.cfg.api_base, api_key: a.cfg.api_key, api_model: a.cfg.api_model }); } });
      this._ast.editPreset = "chat"; this._ast.presetDraft = clone(BUILTINS[0]);
      this.renderAssist(); this.renderAssistSettings();
    },

    async astConnect(quiet = false) {
      const A = this._ast; if (!A) return false;
      this.astCommitText();
      const cfg = this.p.assistant.cfg, seq = ++A.connectSeq;
      A.status = { state: "checking", models: [], error: "" };
      this.astPaintStatus();
      const watch = cfg.backend !== "comfy" && A.launcher?.enabled ? setInterval(() => this.astLauncherPoll(seq), 800) : 0;   // v6n «Запускаю модель…»
      try {
        const data = await this.host.call("/h3lab/llm/connect", { backend: cfg.backend, api_base: cfg.api_base, api_key: cfg.api_key }).finally(() => clearInterval(watch));
        if (cfg.backend !== "comfy" && A.launcher?.enabled) this.astLauncherLoad();
        if (!this._ast || seq !== A.connectSeq) return false;
        A.status = { state: "connected", models: data.models || [], error: "", base: data.base };
        const modelKey = cfg.backend === "comfy" ? "comfy_encoder" : "api_model";
        if (!cfg[modelKey] && data.models?.length === 1) this.astApplyCfg({ [modelKey]: data.models[0] });
        if (!quiet) this.toast(T("Модели доступны: {0}", data.models?.length || 0));
        this.astPaintStatus();
        if (A.setOpen && A.setTab === "connection") this.renderAssistSettings();
        return true;
      } catch (e) {
        if (!this._ast || seq !== A.connectSeq) return false;
        A.status = { state: "error", models: [], error: String(e.message || e) };
        this.astPaintStatus();
        if (A.setOpen && A.setTab === "connection") this.renderAssistSettings();
        if (!quiet) this.toast(A.status.error, true);
        return false;
      }
    },
    /** v6n: the local model-server launcher (server-side config — not in the project). */
    async astLauncherLoad() {
      const A = this._ast; if (!A) return null;
      try { A.launcher = await this.host.call("/h3lab/llm/launcher/state", {}); } catch (_) { A.launcher = A.launcher || null; }
      if (this._ast?.setOpen && this._ast.setTab === "connection") this.astPaintLauncher();
      return A.launcher;
    },
    async astLauncherPoll(seq) {
      const A = this._ast; if (!A || seq !== A.connectSeq) return;
      const st = await this.astLauncherLoad();
      if (st?.state === "starting" && A.status.state === "checking") { A.status = { ...A.status, state: "launching" }; this.astPaintStatus(); }
    },
    async astLauncherSet(values) {
      const A = this._ast; if (!A) return;
      try { A.launcher = await this.host.call("/h3lab/llm/launcher/set", values); }
      catch (e) { this.toast(String(e.message || e), true); }
      this.astPaintLauncher();
    },
    async astLauncherStop() {
      const A = this._ast; if (!A) return;
      try { A.launcher = await this.host.call("/h3lab/llm/launcher/stop", {}); this.toast(T("Сервер модели закрыт")); A.status = { state: "idle", models: [], error: "" }; this.astPaintStatus(); }
      catch (e) { this.toast(String(e.message || e), true); }
      this.astPaintLauncher();
    },
    astLauncherStateText(L) {
      if (!L) return T("Состояние неизвестно");
      if (!L.cmd) return T("Команда не задана — Lab ничего не запускает и не закрывает.");
      if (L.state === "starting") return T("Запускаю модель… (PID {0})", L.pid);
      if (L.owned) return T("Работает, запущена Lab (PID {0})", L.pid);
      if (L.state === "error") return T("Не запустилась: {0}", tServer(L.error) || "?");
      if (L.state === "stopped" && L.reason) return T("Закрыта Lab: {0}", ({ "generation start": T("старт генерации"), button: T("кнопка «Закрыть сейчас»"), timeout: T("не ответила вовремя"), exited: T("процесс завершился"), "ComfyUI exit": T("выход из ComfyUI") })[L.reason] || L.reason);
      return L.on_demand ? T("Не запущена — запустится при отправке сообщения, если API молчит") : T("Запуск по требованию выключен");
    },
    astPaintLauncher() {
      const old = this._ast?.el?.querySelector(".h3l-ast-launch"); if (old) old.replaceWith(this.astLauncherCard());
    },
    astLauncherCard() {
      const A = this._ast, L = A.launcher || { cmd: "", on_demand: false, timeout: 180 };
      const cmd = h("input", { class: "h3l-in h3l-ast-launch-cmd", type: "text", value: L.cmd || "", spellcheck: "false", autocomplete: "off",
        placeholder: "D:\\llama.cpp\\start-qwen.bat" });
      let t = 0;
      const save = () => { clearTimeout(t); if ((cmd.value.trim()) !== (A.launcher?.cmd || "")) this.astLauncherSet({ cmd: cmd.value.trim() }); };
      cmd.oninput = () => { clearTimeout(t); t = setTimeout(save, 900); };
      cmd.onchange = save;
      const timeout = h("input", { class: "h3l-in", type: "number", value: L.timeout || 180, min: 10, max: 1800, step: 10 });
      timeout.onchange = () => this.astLauncherSet({ timeout: Math.max(10, Math.min(1800, Number(timeout.value) || 180)) });
      const cls = L.state === "error" ? " warn" : L.owned ? " ok" : "";
      return h("div", { class: "h3l-card h3l-glass h3l-insp-block h3l-ast-launch" },
        h("div", { class: "h3l-card-h" }, h("h4", null, T("Запуск модели (необязательно)"))),
        h("div", { class: "h3l-note" }, T("Путь к .bat / .exe или команда, которая запускает сервер модели (например llama.cpp llama-server). Пусто — всё как раньше: Lab ничего не запускает и не закрывает.")),
        this.field(T("Команда запуска"), cmd),
        this.toggle(T("Запускать по требованию"), !!L.on_demand, (v) => this.astLauncherSet({ on_demand: !!v }),
          T("Если при отправке сообщения API не отвечает — запустить команду (скрытое окно) и дождаться API. При старте генерации, рефайна лица или апскейла и при выходе из ComfyUI Lab закрывает только то, что запустил сам (всё дерево процессов). Чужой уже запущенный сервер не трогается.")),
        h("div", { class: "h3l-grid2" }, this.field(T("Ждать запуска, сек"), timeout), h("div")),
        h("div", { class: "h3l-note h3l-ast-launch-st" + cls }, this.astLauncherStateText(L)),
        h("div", { class: "h3l-row" },
          h("button", { class: "h3l-btn danger h3l-ast-launch-stop", disabled: !L.owned || undefined, title: T("Закрыть сервер модели, запущенный Lab (всё дерево процессов)"),
            onclick: () => this.astLauncherStop() }, T("Закрыть сейчас"))),
        h("div", { class: "h3l-note" }, T("Настройка хранится на этом компьютере, а не в проекте. Лог сервера: {0}", L.log || "h3lab_llm_server.log")));
    },
    async astUnload(automatic = false) {
      const A = this._ast; if ((!automatic && !A) || A?.unloading || A?.busy || this._quickImprove || this._qualityBusy || this.pe?.llmBusy) return;
      clearTimeout(this._astUnloadT);
      if (!automatic) this.astCommitText();
      const cfg = this.p.assistant.cfg;
      if (cfg.backend === "comfy") return;
      if (A) { A.unloading = true; if (A.setOpen) this.renderAssistSettings(); }
      try {
        const data = await this.host.call("/h3lab/llm/unload", { api_base: cfg.api_base, api_key: cfg.api_key,
          api_model: cfg.api_model, unload_endpoint: cfg.unload_endpoint });
        this.toast(T("LLM выгружена: {0}", data.backend));
      } catch (e) { this.toast(String(e.message || e), true); }
      finally {
        if (this._ast) { this._ast.unloading = false; if (this._ast.setOpen) this.renderAssistSettings(); }
      }
    },
    astScheduleUnload() {
      clearTimeout(this._astUnloadT);
      const cfg = this.p.assistant.cfg;
      if (cfg.backend !== "comfy" && cfg.auto_unload && cfg.api_model)
        this._astUnloadT = setTimeout(() => this.astUnload(true), cfg.auto_unload_delay * 1000);
    },
    astPaintStatus() {
      const A = this._ast;
      if (!A?.el) return;
      const st = this.astStatusView();
      const btn = A.el.querySelector(".h3l-ast-status");
      if (btn) {
        btn.className = "h3l-ast-status " + st.cls;
        btn.title = st.tip || st.text;
        btn.setAttribute("aria-label", st.tip || st.text);
        const label = btn.querySelector("span");
        if (label) label.textContent = st.text;
      }
      const old = A.el.querySelector(".h3l-ast-conn");
      if (old) old.replaceWith(this.astConnectionState());
    },
    astOpenSettings(tab = "connection") {
      if (!this._ast) return;
      this.astCaptureDraft();
      this._ast.setOpen = true; this._ast.setTab = tab;
      if (tab === "presets" && !this._ast.presetDraft) {
        const p = this.astPreset() || BUILTINS[0];
        this._ast.editPreset = p.id; this._ast.presetDraft = clone(p);
      }
      this.renderLeft();
    },

    astCardLabels(i, s) { return C.cardLabels(this.p, s, i, true, false); },
    /** v6m: an FLF clip (first / last frame) is generated from its frame pictures only — tokenized in the order
     *  first, last (h3s_gen.encode_cond_kf), so <Picture 1> is the first frame (or the last one when alone).
     *  null for a REF clip. */
    astFrameRefs(s) {
      if (!s || C.kfMode(this.p, s) === "t2v") return null;
      const [fa, la] = C.kfAssets(this.p, s), out = [];
      if (fa) out.push({ a: fa, role: "first" });
      if (la) out.push({ a: la, role: "last" });
      return out.map((x, n) => ({ ...x, token: `<Picture ${n + 1}>` }));
    },
    /** v6m: the ControlNet clip guiding segment i (C.controlWindow: most overlap, track on, strength > 0) as the assistant
     *  sees it — mode, strength, the overlap on the timeline / in the source file, «Звук в H3», and CTL_SAMPLES frame times
     *  (source seconds, evenly inside the overlap). A clip under the segment while the track is off / strength 0 →
     *  { off: true }. null when no control clip touches the segment. */
    astControlRef(i) {
      const ct = this.p.control || {}, it = (C.plan(this.p) || []).find((x) => x.index === i);
      if (!it || !(ct.clips || []).length) return null;
      const t0 = it.start / C.FPS, t1 = it.end / C.FPS;
      const cw = C.controlWindow(this.p, it);
      if (!cw) {
        const any = ct.clips.some((c) => { const [a, b] = C.controlClipSpan(this.p, c); return Math.min(b, t1) - Math.max(a, t0) > 1e-6; });
        return any ? { off: true } : null;
      }
      const c = ct.clips.find((x) => x.id === cw.clip) || {}, a = (this.p.assets || []).find((x) => x.id === cw.asset);
      const s0 = Math.max(cw.rel, 0), s1 = Math.min(cw.rel + cw.length, t1 - t0);   // segment-relative overlap
      const src0 = (Number(cw.in) || 0) + (s0 - cw.rel), n = AST_CTL_SAMPLES, r2 = (x) => Math.round(x * 100) / 100;
      const samples = Array.from({ length: n }, (_, k) => {
        const rel = s0 + (s1 - s0) * (k + 0.5) / n;
        return { rel: r2(rel), src: Math.round((src0 + rel - s0) * 1000) / 1000 };
      });
      return { mode: cw.mode, strength: cw.strength, from: cw.start, to: cw.end, asset: a || null, name: a?.name || cw.asset,
        win: [r2(s0), r2(s1)], src: [r2(src0), r2(src0 + s1 - s0)], seg: r2(t1 - t0), whole: s0 <= 1e-3 && s1 >= t1 - t0 - 1e-3,
        sound: !!c.audio, samples };
    },
    astAttachments(index = null, includeUploads = true) {
      const out = includeUploads ? [...(this._ast?.uploads || [])] : [];
      const i = index ?? (this.sel >= 0 && this.seg(this.sel) ? this.sel : 0), s = this.seg(i);
      if (!s) return out;
      const fr = this.astFrameRefs(s), ctl = this.astControlRef(i);
      const ctlFrames = () => {   // v6m: sampled ControlNet source frames — the motion the generation must follow
        if (!ctl || ctl.off || !ctl.asset?.file) return;
        ctl.samples.forEach((x, k) => out.push({ kind: "video_frame", token: `<Control frame ${k + 1}> motion/control reference (${ctl.mode})`,
          label: `${ctl.name} @ ${x.rel.toFixed(2)} s of the segment`, t: x.src,
          asset: { file: ctl.asset.file, subfolder: ctl.asset.subfolder || "", type: ctl.asset.type || "input" } }));
      };
      if (fr) {   // FLF: the frames, not the REF list / cards / video refs (generation does not use them in this mode)
        out.push(...fr.map((x) => ({ kind: "asset", token: x.token + (x.role === "first" ? " first frame" : " last frame"), label: x.a.name,
          asset: { file: x.a.file, subfolder: x.a.subfolder || "", type: x.a.type || "input" } })));
        ctlFrames();
        return out;
      }
      out.push(...C.orderedRefs(this.p, s).map((a, n) => ({ kind: "asset", token: `<Picture ${n + 1}>`, label: a.name,
        asset: { file: a.file, subfolder: a.subfolder || "", type: a.type || "input" } })));
      for (const r of this.astCardLabels(i, s)) {
        const token = r.image.length ? `<Picture ${r.image[0]}>` : r.video.length ? `<Video ${r.video[0]}> preview` : "";
        if (token) out.push({ kind: "card", id: r.id, sig: r.snap.sig || "", token, label: r.snap.name || r.id });
      }
      C.videoRefs(this.p, s).forEach((a, n) => {
        if (a.poster) out.push({ kind: "asset", token: `<Video ${n + 1}> poster`, label: a.name,
          asset: { file: a.poster.filename, subfolder: a.poster.subfolder || "", type: a.poster.type || "output" } });
      });
      ctlFrames();
      return out;
    },
    async astAddImages(files) {
      const A = this._ast; if (!A || A.busy || A.uploading) return;
      const images = [...files].filter((f) => (f.type || "").startsWith("image/") || /\.(png|jpe?g|webp)$/i.test(f.name || ""));
      if (!images.length) return;
      A.uploading = true; this.astPaintComposer();
      try {
        for (const file of images.slice(0, Math.max(0, 16 - A.uploads.length))) {
          try {
            const r = await this.host.upload(file, this.p.id);
            A.uploads.push({ kind: "asset", token: `[User image ${A.uploads.length + 1}]`, label: file.name || r.name,
              asset: { file: r.name, subfolder: r.subfolder || "", type: r.type || "input" } });
          } catch (e) { this.toast(T("Не удалось загрузить ") + file.name + ": " + (e.message || e), true); }
        }
      } finally {
        if (this._ast) { this._ast.uploading = false; this.astPaintComposer(); }
      }
    },
    astContext(index = null, forceNeighbours = false) {
      const i = index ?? (this.sel >= 0 && this.seg(this.sel) ? this.sel : 0), s = this.seg(i);
      if (!s) return "";
      const g = this.p.settings, [w, hh] = C.resolution(g), cfg = this.p.assistant.cfg;
      const L = [T("Текущий отрезок {0}{1}: {2} кадров ({3} с), {4}×{5}, {6} fps.", i + 1, s.name ? ` «${s.name}»` : "", s.frames, (s.frames / C.FPS).toFixed(2), w, hh, C.FPS)];
      // Selected clip context (refs + characters) is always on.
      const fr = this.astFrameRefs(s);
      if (fr) {   // v6m: FLF clip — its frames are the only pictures of the generation
        const mode = fr.length === 2 ? "FLF (fl2va)" : fr[0].role === "first" ? "I2VA" : "L2VA";
        L.push(T("Режим клипа: кадры {0}. Референсы и персонажи отрезка в этом режиме не используются.", mode));
        L.push(T("Кадры отрезка: {0}.", fr.map((x) => `${x.token} — ${x.role === "first" ? T("первый кадр") : T("последний кадр")} «${x.a.name}»`).join("; ")));
        L.push("Attached images are exactly these keyframes with the same <Picture N> labels: " + fr.map((x) => `${x.token} = ${x.role} frame`).join(", ") + ". Never claim that an attached frame is unavailable.");
      } else {
        const names = { character: T("персонаж"), location: T("локация"), other: T("другое") };
        const refs = C.orderedRefs(this.p, s).map((a, n) => `<Picture ${n + 1}> — ${a.name} (${names[a.category] || a.category})`);
        const cp = C.continuityPicture(this.p, i);
        if (cp) refs.push(`<Picture ${cp}> — ` + T("последний кадр прошлого отрезка (авто)"));
        C.videoRefs(this.p, s).forEach((a, n) => refs.push(`<Video ${n + 1}> — ${a.name}`));
        C.audioRefs(this.p, s).forEach((a, n) => refs.push(`<Audio ${n + 1}> — ${a.name}${a.duration ? ` (${Number(a.duration).toFixed(2)} s)` : ""}`));
        if (refs.length) L.push(T("Референсы отрезка: {0}.", refs.join("; ")));
        let subject = 0;
        for (const r of this.astCardLabels(i, s)) {
          const sn = r.snap;
          if (sn.subject_name || ["identity", "voice", "generic"].includes(sn.concept)) subject++;
          const who = sn.subject_name ? `<Subject ${subject}> ${sn.subject_name}` : sn.name || r.id;
          const visual = [...r.image.map((n) => `<Picture ${n}>`), ...r.video.map((n) => `<Video ${n}>`)].join(", ");
          const audio = r.audio.map((n) => `<Audio ${n}>`).join(", ");
          const details = [sn.appearance, sn.retained_attributes ? "retain: " + sn.retained_attributes : ""].filter(Boolean).join("; ");
          L.push(`Card "${sn.name || r.id}": ${who}${visual ? `; visual reference ${visual}` : ""}${details ? `; ${details}` : ""}.`);
          if (audio) L.push(`${audio} is the voice timbre reference for ${who}${sn.voice_description ? ` (${sn.voice_description})` : ""}. Cite this audio for the character in subject_definitions and retention_analysis; do not treat it as music.`);
        }
        L.push("Reference numbering exactly matches the H3 generation inputs. Attached images correspond to the labelled <Picture N> references and card previews. Never claim that an attached reference is unavailable.");
      }
      const ctl = this.astControlRef(i);
      if (ctl?.off) L.push(T("ControlNet: под отрезком есть клип, но дорожка ControlNet выключена (или сила 0) — движение им не задаётся."));
      else if (ctl) {
        const names = { pose: T("поза (скелет)"), depth: T("глубина"), canny: T("контуры (canny)"), gray: T("яркость (gray)"), ready: T("готовое управляющее видео") };
        L.push(T("ControlNet: {0}, сила {1} (шаги {2}–{3}%), видео «{4}».", names[ctl.mode] || ctl.mode, ctl.strength, Math.round(ctl.from * 100), Math.round(ctl.to * 100), ctl.name));
        L.push(ctl.whole ? T("Управляет всем отрезком: {0}–{1} с видео.", ctl.src[0].toFixed(2), ctl.src[1].toFixed(2))
          : T("Управляет частью отрезка: {0}–{1} с из {2} с (это {3}–{4} с видео).", ctl.win[0].toFixed(2), ctl.win[1].toFixed(2), ctl.seg.toFixed(2), ctl.src[0].toFixed(2), ctl.src[1].toFixed(2)));
        L.push(T("Звук в H3: {0}.", ctl.sound ? T("вкл — звук этого видео идёт в генерацию как закреплённый звук") : T("выкл")));
        L.push(`Attached <Control frame 1..${ctl.samples.length}> are frames of the ControlNet ${ctl.mode} source video sampled at `
          + ctl.samples.map((x) => x.rel.toFixed(2) + " s").join(", ") + " of this segment. They are a motion/control reference, not a style or identity reference: "
          + "the generated video follows this motion, framing and timing. Describe action, poses and camera movement that match these frames; do not invent conflicting movement. Do not cite them as <Picture N>.");
      }
      const bible=bibleContext(this.p,i);if(bible)L.push(bible);
      if ((g.prompt || "").trim()) L.push(T("Общий промпт проекта: «{0}»", g.prompt.trim()));
      if ((s.prompt || "").trim()) L.push(T("Текущий промпт отрезка: «{0}»", s.prompt.trim()));
      if (forceNeighbours || cfg.ctx_neighbours) for (const j of [i - 1, i + 1]) {
        const x = this.seg(j); if (!x) continue;
        const xf = this.astFrameRefs(x), nr = xf ? xf.map((f) => (f.role === "first" ? T("первый кадр") : T("последний кадр")) + " " + f.a.name) : C.orderedRefs(this.p, x).map((a) => a.name);
        const bits = [];
        if ((x.prompt || "").trim()) bits.push(T("промпт «{0}»", x.prompt.trim().slice(0, 16000)));
        if (nr.length) bits.push(T("референсы: {0}", nr.join(", ")));
        if (bits.length) L.push(T("Соседний отрезок {0}: {1}.", j + 1, bits.join("; ")));
      }
      return L.join("\n");
    },
    astMessages() {
      const ctx = this.astContext(), sys = this.astSystem();
      return [{ role: "system", content: ctx ? sys + "\n\n" + T("Контекст (текущий клип):") + "\n" + ctx : sys },
        ...(this.astChat()?.msgs || []).filter((m) => m.text.trim()).map((m) => ({ role: m.role, content: m.text }))];
    },
    async astSend() {
      const A = this._ast; if (!A || A.busy) return;
      if (this._quickImprove || this._qualityBusy || this.pe?.llmBusy) return this.toast(T("Ассистент уже выполняет запрос. Дождитесь ответа."), true);
      if (A.uploading) { this.toast(T("Дождитесь загрузки изображений")); return; }
      clearTimeout(this._astUnloadT);
      const ta = A.el.querySelector(".h3l-ast-inputbox textarea, textarea.h3l-ast-input");
      const text = ta?.value.trim() || (A.uploads.length ? T("Опиши прикреплённые изображения.") : "");
      if (!text) return;
      // Clear composer + draft first so paint/render cannot re-save or restore the sent text.
      if (ta) { ta.value = ""; ta.style.height = "44px"; ta.style.maxHeight = ""; }
      this.astClearDraft(this.p.assistant.active);
      A.busy = true; this.astPaintComposer();
      const selectedModel = this.p.assistant.cfg.backend === "comfy"
        ? this.p.assistant.cfg.comfy_encoder : this.p.assistant.cfg.api_model;
      if (!selectedModel) this.astOpenSettings("connection");
      if (!selectedModel || !(A.status.state === "connected" || await this.astConnect(true))) {
        A.busy = false; this.astPaintComposer();
        const input = A.el.querySelector(".h3l-ast-inputbox textarea, textarea.h3l-ast-input");
        if (input) { input.value = text; this.astAutoGrow(input); this.astRememberDraft(input); }
        this.toast(selectedModel ? T("Не удалось подключить выбранную модель") : T("Выберите модель в настройках ассистента"), true);
        return;
      }
      if (!this.astChat()) this.astNewChat(false);
      const cid = this.p.assistant.active;
      this.astSet((a) => {
        const c = a.chats.find((x) => x.id === cid);
        c.msgs.push({ role: "user", text });
        if (!c.title) c.title = text.slice(0, 60);
        c.msgs.push({ role: "assistant", text: "" });
      });
      this.astClearDraft(cid); // again after any interim remember
      this.renderAssist();
      const messages = this.astMessages(), cfg = this.p.assistant.cfg, attachments = this.astAttachments();
      A.uploads = [];
      let answer = "", reasoning = "", stats = null, failed = false;
      try {
        A.abort = new AbortController();
        const r = await fetch("/h3lab/llm/chat", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ messages, attachments, temperature: cfg.temperature, top_p: cfg.top_p, max_tokens: cfg.max_tokens,
            thinking: cfg.thinking, sampling: cfg.sampling?.[cfg.thinking ? "thinking" : "plain"], stream_timeout: cfg.stream_timeout,
            engine_defaults: cfg.engine_defaults, backend: cfg.backend, comfy_encoder: cfg.comfy_encoder,
            api_base: cfg.api_base, api_key: cfg.api_key, api_model: cfg.api_model }), signal: A.abort.signal });
        if (!r.ok || !r.body) {
          let detail = ""; try { detail = (await r.json()).error || ""; } catch (_) {}
          throw new Error(detail || "HTTP " + r.status);
        }
        const rd = r.body.getReader(), dec = new TextDecoder(); let buf = "";
        for (;;) {
          const { done, value } = await rd.read(); if (done) break;
          buf += dec.decode(value, { stream: true });
          let at;
          while ((at = buf.indexOf("\n\n")) >= 0) {
            const event = buf.slice(0, at); buf = buf.slice(at + 2);
            const line = event.split("\n").find((x) => x.startsWith("data: ")); if (!line) continue;
            const data = JSON.parse(line.slice(6));
            if (data.kind === "error") throw new Error(data.text);
            if (data.kind === "notice") this.toast(T(data.text));
            if (data.kind === "status") {   // v6n: the server is starting the model (launcher)
              A.status = { ...A.status, state: data.text === "launching" ? "launching" : "connected" };
              this.astPaintStatus();
              if (data.text === "ready") this.astLauncherLoad();
            }
            if (data.kind === "stats") stats = data.text;
            if (data.kind === "reasoning") reasoning += data.text;
            if (data.kind === "token") answer += data.text;
          }
          if (answer || reasoning) {
            this.astPaintStream(answer, reasoning);
            const log = A.el.querySelector(".h3l-ast-log"); if (log) log.scrollTop = log.scrollHeight;
          }
        }
        if (!answer.trim()) throw new Error(T("API вернул пустой ответ"));
      } catch (e) {
        failed = true;
        if (e.name !== "AbortError") this.toast(T("Ассистент: ") + (e.message || e), true);
      } finally {
        this.astSet((a) => {
          const c = a.chats.find((x) => x.id === cid); if (!c) return;
          const m = c.msgs[c.msgs.length - 1];
          if (m?.role === "assistant") {
            m.text = answer; m.reasoning = reasoning;
            if (stats) m.stats = stats;
            if (!answer && !reasoning && failed) c.msgs.pop();
          }
        });
        A.abort = null; A.busy = false;
        this.astClearDraft(cid);
        this.renderAssist();
        if (answer) this.astScheduleUnload();
      }
    },
    astStop() { this._ast?.abort?.abort(); },
    astReasoning(text, active) {
      return h("details", { class: "h3l-ast-reason" + (active ? " live" : ""), open: active || undefined },
        h("summary", null, h("i", { class: "h3l-ast-reasondot" }), h("span", null, active ? T("Модель размышляет…") : T("Размышления модели"))),
        h("div", { class: "h3l-ast-reasonbody", dataset: { mdRaw: text || "" }, html: astMd(text) }));
    },
    astPaintStream(answer, reasoning) {
      const A = this._ast;
      if (!A) return;
      A._streamAnswer = answer;
      A._streamReasoning = reasoning;
      if (A._streamRaf) return;
      const paint = () => {
        A._streamRaf = 0;
        this.astFlushStream(A._streamAnswer, A._streamReasoning);
      };
      A._streamRaf = typeof requestAnimationFrame === "function" ? requestAnimationFrame(paint) : (paint(), 0);
    },
    astFlushStream(answer, reasoning) {
      const pending = this._ast?.el.querySelector(".h3l-ast-msg.pending"); if (!pending) return;
      const bubble = pending.querySelector(".tx"); if (bubble) astFillMd(bubble, answer);
      let details = pending.querySelector(".h3l-ast-reason");
      const show = this.p.assistant.cfg.show_reasoning !== false;
      if (reasoning && !details && show) {
        details = this.astReasoning(reasoning, !answer);
        const host = pending.querySelector(".h3l-ast-content") || pending;
        const before = host.querySelector(".tx");
        if (before) host.insertBefore(details, before);
        else host.prepend(details);
      }
      if (details) {
        const body = details.querySelector(".h3l-ast-reasonbody");
        const active = !answer;
        if (active) {
          if (body && body._plainRaw !== reasoning) {
            body._plainRaw = reasoning;
            body._mdRaw = undefined;
            body.textContent = reasoning;
          }
        } else {
          if (body) body._plainRaw = undefined;
          astFillMd(body, reasoning);
        }
        details.querySelector("summary span").textContent = active ? T("Модель размышляет…") : T("Размышления модели");
        details.classList.toggle("live", active);
        if (active) {
          details.open = true;
          body.scrollTop = body.scrollHeight;
        } else if (details.dataset.closed !== "1") {
          details.open = false;
          details.dataset.closed = "1";
        }
      }
    },
    astSuggestion(text) {
      const ta = this._ast?.el.querySelector(".h3l-ast-inputbox textarea, textarea.h3l-ast-input"); if (!ta) return;
      ta.value = text; ta.focus(); this.astAutoGrow(ta);
    },
    /** Cap composer at ~6 lines so the message log keeps the panel. */
    astComposeMaxH() { return 140; },
    astComposeCollapsedH() { return 44; }, // ~2 lines
    astComposeEmptyIsh(ta) {
      const text = String(ta?.value || "");
      if (!text.trim()) return true;
      // short enough that 2 lines still show it without feeling "draft-expanded"
      return text.length < 48 && !text.includes("\n");
    },
    astAutoGrow(ta) {
      if (!ta) return;
      const focused = (typeof document !== "undefined" && document.activeElement === ta);
      const emptyIsh = this.astComposeEmptyIsh(ta);
      const maxH = (!focused && emptyIsh) ? this.astComposeCollapsedH() : this.astComposeMaxH();
      ta.style.height = "0px";
      ta.style.minHeight = "0";
      const contentHeight = ta.scrollHeight;
      const height = Math.min(maxH, Math.max(this.astComposeCollapsedH(), contentHeight));
      ta.style.height = height + "px";
      ta.style.maxHeight = this.astComposeMaxH() + "px";
      ta.style.minHeight = this.astComposeCollapsedH() + "px";
      ta.style.overflowY = contentHeight > maxH ? "auto" : "hidden";
    },
    astCopy(text) { navigator.clipboard?.writeText(text); this.toast(T("Скопировано")); },
    astInsertPrompt(text, generate) {
      const i = this.sel >= 0 && this.seg(this.sel) ? this.sel : 0;
      if (!this.seg(i)) { this.toast(T("Нет отрезка — добавьте отрезок на таймлайн"), true); return; }
      const clean = astPromptOf(text);   // v6m: only the H3 prompt block, not the advice around it
      this.mutate((p) => { p.segments[i].prompt = clean; });
      this.toast(T("Промпт вставлен в отрезок {0}", i + 1));
      if (generate) { this.closeAssist(); this.generate({ upto: i, only: i }); }
    },
    renderAssist() {
      if (this.tool !== "assist") return;
      this.renderLeft();
    },
    renderAssistHead() { if (this.tool === "assist") this.renderLeft(); },
    renderAssistSettings() { if (this.tool === "assist") this.renderLeft(); },
    astStatusView() {
      const st = this._ast?.status || { state: "idle" }, cfg = this.p.assistant.cfg;
      const model = (cfg.backend === "comfy" ? cfg.comfy_encoder : cfg.api_model || "").trim();
      if (st.state === "connected") {
        const text = model || T("API подключён");
        return { cls: "ok", text, tip: text };
      }
      if (st.state === "checking") return { cls: "busy", text: T("Проверка API…"), tip: T("Проверка API…") };
      if (st.state === "launching") return { cls: "busy", text: T("Запускаю модель…"), tip: T("API не отвечал — запускаю сервер модели по команде из настроек") };
      if (st.state === "error") return { cls: "err", text: T("Нет соединения"), tip: st.error || T("Нет соединения") };
      return { cls: "", text: T("API не проверен"), tip: T("Настройки ассистента") };
    },
    /** Native H3 left-panel tool (chat or settings view). */
    renderAssistPanel(L) {
      if (!document.getElementById("h3l-ast-style")) document.head.append(h("style", { id: "h3l-ast-style" }, ASSIST_CSS));
      if (!this._ast) {
        this._ast = { el: null, busy: false, abort: null, status: { state: "idle", models: [], error: "" }, setOpen: false,
          setTab: "connection", editPreset: "", presetDraft: null, sideOpen: false, connectSeq: 0,
          uploads: [], uploading: false, styleQuery: "", styleCategory: "all", styleDraft: null, drafts: this.astLoadDrafts(), launcher: null };
        this.astLauncherLoad();   // v6n: is the on-demand launcher set (server-side)?
      } else if (!this._ast.drafts) this._ast.drafts = this.astLoadDrafts();
      this.astCaptureDraft();
      if (!this.astPreset()) this.astSet((a) => { a.preset = "chat"; });
      if (this._ast.setOpen) return this.renderAssistSettingsView(L);
      const panel = h("div", { class: "h3l-ast-panel" },
        h("div", { class: "h3l-ph" }, h("h3", null, T("Ассистент")), this.astTitleControls()),
        this.astModeRow(),
        this.astHistoryRow(),
        h("div", { class: "h3l-scroll" }, this.astMain()),
        this.astComposer());
      this._ast.el = panel;
      try { L.scrollTop = 0; L.scrollLeft = 0; } catch {}
      L.append(panel);
      const log = panel.querySelector(".h3l-ast-log"); if (log) log.scrollTop = log.scrollHeight;
    },
    renderAssistSettingsView(L) {
      const A = this._ast;
      const close = () => { A.setOpen = false; A.styleDraft = null; this.renderLeft(); };
      const tab = (key, label) => h("div", { class: "h3l-settab" + (A.setTab === key ? " on" : ""), onclick: () => {
        A.setTab = key;
        if (key === "presets" && !A.presetDraft) {
          const p = this.astPreset() || BUILTINS[0];
          A.editPreset = p.id; A.presetDraft = clone(p);
        }
        this.renderLeft();
      } }, label);
      const body = A.setTab === "connection" ? h("div", { class: "h3l-ast-conn-wrap" }, this.astSetConnection(), this.astLauncherCard())
        : A.setTab === "presets" ? this.astSetPresets()
        : A.setTab === "styles" ? this.astSetStyles()
        : A.setTab === "generation" ? this.astSetGeneration()
        : this.astSetContext();
      const panel = h("div", { class: "h3l-ast-panel h3l-ast-settings" },
        h("div", { class: "h3l-ph" },
          h("button", { class: "h3l-btn sm icon", title: T("Назад"), onclick: close }, "←"),
          h("h3", null, T("Настройки ассистента"))),
        h("div", { class: "h3l-settabs" }, tab("connection", T("Подключение")), tab("presets", T("Пресеты")), tab("styles", T("Стили")), tab("generation", T("Генерация")), tab("context", T("Контекст"))),
        h("div", { class: "h3l-scroll h3l-setbody" }, body));
      this._ast.el = panel;
      try { L.scrollTop = 0; L.scrollLeft = 0; } catch {}
      L.append(panel);
    },
    astTitleControls() {
      const st = this.astStatusView();
      return h("div", { class: "h3l-ast-titlerow" },
        h("button", {
          type: "button",
          class: "h3l-ast-status " + st.cls,
          title: st.tip || st.text,
          "aria-label": st.tip || st.text,
          onclick: () => this.astOpenSettings("connection"),
        }, h("i", { class: "h3l-ast-dot", "aria-hidden": "true" }), h("span", null, st.text)),
        h("button", {
          type: "button",
          class: "h3l-btn sm icon h3l-ast-gear",
          title: T("Настройки ассистента"),
          "aria-label": T("Настройки ассистента"),
          html: ICON.settings,
          onclick: () => this.astOpenSettings("connection"),
        }));
    },
    astHead() { return this.astTitleControls(); },
    astModeRow() {
      const active = this.p.assistant.preset || "chat";
      const groups = [
        { label: T("Основные режимы"), options: BUILTINS.map((p) => ({ value: p.id, label: T(p.name) })) },
      ];
      if (this.p.assistant.presets.length) {
        groups.push({ label: T("Мои пресеты"), options: this.p.assistant.presets.map((p) => ({ value: p.id, label: p.name })) });
      }
      const sel = this.themedSelect({
        value: active, groups,
        title: T("Режим ассистента: под какую задачу писать промпт"),
        className: "h3l-ast-mode",
        onChange: (v) => this.astApplyPreset(v),
      });
      return h("div", { class: "h3l-ast-moderow" },
        h("span", { class: "h3l-lbl" }, T("Режим")),
        sel);
    },
    astContextCard() { return null; },
    /** Compact neighbor pill for the composer toolbar (off by default via normalize). */
    astNeighPill() {
      const on = !!this.p.assistant.cfg.ctx_neighbours;
      return h("button", {
        type: "button",
        class: "h3l-pill h3l-ast-neighpill" + (on ? " on" : ""),
        title: T("Соседние отрезки: промпты и референсы предыдущего и следующего — удобно при продлении клипа."),
        "aria-label": T("Соседние отрезки"),
        "aria-pressed": on ? "true" : "false",
        onclick: () => { this.astApplyCfg({ ctx_neighbours: !on }); this.astPaintComposer(); },
      }, "⟷");
    },
    astStylesRow() { return null; },
    astToggleStyle(sid) {
      const cur = new Set(this.p.assistant.cfg.styles || []);
      if (cur.has(sid)) cur.delete(sid); else cur.add(sid);
      this.astApplyCfg({ styles: [...cur] });
      this.astPaintComposer();
      if (this._ast?.setOpen) this.astPaintStyleList();
    },
    astSysCollapsible() { return null; },
    astHistoryRow() {
      const chats = this.p.assistant.chats || [], active = this.p.assistant.active;
      const sel = this.themedSelect({
        value: active || "",
        sm: true,
        title: T("Диалог с ассистентом"),
        emptyLabel: T("Новый диалог"),
        options: chats.length
          ? chats.map((c) => ({ value: c.id, label: c.title || T("Диалог") }))
          : [{ value: "", label: T("Новый диалог"), dis: true }],
        onChange: (v) => { if (v) this.astSelectChat(v); },
      });
      return h("div", { class: "h3l-ast-histrow" },
        h("span", { class: "h3l-lbl" }, T("Диалог")),
        sel,
        h("div", { class: "h3l-ast-histacts" },
          h("button", { class: "h3l-btn sm icon", title: T("Новый чат"), "aria-label": T("Новый чат"), html: ICON.plus, onclick: () => this.astNewChat() }),
          h("button", { class: "h3l-btn sm icon", title: T("Показать версии промпта этого чата"), "aria-label": T("Версии"), html: ICON.copy, onclick: () => this.astShowVersions() }),
          h("button", { class: "h3l-btn sm icon", title: T("Перевести последний ответ ассистента на русский (кратко)"), "aria-label": T("Перевод"), onclick: () => this.astTranslateLast() }, "あ")));
    },
    astBody() { return this.astMain(); },
    astStudioRail() { return null; },
    astAutofillBrief() {},
    async astTranslateLast() {
      const chat = this.astChat(); const last = [...(chat?.msgs || [])].reverse().find((m) => m.role === "assistant" && m.text?.trim());
      if (!last) { this.toast(T("Нет ответа для перевода"), true); return; }
      const ta = this._ast?.el.querySelector(".h3l-ast-inputbox textarea, textarea.h3l-ast-input"); if (!ta) return;
      ta.value = T("Переведи на русский кратко, без правок смысла:\n\n") + last.text.trim();
      this.astAutoGrow(ta); ta.focus();
      this.toast(T("Запрос перевода в поле ввода — нажмите Отправить"));
    },
    astShowVersions() {
      const chat = this.astChat();
      const vers = (chat?.msgs || []).filter((m) => m.role === "assistant" && m.text?.trim());
      if (vers.length < 1) { this.toast(T("Пока нет версий промпта"), true); return; }
      const a = vers[vers.length - 1]?.text || "", b = vers[vers.length - 2]?.text || "";
      const body = h("div", { class: "h3l-ast-diff" },
        h("div", { class: "h3l-lbl" }, T("Версия {0} (последняя)", vers.length)),
        h("pre", { class: "h3l-note" }, a),
        b ? h("div", { class: "h3l-lbl" }, T("Предыдущая · простой diff")) : null,
        b ? h("pre", { class: "h3l-note" }, this.astSimpleDiff(b, a)) : h("div", { class: "h3l-note" }, T("Это первая версия в чате")));
      const close = () => modal.remove();
      const modal = h("div", { class: "h3l-modal" }, h("div", { class: "h3l-save h3l-glass" },
        h("div", { class: "hd" }, h("b", null, T("Версии промпта")), h("div", { class: "grow" }), h("button", { class: "h3l-btn sm icon", onclick: close }, "✕")),
        body,
        h("div", { class: "h3l-row", style: { justifyContent: "flex-end" } },
          h("button", { class: "h3l-btn sm primary", onclick: () => { this.astInsertPrompt(a, false); close(); } }, T("Вставить последнюю")),
          h("button", { class: "h3l-btn sm", onclick: close }, T("Закрыть")))));
      modal.addEventListener("pointerdown", (e) => { if (e.target === modal) close(); });
      document.body.append(modal);
    },
    astSimpleDiff(oldT, newT) {
      const oa = oldT.split(/\s+/), na = newT.split(/\s+/);
      const os = new Set(oa);
      return na.map((w) => (os.has(w) ? w : `⟦${w}⟧`)).join(" ");
    },
    astChatsSide() { return null; },
    astMain() {
      const chat = this.astChat(), preset = this.astPresetView(this.astPreset() || BUILTINS[0]);
      return h("div", { class: "h3l-ast-main" },
        h("div", { class: "h3l-ast-log" }, chat?.msgs.length ? chat.msgs.map((m, i, all) => this.astMessage(m, i === all.length - 1 && this._ast.busy)) : this.astEmpty(preset)));
    },
    astEmpty(preset) {
      return h("div", { class: "h3l-ast-empty" },
        h("p", { class: "h3l-ast-emptyblurb" },
          [T("Ассистент видит текущий отрезок, референсы и выбранный режим."),
            T("Опишите сцену или задайте вопрос ниже."),
            T("Стили — через «＋ Стили».")].join("\n")));
    },
    astSuggestBlock() { return null; },
    astMessage(m, pending) {
      const user = m.role === "user";
      const stats = !user && m.stats ? h("div", { class: "h3l-note" },
        T("{0} → {1} ток.", m.stats.prompt, m.stats.completion),
        m.stats.tps ? " · " + T("{0} ток/с", m.stats.tps) : "",
        m.stats.ttft != null ? " · " + T("TTFT {0} с", m.stats.ttft) : "",
        m.stats.elapsed ? " · " + T("{0} с", m.stats.elapsed) : "",
        m.stats.finish === "length" ? " · " + T("Ответ обрезан по лимиту токенов") : "") : null;
      const acts = !user && m.text ? h("div", { class: "h3l-row" },
        h("button", { class: "h3l-btn sm", onclick: () => this.astCopy(m.text) }, T("Копировать")),
        h("button", { class: "h3l-btn sm", onclick: () => this.astInsertPrompt(m.text, false) }, T("Применить к отрезку")),
        h("button", { class: "h3l-btn sm", onclick: () => this.astInsertPrompt(m.text, true) }, T("Вставить и сгенерировать"))) : null;
      return h("div", { class: "h3l-card h3l-glass h3l-ast-msg" + (user ? " user" : "") + (pending ? " pending" : "") },
        h("div", { class: "h3l-card-h" }, h("h4", null, user ? T("Вы") : "H3")),
        h("div", { class: "h3l-ast-content" },
          !user && m.reasoning && this.p.assistant.cfg.show_reasoning !== false ? this.astReasoning(m.reasoning, pending && !m.text) : null,
          user
            ? h("div", { class: "h3l-ast-bubble tx plain" }, m.text)
            : h("div", { class: "h3l-ast-bubble tx", dataset: { mdRaw: m.text || "" }, html: astMd(m.text) }),
          stats, acts));
    },
    astComposer() {
      const A = this._ast, cfg = this.p.assistant.cfg;
      const ta = h("textarea", { class: "h3l-ta h3l-ast-input", rows: "2",
        placeholder: T("Опишите сцену или задайте вопрос…"),
        title: T("Enter / Ctrl+Enter — отправить · Shift+Enter — новая строка"), spellcheck: "false" });
      const draft = A.drafts?.[this.astDraftId()];
      if (draft?.text) {
        ta.value = draft.text;
        if (draft.height) { const maxH = this.astComposeMaxH(); ta.style.height = Math.max(44, Math.min(maxH, draft.height)) + "px"; ta.style.maxHeight = maxH + "px"; }
      }
      ta.addEventListener("input", () => { this.astAutoGrow(ta); this.astRememberDraft(ta); });
      ta.addEventListener("focus", () => this.astAutoGrow(ta));
      ta.addEventListener("blur", () => { this.astAutoGrow(ta); this.astRememberDraft(ta); });
      ta.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key !== "Enter" || e.isComposing || e.keyCode === 229) return;
        if (e.shiftKey && !e.ctrlKey && !e.metaKey) return; // newline
        e.preventDefault();
        if (!this._ast?.busy) this.astSend();
      });
      queueMicrotask(() => this.astAutoGrow(ta));
      const file = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp", multiple: true, style: "display:none" });
      file.onchange = () => { this.astAddImages([...file.files]); file.value = ""; };
      const send = A.busy
        ? h("button", { class: "h3l-btn sm danger is-stop h3l-ast-send", html: ICON.stop + `<span>${T("Стоп")}</span>`, title: T("Остановить ответ"), "aria-label": T("Остановить ответ"), onclick: () => this.astStop() })
        : h("button", { class: "h3l-btn sm primary h3l-ast-send", disabled: A.uploading || undefined, html: `<span>${A.uploading ? T("Загрузка…") : T("Отправить")}</span>`, onclick: () => this.astSend() });
      const styles = this.astStyles().filter((s) => cfg.styles.includes(s.id));
      const styleLab = styles.length ? T("＋ Стили ·{0}", styles.length) : T("＋ Стили");
      const styleTitle = styles.length
        ? T("Выбрать стили промпта") + " — " + styles.map((s) => this.astStyleName(s)).join(", ")
        : T("Выбрать стили промпта");
      const tools = h("div", { class: "h3l-ast-tools" },
        h("button", { class: "h3l-btn sm icon", title: T("Прикрепить изображения"), disabled: A.busy || A.uploading || undefined, html: ICON.upload, onclick: () => file.click() }),
        h("button", { class: "h3l-pill" + (styles.length ? " on" : ""), title: styleTitle, onclick: () => this.astOpenSettings("styles") }, styleLab),
        this.astNeighPill());
      const compose = h("div", { class: "h3l-ast-compose" },
        A.uploads.length ? h("div", { class: "h3l-ast-uploads" }, A.uploads.map((u, i) => h("span", { class: "h3l-chip" },
          h("span", { title: u.label }, u.label),
          h("button", { class: "h3l-btn sm icon", title: T("Убрать изображение"), onclick: () => { A.uploads.splice(i, 1); this.astPaintComposer(); } }, "×")))) : null,
        ta,
        h("div", { class: "h3l-ast-toolbar" }, tools, send),
        file);
      compose.addEventListener("dragover", (e) => { if (e.dataTransfer?.files?.length) e.preventDefault(); });
      compose.addEventListener("drop", (e) => { const files = [...(e.dataTransfer?.files || [])]; if (files.length) { e.preventDefault(); this.astAddImages(files); } });
      return compose;
    },
    astPaintComposer() {
      const old = this._ast?.el?.querySelector(".h3l-ast-compose"); if (!old) return;
      const input = old.querySelector("textarea"), text = input?.value || "", focused = document.activeElement === input;
      if (input) this.astRememberDraft(input);
      old.replaceWith(this.astComposer());
      const next = this._ast.el.querySelector(".h3l-ast-compose textarea");
      if (next && text) { next.value = text; this.astAutoGrow(next); this.astRememberDraft(next); }
      if (next && focused) next.focus();
    },
    astSettings() { return null; },
    astConnectionState() {
      const st = this._ast.status;
      const native = this.p.assistant.cfg.backend === "comfy";
      const title = st.state === "connected" ? (native ? T("Энкодер ComfyUI доступен") : T("Подключено к API")) : st.state === "launching" ? T("Запускаю модель…") : st.state === "checking" ? T("Проверяем соединение…") : st.state === "error" ? T("Не удалось подключиться") : T("Соединение ещё не проверено");
      const detail = st.state === "connected" ? T("Список моделей получен: {0}", st.models.length) : st.error || (native
        ? T("Нажмите «Обновить», чтобы увидеть установленные текстовые энкодеры ComfyUI.")
        : T("Нажмите «Подключить». Адрес и ключ будут проверены через GET /models."));
      const cls = st.state === "error" ? "warn" : st.state === "connected" ? "ok" : "";
      return h("div", { class: "h3l-note h3l-ast-conn" + (cls ? " " + cls : "") }, h("b", null, title), h("div", null, detail));
    },
    astSetConnection() {
      const cfg = this.p.assistant.cfg, st = this._ast.status;
      const backendSelect = this.themedSelect({ value: cfg.backend || "api",
        options: [{ value: "api", label: T("API-сервер (LM Studio, Ollama...)") },
          { value: "comfy", label: T("Текстовый энкодер ComfyUI (Gemma)") }],
        onChange: (v) => { this.astApplyCfg({ backend: v }); this._ast.status = { state: "idle", models: [], error: "" };
          this.renderAssistSettings(); this.renderAssistHead(); } });
      const engineField = this.field(T("Источник ответов"), backendSelect);
      if (cfg.backend === "comfy") {
        const models = st.models || [], options = [
          { value: "", label: models.length ? T("— выберите энкодер —") : T("— обновите список —") },
          ...models.map((name) => ({ value: name, label: name })) ];
        if (cfg.comfy_encoder && !models.includes(cfg.comfy_encoder))
          options.push({ value: cfg.comfy_encoder, label: cfg.comfy_encoder });
        const encoder = this.themedSelect({ value: cfg.comfy_encoder || "", options,
          onChange: (v) => { this.astApplyCfg({ comfy_encoder: v }); this.renderAssistHead(); } });
        return h("div", { class: "h3l-card h3l-glass h3l-insp-block" },
          h("div", { class: "h3l-card-h" }, h("h4", null, T("Текстовые энкодеры ComfyUI"))),
          engineField,
          h("div", { class: "h3l-note" }, T("Gemma H3 PE переписывает промпты через TextGenerateV2. Основной энкодер Qwen3VL для MiniMax H3 не меняется. Видеогенерация и ассистент не используют VRAM одновременно; на слабых видеокартах лучше выбрать компактную модель.")),
          this.astConnectionState(),
          h("div", null, h("div", { class: "h3l-lbl" }, T("Текстовый энкодер")),
            h("div", { class: "h3l-row" }, encoder,
              h("button", { class: "h3l-btn sm", disabled: st.state === "checking" || undefined,
                onclick: () => this.astConnect() }, T("Обновить")))),
          h("button", { class: "h3l-btn primary", disabled: st.state === "checking" || undefined,
            onclick: () => this.astConnect() }, T("Подключить")),
          h("div", { class: "h3l-note" }, T("До 4 изображений по 768 px за запрос. Загрузка Gemma может занять время; после ответа VRAM освобождается. Режим API остаётся доступным.")));
      }
      const locked = forcedConn();
      const base = h("input", { class: "h3l-in", type: "text", inputmode: "url", value: cfg.api_base, placeholder: "http://127.0.0.1:1234/v1", spellcheck: "false", "data-ast-cfg": "api_base", autocomplete: "off", disabled: locked.api_base !== undefined || undefined });
      base.oninput = () => this.astText("api_base", base, true);
      const key = h("input", { class: "h3l-in", type: "password", value: cfg.api_key, placeholder: "sk-…", autocomplete: "off", spellcheck: "false", "data-ast-cfg": "api_key", disabled: locked.api_key !== undefined || undefined });
      key.oninput = () => this.astText("api_key", key, true);
      const show = h("button", { class: "h3l-btn sm", type: "button", onclick: () => { key.type = key.type === "password" ? "text" : "password"; show.textContent = key.type === "password" ? T("Показать") : T("Скрыть"); } }, T("Показать"));
      const models = st.models || [];
      const modelOpts = [
        { value: "", label: models.length ? T("— выберите модель —") : T("— сначала подключитесь —") },
        ...models.map((m) => ({ value: m, label: m })),
      ];
      if (cfg.api_model && !models.includes(cfg.api_model)) modelOpts.push({ value: cfg.api_model, label: cfg.api_model });
      const model = this.themedSelect({
        value: cfg.api_model || "",
        options: modelOpts,
        emptyLabel: models.length ? T("— выберите модель —") : T("— сначала подключитесь —"),
        onChange: (v) => { this.astApplyCfg({ api_model: v }); this.renderAssistHead(); },
      });
      const timeout = h("input", { class: "h3l-in", type: "number", value: cfg.stream_timeout, min: 30, max: 3600, step: 30 });
      timeout.onchange = () => this.astApplyCfg({ stream_timeout: Math.max(30, Math.min(3600, Number(timeout.value) || 600)) });
      const endpoint = h("input", { class: "h3l-in", value: cfg.unload_endpoint, placeholder: "/api/v1/models/unload", spellcheck: "false", "data-ast-cfg": "unload_endpoint" });
      endpoint.oninput = () => this.astText("unload_endpoint", endpoint);
      return h("div", { class: "h3l-card h3l-glass h3l-insp-block" },
        h("div", { class: "h3l-card-h" }, h("h4", null, T("OpenAI-совместимый API"))),
        h("div", { class: "h3l-note" }, T("Поддерживаются LM Studio, Ollama, llama-server, vLLM, OpenAI и другие серверы с endpoints /models и /chat/completions.")),
        Object.keys(locked).length ? h("div", { class: "h3l-note" },
          T("Задано параметрами запуска ComfyUI: {0}. Эти значения главнее проекта и браузера, здесь их не изменить.", Object.keys(locked).join(", "))) : null,
        engineField,
        this.astConnectionState(),
        this.field(T("Адрес API"), base),
        h("div", null, h("div", { class: "h3l-lbl" }, T("Ключ API")), h("div", { class: "h3l-row" }, key, show), h("div", { class: "h3l-note" }, T("Для локальных серверов ключ обычно не нужен. Ключ хранится в данных проекта — не публикуйте проект с секретным ключом."))),
        h("div", null, h("div", { class: "h3l-lbl" }, T("Запомнить для всех проектов")),
          h("div", { class: "h3l-row" },
            h("button", { class: "h3l-btn sm", type: "button", onclick: () => this.astConnRememberNow() }, T("Запомнить адрес и ключ")),
            h("button", { class: "h3l-btn sm", type: "button", onclick: () => this.astConnForgetNow() }, T("Забыть"))),
          h("div", { class: "h3l-note" }, describeConn(storedConn())
            ? T("Запомнено в этом браузере: {0}. Открывая другой или новый проект, ассистент подставит эти адрес, ключ и модель.", describeConn(storedConn()))
            : T("Пока ничего не запомнено. Нажмите «Запомнить адрес и ключ» — и новые проекты будут открываться с этим адресом и моделью (ключ лежит только в этом браузере)."))),
        h("div", null, h("div", { class: "h3l-lbl" }, T("Модель")), h("div", { class: "h3l-row" }, model,
          h("button", { class: "h3l-btn sm", disabled: st.state === "checking" || undefined, onclick: () => this.astConnect() }, st.state === "checking" ? T("Обновление…") : T("Обновить")))),
        h("div", { class: "h3l-grid2" }, this.field(T("Таймаут ответа, сек"), timeout), this.field(T("Endpoint выгрузки (необязательно)"), endpoint)),
        h("div", { class: "h3l-row" },
          h("button", { class: "h3l-btn primary", disabled: st.state === "checking" || undefined, onclick: () => this.astConnect() }, st.state === "checking" ? T("Подключение…") : T("Подключить")),
          h("button", { class: "h3l-btn", disabled: !cfg.api_model || this._ast.busy || this._ast.unloading || undefined,
            title: T("Выгрузить модель LLM из памяти сервера"), onclick: () => this.astUnload() }, this._ast.unloading ? T("Выгрузка…") : T("Выгрузить LLM"))),
        h("div", { class: "h3l-note" }, T("Адрес должен включать /v1, если этого требует сервер. Можно вставить полный /chat/completions — путь будет приведён автоматически.")));
    },
    astSamplingControls(cfg, onSample, onTokens, disabled = false) {
      const key = cfg.thinking ? "thinking" : "plain", profile = cfg.sampling[key];
      const num = (name, label, step, min, max) => {
        const e = h("input", { class: "h3l-in", type: "number", value: profile[name], step, min, max, disabled: disabled || undefined });
        e.onchange = () => onSample({ ...profile, [name]: Math.max(min, Math.min(max, Number(e.value) || 0)) });
        return this.field(label, e);
      };
      const tokens = h("input", { class: "h3l-in", type: "number", value: cfg.max_tokens, step: 256, min: 16, max: 32768, disabled: disabled || undefined });
      tokens.onchange = () => onTokens(Math.max(16, Math.min(32768, Number(tokens.value) || 16)));
      return h("div", null,
        h("div", { class: "h3l-lbl" }, cfg.thinking ? T("Параметры режима мышления") : T("Параметры обычного режима")),
        h("div", { class: "h3l-note" }, T("Два профиля хранятся независимо: переключение мышления не изменяет их значения.")),
        h("div", { class: "h3l-grid3" },
          num("temperature", T("Температура"), 0.05, 0, 2), num("top_p", "Top P", 0.05, 0, 1), num("top_k", "Top K", 1, 0, 200)),
        h("div", { class: "h3l-grid3" },
          num("min_p", "Min P", 0.01, 0, 1), num("presence_penalty", "Presence Penalty", 0.1, -2, 2), num("repetition_penalty", "Repetition Penalty", 0.05, 0, 2)),
        this.field(T("Макс. токенов"), tokens));
    },
    astSetPresets() {
      const A = this._ast, d = A.presetDraft;
      const item = (p) => h("button", { class: "h3l-btn sm" + (A.editPreset === p.id ? " primary" : ""), style: "justify-content:flex-start;width:100%", onclick: () => this.astEditPreset(p.id) },
        T(p.name));
      if (!d) return h("div", { class: "h3l-note" }, T("Выберите пресет"));
      d.cfg = C.normalizeAssistCfg(d.cfg);
      const builtin = BUILTINS.some((p) => p.id === d.id);
      const name = h("input", { class: "h3l-in", value: d.name });
      name.oninput = () => this.astPresetDraftValue("name", name.value);
      const mode = this.themedSelect({
        value: d.cfg.mode,
        options: Object.entries(MODE_NAMES).map(([k, v]) => ({ value: k, label: T(v) })),
        onChange: (v) => this.astPresetDraftValue("mode", v),
      });
      const sys = h("textarea", { class: "h3l-ta", value: d.cfg.sys || "", spellcheck: "false" });
      sys.oninput = () => this.astPresetDraftValue("sys", sys.value);
      return h("div", null,
        h("div", { class: "h3l-card h3l-glass h3l-insp-block" },
          h("div", { class: "h3l-card-h" }, h("h4", null, T("Пресеты"))),
          h("div", { class: "h3l-ast-presetlist" }, BUILTINS.map(item), this.p.assistant.presets.map(item)),
          h("button", { class: "h3l-btn sm", style: "width:100%;justify-content:center;margin-top:8px", onclick: () => this.astNewPreset() }, T("＋ Новый пресет"))),
        h("div", { class: "h3l-card h3l-glass h3l-insp-block" },
          h("div", { class: "h3l-card-h" }, h("h4", null, builtin ? T("Встроенный режим") : T("Редактор пресета"))),
          h("div", { class: "h3l-note" }, builtin ? T("Измените поля черновика и нажмите «Сохранить как копию». Стандартный режим останется без изменений.") : T("Настройте собственный сценарий работы ассистента.")),
          h("div", { class: "h3l-grid2" }, this.field(T("Название"), name), this.field(T("Режим"), mode)),
          h("div", null, h("div", { class: "h3l-lbl" }, T("Системный промпт")), sys),
          this.toggle(T("Режим мышления"), !!d.cfg.thinking, (v) => { d.cfg.thinking = !!v; this.renderAssistSettings(); }, T("Включать рассуждения модели и использовать отдельный профиль генерации.")),
          this.astSamplingControls(d.cfg,
            (profile) => { d.cfg.sampling = { ...d.cfg.sampling, [d.cfg.thinking ? "thinking" : "plain"]: profile }; },
            (value) => { d.cfg.max_tokens = value; }),
          h("div", { class: "h3l-row" },
            h("button", { class: "h3l-btn primary", onclick: () => this.astSavePreset() }, builtin ? T("Сохранить как копию") : T("Сохранить пресет")),
            h("button", { class: "h3l-btn", onclick: () => this.astApplyPreset(d.id || this.p.assistant.preset) }, T("Применить")),
            !builtin && d.id ? h("button", { class: "h3l-btn danger", onclick: () => this.astDeletePreset(d.id) }, T("Удалить")) : null)));
    },
    /** v6m: inline SVG icons (the old glyphs ◫ ⌾ ▣ … are tofu in Windows fonts). */
    astStyleIcon(style) {
      const P = {
        camera: '<path d="M4 7h3l1.5-2h7L17 7h3v12H4z"/><circle cx="12" cy="13" r="3.5"/>',
        clapperboard: '<path d="M4 10h16v9H4z"/><path d="M4 10l1.5-5 15 2-1 3"/><path d="M9 5.6l-1.5 4.3M14 6.3l-1.4 3.7"/>',
        film: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 4v16M16 4v16M4 8h4M4 12h4M4 16h4M16 8h4M16 12h4M16 16h4"/>',
        image: '<rect x="4" y="5" width="16" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M5 17l5-5 4 4 2-2 3 3"/>',
        sparkles: '<path d="M12 4l1.8 5.2L19 11l-5.2 1.8L12 18l-1.8-5.2L5 11l5.2-1.8z"/>',
        wand: '<path d="M5 19L15 9"/><path d="M15 4v3M15 11v3M11.5 7.5h-2M20.5 7.5h-2M17.5 5l1.5-1.5M17.5 10l1.5 1.5"/>',
      };
      const el = document.createElement("span");
      el.className = "h3l-ast-styleico-svg";
      el.innerHTML = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[style.icon] || P.sparkles}</svg>`;
      return el;
    },
    /** v6m: the name without its leading symbol glyph («◫ 16mm Gritty Film» → «16mm Gritty Film»): Windows fonts
     *  have no glyph for most of them (tofu ▯); the icon is drawn as SVG instead. */
    astStyleName(style) { return String(style?.name || "").replace(/^[^\p{L}\p{N}]+/u, "").trim() || String(style?.name || ""); },
    astCatLabel(c) {
      if (!c || c === "other") return T("Другое");
      return c;
    },
    astStyleList() {
      const A = this._ast, cfg = this.p.assistant.cfg, query = A.styleQuery.trim().toLowerCase();
      const styles = this.astStyles().filter((s) => (A.styleCategory === "all" || String(s.category || "other") === A.styleCategory) &&
        (!query || `${s.name} ${s.description || ""} ${s.category || ""}`.toLowerCase().includes(query)));
      return h("div", { class: "h3l-ast-stylelist" }, styles.length ? styles.map((style) => {
        const on = cfg.styles.includes(style.id);
        return h("div", { class: "h3l-card h3l-glass h3l-ast-stylecard" + (on ? " on" : ""), role: "button", tabindex: "0",
          "aria-pressed": on ? "true" : "false",
          onclick: () => this.astToggleStyle(style.id),
          onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); this.astToggleStyle(style.id); } } },
          h("div", { class: "h3l-ast-stylecard-hd" },   // v6m: the «selected» check sits left of the icon — never under ✎ / ×
            on ? h("span", { class: "h3l-ast-stylecheck", "aria-hidden": "true", html: '<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 8.5l3 3 6-7"/></svg>' }) : null,
            h("span", { class: "h3l-ast-styleico" }, this.astStyleIcon(style))),
          h("div", { class: "h3l-ast-styleops" },
            h("button", { class: "h3l-btn sm icon", title: T("Редактировать стиль"), onclick: (e) => { e.stopPropagation(); this.astEditStyle(style.id); } }, "✎"),
            h("button", { class: "h3l-btn sm icon", title: T("Удалить стиль"), onclick: (e) => { e.stopPropagation(); this.astDeleteStyle(style.id); } }, "×")),
          h("b", { class: "h3l-ast-stylename", title: this.astStyleName(style) }, this.astStyleName(style)),
          h("div", { class: "h3l-note h3l-ast-styledesc" }, style.description || T("Без описания")));
      }) : h("div", { class: "h3l-note" }, T("Ничего не найдено")));
    },
    astPaintStyleList() {
      const A = this._ast; if (!A?.el) return;
      A.el.querySelector(".h3l-ast-stylelist")?.replaceWith(this.astStyleList());
      const count = A.el.querySelector(".h3l-ast-stylecount"); if (count) count.textContent = T("Выбрано: {0}", this.p.assistant.cfg.styles.length);
    },
    astEditStyle(sid = "") {
      const style = this.astStyles().find((s) => s.id === sid);
      this._ast.styleDraft = style ? clone(style) : { id: "", name: "", description: "", category: T("Мои стили"), icon: "sparkles", tone: "violet", priority: 50, instructions: [], custom: true };
      this.renderAssistSettings();
    },
    astSaveStyle() {
      const A = this._ast, d = A?.styleDraft; if (!d) return;
      const instructions = (Array.isArray(d.instructions) ? d.instructions : String(d.instructions || "").split("\n")).map((x) => String(x).trim()).filter(Boolean);
      if (!d.name.trim()) { this.toast(T("Введите название стиля"), true); return; }
      if (!instructions.length) { this.toast(T("Добавьте хотя бы одну инструкцию"), true); return; }
      const isNew = !d.id, sid = d.id || id("style");
      const saved = { ...clone(d), id: sid, name: d.name.trim(), description: d.description.trim(), category: d.category.trim() || T("Мои стили"),
        priority: Math.max(0, Math.min(100, Number(d.priority) || 0)), instructions, custom: !PROMPT_STYLES.some((s) => s.id === sid) };
      this.astSet((a) => {
        a.style_defs ||= [];
        const at = a.style_defs.findIndex((s) => s.id === sid);
        if (at >= 0) a.style_defs[at] = saved; else a.style_defs.push(saved);
        a.style_deleted = (a.style_deleted || []).filter((x) => x !== sid);
        if (isNew && !a.cfg.styles.includes(sid)) a.cfg.styles.push(sid);
      });
      A.styleDraft = null;
      this.renderAssistSettings(); this.astPaintComposer(); this.toast(T("Стиль сохранён"));
    },
    astDeleteStyle(sid) {
      const style = this.astStyles().find((s) => s.id === sid); if (!style || !confirm(T("Удалить стиль «{0}»?", this.astStyleName(style)))) return;
      this.astSet((a) => {
        a.style_defs = (a.style_defs || []).filter((s) => s.id !== sid);
        if (PROMPT_STYLES.some((s) => s.id === sid)) a.style_deleted = [...new Set([...(a.style_deleted || []), sid])];
        a.cfg.styles = a.cfg.styles.filter((x) => x !== sid);
        for (const preset of a.presets) preset.cfg.styles = preset.cfg.styles.filter((x) => x !== sid);
      });
      if (this._ast.styleDraft?.id === sid) this._ast.styleDraft = null;
      this.renderAssistSettings(); this.astPaintComposer(); this.toast(T("Стиль удалён"));
    },
    astResetStyles() {
      this.astSet((a) => {
        a.style_deleted = [];
        a.style_defs = (a.style_defs || []).filter((s) => s.custom && !PROMPT_STYLES.some((base) => base.id === s.id));
      });
      this.renderAssistSettings(); this.astPaintComposer(); this.toast(T("Стандартные стили восстановлены"));
    },
    astStyleEditor() {
      const d = this._ast.styleDraft;
      const input = (key, type = "text") => {
        const field = h("input", { class: "h3l-in", type, value: d[key], min: type === "number" ? 0 : undefined, max: type === "number" ? 100 : undefined });
        field.oninput = () => { d[key] = field.value; };
        return field;
      };
      const instructions = h("textarea", { class: "h3l-ta", style: "min-height:180px;line-height:1.6", value: (Array.isArray(d.instructions) ? d.instructions : String(d.instructions || "").split("\n")).join("\n"), placeholder: T("По одной инструкции на строку") });
      instructions.oninput = () => { d.instructions = instructions.value; };
      return h("div", { class: "h3l-card h3l-glass h3l-insp-block" },
        h("div", { class: "h3l-card-h" }, h("h4", null, d.id ? T("Редактирование стиля") : T("Новый стиль"))),
        h("div", { class: "h3l-note" }, T("Название и описание помогают выбрать стиль. В готовый системный промпт попадают его инструкции и приоритет.")),
        this.field(T("Название"), input("name")), this.field(T("Описание"), input("description")),
        h("div", { class: "h3l-grid3" }, this.field(T("Категория"), input("category")), this.field(T("Иконка"), input("icon")), this.field(T("Приоритет"), input("priority", "number"))),
        h("div", null, h("div", { class: "h3l-lbl" }, T("Инструкции")), instructions,
          h("div", { class: "h3l-note" }, T("Приоритет 0–100: при конфликте инструкций выше приоритет стиля с большим числом."))),
        h("div", { class: "h3l-row" }, h("button", { class: "h3l-btn primary", onclick: () => this.astSaveStyle() }, T("Сохранить стиль")),
          h("button", { class: "h3l-btn", onclick: () => { this._ast.styleDraft = null; this.renderAssistSettings(); } }, T("Отмена"))));
    },
    astSetStyles() {
      const A = this._ast; if (A.styleDraft) return this.astStyleEditor();
      const search = h("input", { class: "h3l-in", type: "search", value: A.styleQuery, placeholder: T("Поиск стилей…") });
      search.oninput = () => { A.styleQuery = search.value; this.astPaintStyleList(); };
      const all = this.astStyles(), categories = [...new Set(all.map((s) => String(s.category || "other")))].sort();
      const cat = (value, label) => h("div", { class: "h3l-pill" + (A.styleCategory === value ? " on" : ""), onclick: () => { A.styleCategory = value; this.renderAssistSettings(); } }, label);
      const changed = this.p.assistant.style_deleted.length || this.p.assistant.style_defs.some((s) => PROMPT_STYLES.some((base) => base.id === s.id));
      return h("div", { class: "h3l-card h3l-glass h3l-insp-block" },
        h("div", { class: "h3l-card-h" }, h("h4", null, T("Стили генерации промпта"))),
        h("div", { class: "h3l-note" }, T("Создавайте и редактируйте стили. Выбранные стили добавляются в системный промпт в порядке приоритета и сохраняются в пресетах.")),
        search,
        h("div", { class: "h3l-pills wrap" }, cat("all", T("Все стили")), categories.map((c) => cat(c, this.astCatLabel(c)))),
        h("div", { class: "h3l-ast-styletbar" },
          h("span", { class: "h3l-note h3l-ast-stylecount" }, T("Выбрано: {0}", this.p.assistant.cfg.styles.length)),
          h("div", { class: "grow" }),
          h("button", { class: "h3l-btn sm", disabled: !this.p.assistant.cfg.styles.length || undefined, onclick: () => { this.astApplyCfg({ styles: [] }); this.astPaintStyleList(); this.astPaintComposer(); } }, T("Сбросить")),
          changed ? h("button", { class: "h3l-btn sm", onclick: () => this.astResetStyles() }, T("Восстановить")) : null,
          h("button", { class: "h3l-btn sm primary", onclick: () => this.astEditStyle() }, T("＋ Новый"))),
        this.astStyleList());
    },
    astSetGeneration() {
      const cfg = this.p.assistant.cfg;
      const delay = h("input", { class: "h3l-in", type: "number", value: cfg.auto_unload_delay, min: 0, max: 86400, step: 30, disabled: !cfg.auto_unload || undefined });
      delay.onchange = () => { this.astApplyCfg({ auto_unload_delay: Math.max(0, Math.min(86400, Number(delay.value) || 0)) }); this.astScheduleUnload(); };
      return h("div", { class: "h3l-card h3l-glass h3l-insp-block" },
        h("div", { class: "h3l-card-h" }, h("h4", null, T("Параметры текущего чата"))),
        h("div", { class: "h3l-note" }, T("Эти значения применяются сразу. Чтобы сохранить их в пресет, откройте вкладку «Пресеты» и сохраните копию.")),
        this.toggle(T("Режим мышления"), !!cfg.thinking, (v) => { this.astApplyCfg({ thinking: !!v }); this.renderAssistSettings(); }, T("Включать рассуждения модели и использовать отдельный профиль генерации.")),
        this.toggle(T("Показывать размышления"), !!cfg.show_reasoning, (v) => { this.astApplyCfg({ show_reasoning: !!v }); this.renderAssistSettings(); }, T("Показывать reasoning под складной шторкой. Модель продолжит мыслить независимо от отображения.")),
        this.toggle(T("Использовать настройки модели по умолчанию"), !!cfg.engine_defaults, (v) => { this.astApplyCfg({ engine_defaults: !!v }); this.renderAssistSettings(); }, T("Не отправлять параметры сэмплирования и лимит токенов — сервер LLM применит собственные значения.")),
        this.astSamplingControls(cfg,
          (profile) => this.astApplyCfg({ sampling: { ...cfg.sampling, [cfg.thinking ? "thinking" : "plain"]: profile } }),
          (value) => this.astApplyCfg({ max_tokens: value }), cfg.engine_defaults),
        h("div", { class: "h3l-lbl" }, T("Память")),
        this.toggle(T("Выгружать LLM перед видеогенерацией"), !!cfg.unload_on_generate, (v) => { this.astApplyCfg({ unload_on_generate: !!v }); this.renderAssistSettings(); }, T("Освобождать память LLM при каждом запуске H3. Перед запросом к LLM модели ComfyUI выгружаются автоматически.")),
        this.toggle(T("Автовыгрузка после ответа"), !!cfg.auto_unload, (v) => { this.astApplyCfg({ auto_unload: !!v }); if (!v) clearTimeout(this._astUnloadT); this.renderAssistSettings(); }, T("Выгружать LLM после паузы. Новая отправка сбрасывает таймер.")),
        this.field(T("Задержка автовыгрузки, сек"), delay));
    },
    astSetContext() {
      const cfg = this.p.assistant.cfg;
      const sys = h("textarea", { class: "h3l-ta", style: "min-height:210px", value: cfg.sys || "", placeholder: T("Пусто — использовать системный промпт выбранного пресета"), spellcheck: "false" });
      sys.oninput = () => this.astText("sys", sys);
      return h("div", { class: "h3l-card h3l-glass h3l-insp-block" },
        h("div", { class: "h3l-card-h" }, h("h4", null, T("Что ассистент знает о сцене"))),
        h("div", { class: "h3l-note" }, T("Контекст выбранного отрезка (длина, разрешение, fps, промпт, референсы и персонажи) всегда добавляется к системному сообщению.")),
        h("div", { class: "h3l-note" }, T("Референсы и персонажи текущего отрезка включены всегда.")),
        this.toggle(T("Соседние отрезки"), !!cfg.ctx_neighbours, (v) => { this.astApplyCfg({ ctx_neighbours: !!v }); this.renderAssistSettings(); }, T("Промпты и референсы предыдущего и следующего отрезков — удобно при продлении клипа.")),
        h("div", null, h("div", { class: "h3l-lbl" }, T("Системный промпт для этого чата")), sys,
          h("div", { class: "h3l-note" }, T("Переопределение не меняет пресет. Очистите поле, чтобы снова использовать промпт пресета."))),
        h("button", { class: "h3l-btn sm", onclick: () => { this.astApplyCfg({ sys: "" }); this.renderAssistSettings(); } }, T("Сбросить переопределение")));
    },
  });
}
