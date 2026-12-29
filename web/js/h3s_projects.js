import { T } from "./h3s_i18n.js";
// «Проекты»: the open project is autosaved to the project list (output/h3labstudio/_projects) a few seconds
// after every change; open / new / duplicate / rename / delete; zip export (project + assets + generations)
// and import. The live copy of the open project stays in the workflow node as before.
const fmtMB = (b) => (b >= 1073741824 ? (b / 1073741824).toFixed(2) + T(" ГБ") : (b / 1048576).toFixed(1) + T(" МБ"));


// Use ComfyUI's real queue, not the current canvas. A separate node ID prevents
// the open editor from receiving another project's clip results.
const PROJECT_NODES = new Set(["ZL_H3ZeroStudioLab", "ZL_H3StudioLab"]);
const submitting = new Set();

export function projectQueueState(queue) {
  const running = Array.isArray(queue?.queue_running) ? queue.queue_running : [];
  const pending = Array.isArray(queue?.queue_pending) ? [...queue.queue_pending].sort((a,b)=>Number(a[0])-Number(b[0])) : [];
  const projects = new Map();
  const add = (entry, state, position) => {
    for (const n of Object.values(entry?.[2] || {})) {
      if (!PROJECT_NODES.has(n?.class_type)) continue;
      try {
        const raw=n.inputs?.project, p=typeof raw==="string"?JSON.parse(raw):raw;
        if (!p?.id || typeof p.id!=="string") continue;
        if (!projects.has(p.id)) projects.set(p.id,{state,position,promptId:String(entry[1]||""),token:p.run?.client_token||""});
      } catch (_) { /* malformed or wired project input; not a saved-project job */ }
    }
  };
  running.forEach(e=>add(e,"running",0));
  pending.forEach((e,i)=>add(e,"pending",i+1));
  return {projects,busy:running.length>0||pending.length>0};
}


// Attach only completed results from the exact submitted generation inputs.
// Never restore queued prompts/settings over a user's newer edits.
export function mergeQueuedResults(C,p,records) {
  const snapshotKeys=["prompt","refs","refs_manual_order","voice_bindings","cards","frames","overrides","link","upscale","model_preset"];
  const clone=v=>JSON.parse(JSON.stringify(v));
  let count=0;
  for(const rec of (records||[])){
    if(rec.project?.id!==p.id)continue;
    const source=C.normalizeProject(rec.project);
    const sigs={},current={};
    for(const res of (rec.results||[])){
      const i=res.index,k=res.kind,s=p.segments?.[i],orig=source.segments?.[i];
      if(!Number.isInteger(i)||!s||!orig||s.id!==orig.id||s.freeze||s.pin||!res.video||!res.key||!C.RUN_KINDS.includes(k))continue;
      if(s.result?.video)continue; // do not replace an explicitly chosen take
      sigs[k] ||= C.segmentSigs(source,k);
      current[k] ||= C.segmentSigs(p,k);
      const sig=sigs[k][i];
      if(!sig||sig!==current[k][i])continue;
      const result=clone(res);
      s.takes ||= [];
      let take=s.takes.find(t=>t.key===res.key);
      if(!take){
        take={id:"tq_"+res.key,key:res.key,sig,seed:res.seed,created:res.created||Math.floor(Date.now()/1000),
          snap:Object.fromEntries(snapshotKeys.map(key=>[key,clone(orig[key]??null)])),
          psnap:{settings:clone(source.settings),mp:clone(C.segmentPreset(source,i)),prev:i?sigs[k][i-1]:null},result};
        s.takes.push(take);
      }else Object.assign(take,{sig,result});
      s.takes=s.takes.slice(-C.MAX_TAKES);
      s.active_take=take.id;s.result={...result,sig};
      count++;
    }
  }
  return count;
}

export function buildProjectQueuePrompt(C, saved, token) {
  // normalize a detached snapshot only. Never change the current workflow/widget.
  const p=C.normalizeProject(JSON.parse(JSON.stringify(saved)));
  if (!p.id || !p.segments?.length) throw new Error(T("В проекте нет сегментов для генерации"));
  const pp=p.model_presets?.[p.settings?.model_preset];
  if (!pp || !(pp.vae || (pp.base==="checkpoint" && pp.model)))
    throw new Error(T("Для запуска из списка сохраните в проекте пресет с VAE. Подключённые ноды workflow не используются."));
  for(let i=0;i<p.segments.length;i++){
    const pr=C.segmentPreset(p,i);
    if(!pr?.model || !(pr.clip||pr.base==="checkpoint"))
      throw new Error(T("Сегмент {0}: сохраните пресет модели и текстового энкодера.",i+1));
  }
  if ((p.audio?.clips||[]).length && !pp.audio_vae)
    throw new Error(T("Для проекта со звуковой дорожкой укажите Audio VAE в сохранённом пресете."));
  // A full timeline generation, reusing existing takes. Never inherit a stale
  // selected segment, region, export, face or audio operation from the saved copy.
  p.run={operation:"generate",upto:-1,only:-1,kind:"",region:"",client_token:token};
  p.queue_sigs=Object.fromEntries(C.RUN_KINDS.map(k=>[k,C.segmentSigs(p,k)]));
  return {client_id:"h3lab-library-"+token,prompt:{
    ["h3lab-project-"+token]:{class_type:"ZL_H3ZeroStudioLab",inputs:{project:JSON.stringify(p)}}
  }};
}

export function installProjects(Editor, { C, h, ICON }) {
  const fmtDate = (t) => (t ? new Date(t * 1000).toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" }) : "");
  Object.assign(Editor.prototype, {
    projMeta(p = this.p) {
      const items = C.plan(p), frames = items.length ? items[items.length - 1].end : 0;
      const poster = p.segments.map((s) => s.result?.poster).find(Boolean) || null;
      const [w, hh] = C.resolution(p.settings);
      return { name: p.name || T("H3 проект"), seconds: Math.round(frames / C.FPS * 10) / 10, segments: p.segments.length,
        done: p.segments.filter((s) => s.result?.video).length, poster, wh: [w, hh], assets: p.assets.length };
    },
    async projSyncQueued({persist=true,render=true}={}) {
      if(!this.p?.id||this.run?.active||!this.host.get)return 0;
      const pid=this.p.id;
      if(this._queueSync?.pid===pid)return this._queueSync.promise;
      const promise=(async()=>{
        try{
          const rows=await this.host.get("/h3lab/project/queue_results",{id:pid});
          if(this.p?.id!==pid||this.run?.active)return 0;
          const n=mergeQueuedResults(C,this.p,rows);
          if(n){
            this.host.save?.(JSON.stringify(this.p));this.host.onChange?.(this.p);
            if(render&&this.root)this.renderAll();
            if(persist)this.projAutosave();
          }
          return n;
        }catch(e){return 0;}
      })();
      this._queueSync={pid,promise};
      try{return await promise;}finally{if(this._queueSync?.promise===promise)this._queueSync=null;}
    },
    /** Autosave of the open project to the list (debounced; called after every save to the node). */
    projAutosave(now = false) {
      clearTimeout(this._projT);
      const go = async () => {
        if (!this.p?.id || !this.host.call) return;
        if(!this.run?.active)await this.projSyncQueued({persist:false,render:false});
        const json = JSON.stringify(this.p);
        if (json === this._projSaved) return;
        try { await this.host.call("/h3lab/project/save", { project: this.p, meta: this.projMeta() }); this._projSaved = json; this._projAt = Date.now(); }
        catch (e) { console.warn("[H3ZeroStudio] project autosave", e); }
      };
      if (now) return go();
      this._projT = setTimeout(go, 3000);
    },

    async projList(force = false) {
      if (!force && this._projs && Date.now() - this._projs.t < 3000) return this._projs;
      let items = [], err = "";
      try { items = await this.host.get("/h3lab/projects"); } catch (e) { err = e.message || String(e); }
      this._projs = { t: Date.now(), items: items || [], err };
      return this._projs;
    },

    renderProjects(L) {
      const fileIn = h("input", { type: "file", accept: ".zip,application/zip", style: { display: "none" } });
      fileIn.onchange = () => { const f = fileIn.files?.[0]; fileIn.value = ""; if (f) this.projImport(f); };
      const m = this.projMeta();
      const name = h("input", { class: "h3l-in", value: this.p.name || "", title: T("Имя проекта") });
      name.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") name.blur(); });
      name.onchange = () => { const n = name.value.trim() || T("H3 проект"); this.mutate((p) => { p.name = n; }, { render: "light" }); this.projAutosave(true).then(() => this.projFill(true)); };
      const saved = this._projAt ? T("сохранён {0}", new Date(this._projAt).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit", second: "2-digit" })) : T("автосохранение через 3 с после изменений");
      const cur = h("div", { class: "h3l-pcur" },
        h("div", { class: "pv" }, m.poster ? h("img", { src: this.host.url(m.poster), draggable: "false" }) : h("div", { class: "noimg" }, "▶"), h("span", { class: "k" }, T("открыт"))),
        name,
        h("div", { class: "h3l-note" }, T("{0} отр. · {1} с · {2} · готово {3}/{4} · {5}", m.segments, m.seconds, m.wh.join("×"), m.done, m.segments, saved)),
        h("div", { class: "h3l-row wrap" },
          h("button", { class: "h3l-btn sm", title: T("Сохранить в список проектов сейчас"), onclick: async () => { await this.projAutosave(true); this.toast(T("Проект сохранён в «Проекты»")); this.projFill(true); } }, T("⤓ Сохранить")),
          h("button", { class: "h3l-btn sm", title: T("Копия проекта со всеми ассетами, дублями и таймлайном (файлы генераций — жёсткими ссылками, без лишнего места)"), onclick: () => this.projDuplicate(this.p) }, T("⧉ Дублировать")),
          h("button", { class: "h3l-btn sm", title: T("Проект + ассеты + генерации в один zip — для бэкапа или переноса"), onclick: () => this.projExportDialog(this.p) }, T("⇩ Экспорт zip"))));
      const head = h("div", { class: "h3l-ghead" }, h("b", null, T("Проекты")), h("i", { class: "grow" }),
        h("button", { class: "h3l-btn sm", title: T("Начать новый проект (текущий сохранится)"), onclick: () => this.projNew() }, T("+ Новый")),
        h("button", { class: "h3l-btn sm", title: T("Открыть проект из zip (экспорт H3ZeroStudio)"), onclick: () => fileIn.click() }, T("⇪ Импорт")));
      this.$.projGrid = h("div", { class: "h3l-plist" }, h("div", { class: "h3l-note" }, T("Загрузка…")));
      L.append(h("div", { class: "h3l-gal" }, head, cur, h("div", { class: "h3l-lbl" }, T("Все проекты")), this.$.projGrid, fileIn));
      this.projAutosave(true).then(() => this.projFill(true));
    },

    async projFill(force = false) {
      const g = await this.projList(force), grid = this.$.projGrid;
      if (!grid || !grid.isConnected) return;
      const snap = this.uiSnap(this.$.left);   // refills (save / rename / delete) keep the list scroll
      grid.innerHTML = "";
      if (g.err) grid.append(h("div", { class: "h3l-note err" }, T("Не удалось загрузить список: ") + g.err));
      if (!g.items.length) grid.append(h("div", { class: "h3l-gempty" }, T("Сохранённых проектов пока нет.")));
      for (const m of g.items) {
        const open = m.id === this.p.id;
        const card = h("div", { class: "h3l-pcard" + (open ? " open" : ""), title: open ? T("Открыт сейчас") : T("Клик — открыть · правый клик — действия") },
          h("div", { class: "pv" }, m.poster ? h("img", { src: this.host.url(m.poster), loading: "lazy", draggable: "false" }) : h("div", { class: "noimg" }, "▶")),
          h("div", { class: "in" }, h("b", null, m.name || m.id), h("span", null, [m.seconds != null ? m.seconds + T(" с") : "", m.segments != null ? m.segments + T(" отр.") : "", open ? T("открыт") : ""].filter(Boolean).join(" · ")),
            h("small", null, fmtDate(m.updated)), h("small", {"data-project-queue":m.id, hidden:true, class:"h3l-note"}, "")),
          h("button", { class: "h3l-btn sm icon more", title: T("Действия"), html: "⋯" }));
        card.onclick = (e) => { if (e.target.closest(".more")) return this.projMenu(e, m); if (!open) this.projOpen(m.id); };
        card.addEventListener("contextmenu", (e) => this.projMenu(e, m));
        grid.append(card);
      }
      this.uiRestore(this.$.left, snap, true); this.leftRestore?.();
      this.projQueueRefresh(grid);
    },

    async projQueueRefresh(grid=this.$?.projGrid) {
      if(!grid?.isConnected || grid!==this.$?.projGrid) return;
      clearTimeout(this._projQueueTimer);
      const seq=(this._projQueueSeq||0)+1;this._projQueueSeq=seq;
      try {
        const q=projectQueueState(await this.host.getRaw("/queue"));
        if(grid!==this.$?.projGrid || !grid.isConnected || seq!==this._projQueueSeq)return;
        this._projQueue=q;
        for(const el of grid.querySelectorAll("[data-project-queue]")){
          const state=q.projects.get(el.dataset.projectQueue);
          el.textContent=state?.state==="running"?T("Генерация выполняется"):state?.state==="pending"?T("В очереди: {0}",state.position):"";
          el.hidden=!state;
        }
      } catch (_) {
        if(seq===this._projQueueSeq){
          this._projQueue=null;
          for(const el of grid.querySelectorAll("[data-project-queue]"))el.hidden=true;
        }
      } finally {
        if(grid===this.$?.projGrid && grid.isConnected && seq===this._projQueueSeq)
          this._projQueueTimer=setTimeout(()=>this.projQueueRefresh(grid),3000);
      }
    },

    async projSubmit(m, mode="queue") {
      const id=m.id;
      if(submitting.has(id))return;
      submitting.add(id);
      let token="";
      try {
        // Always consult the actual server queue at click time.
        const check=async()=>{
          const q=projectQueueState(await this.host.getRaw("/queue"));
          if(q.projects.has(id))throw new Error(T("Этот проект уже выполняется или стоит в очереди."));
          if(mode==="start" && q.busy)throw new Error(T("ComfyUI занят. Выберите «Добавить в очередь»."));
        };
        await check();
        if(id===this.p.id && this.run?.active)throw new Error(T("Этот проект уже выполняется или стоит в очереди."));
        const saved=id===this.p.id?JSON.parse(JSON.stringify(this.p)):await this.host.get("/h3lab/project",{id});
        if(saved?.id!==id)throw new Error(T("Сохранённый проект не найден."));
        token=C.newId("pq");
        const body=buildProjectQueuePrompt(C,saved,token);
        if(id===this.p.id){
          await this.host.call("/h3lab/project/save",{project:saved,meta:this.projMeta(saved)});
          // The autosave marker must not cover an edit made during the request.
          if(JSON.stringify(this.p)===JSON.stringify(saved))this._projSaved=JSON.stringify(saved);
        }
        await check();
        const result=await this.host.queueSavedProject(body);
        if(!result?.prompt_id)throw new Error(T("ComfyUI не подтвердил постановку задачи."));
        this.toast(mode==="start"?T("Проект «{0}» отправлен на генерацию",m.name||id):T("Проект «{0}» добавлен в очередь",m.name||id));
        return result;
      } catch(e) {
        // A lost response may have accepted the job. Do not retry automatically.
        if(e?.transport && token){
          try{
            const state=projectQueueState(await this.host.getRaw("/queue")).projects.get(id);
            if(state?.token===token){
              this.toast(T("Проект «{0}» добавлен в очередь",m.name||id));
              return {prompt_id:state.promptId};
            }
          }catch(_){}
          this.toast(T("Ответ ComfyUI потерян. Проверьте очередь перед повторным запуском."),true);
        }else this.toast(T("Не удалось запустить проект: ")+String(e?.message||e),true);
        return null;
      } finally {
        submitting.delete(id);
        this.projQueueRefresh?.();
      }
    },

    async projIntegrity(m, mode="check") {
      if (this.run?.active) return this.toast(T("Дождитесь окончания генерации"),true);
      if (mode==="recover" && !window.confirm(T("Восстановить кеш из проверенных дублей? Исходные метаданные и повреждённый кеш будут сохранены в резервной копии."))) return;
      try {
        if (m.id===this.p.id) await this.projAutosave(true);
        this.toast(T("Проверка проекта…"));
        const data=mode==="recover"
          ? await this.host.call("/h3lab/project/recover",{id:m.id})
          : await this.host.get("/h3lab/project/check",{id:m.id,full:mode==="full"?"1":"0"});
        const r=data.report||data;
        const lines=(r.issues||[]).map(x=>x.severity+" · "+x.code+" · "+x.target);
        const summary=T("Проверено файлов: {0}. Ошибок: {1}. Восстанавливаемый кеш: {2}.",r.checked,(r.issues||[]).filter(x=>x.severity==="error").length,(r.recoverable||[]).length);
        const detail=[summary, mode==="full"?"SHA-256: "+r.hashed:"", data.backup?"Backup: "+data.backup:"", data.restored?"Restored: "+data.restored.length:"", ...lines].filter(Boolean).join("\n");
        window.alert(detail);
        this.toast(summary,!r.ok);
        if(mode==="recover")this.projFill(true);
      } catch(e) {this.toast(T("Ошибка проверки проекта: ")+(e.message||e),true);}
    },

    projMenu(e, m) {
      const open = m.id === this.p.id;
      const job=this._projQueue?.projects?.get(m.id);
      const busy=submitting.has(m.id)||!!job||(open&&this.run?.active);
      this.openMenu(e, m.name || m.id, [
        {label:T("Запустить генерацию"), title:T("Запустить сохранённый проект, если очередь свободна"),dis:busy||this._projQueue?.busy,fn:()=>this.projSubmit(m,"start")},
        {label:T("Добавить в очередь"),title:T("Генерация после текущих задач, без открытия проекта"),dis:busy,fn:()=>this.projSubmit(m,"queue")},
        job?{why:job.state==="running"?T("Генерация выполняется"):T("В очереди: {0}",job.position)}:null,
        "sep",
        { label: open ? T("Открыт") : T("Открыть"), fn: () => this.projOpen(m.id), dis: open || this.run.active },
        { label: T("⧉ Дублировать"), fn: async () => this.projDuplicate(open ? this.p : await this.host.get("/h3lab/project", { id: m.id })) },
        { label: T("Переименовать…"), fn: () => this.projRename(m) },
        { label: T("Проверить проект"), dis:busy, fn:()=>this.projIntegrity(m) },
        { label: T("Проверить файлы SHA-256"), dis:busy, fn:()=>this.projIntegrity(m,"full") },
        { label: T("Восстановить проект"), dis:busy, fn:()=>this.projIntegrity(m,"recover") },
        { label: T("⇩ Экспорт zip…"), fn: async () => this.projExportDialog(open ? this.p : await this.host.get("/h3lab/project", { id: m.id })) },
        "sep",
        open ? { why: T("Открытый проект нельзя удалить — сначала откройте другой") } : null,
        { icon: ICON.trash, label: T("Удалить…"), danger: true, dis: open || busy, fn: () => this.projDelete(m) },
      ]);
    },

    /** Replace the open project (the node's copy) with p. */
    loadProject(p, msg) {
      this.stopPlayback?.();
      this.galClose?.(); this.closeSaveDialog?.();
      this.p = C.normalizeProject(p);
      this.astConnApply?.();          // the remembered API address / key / model fill this project's empty fields
      this.undoStack = []; this.redoStack = []; this.lastCoalesce = null;
      this.sel = this.p.segments.length ? 0 : -1; this.playhead = 0; this.pvMode = "full";
      this._gal = null; this.galSel = []; this._projSaved = JSON.stringify(this.p);
      this.flushSave();
      this.renderAll();
      if (msg) this.toast(msg);
      this.globSync?.();
      this.mpSync?.();
      this.filesSync?.();
    },
    async projOpen(id) {
      if (this.run.active) { this.toast(T("Идёт генерация — откройте проект после неё"), true); return; }
      try {
        await this.projAutosave(true);
        const p = await this.host.get("/h3lab/project", { id });
        this.loadProject(p, T("Открыт проект «{0}»", p.name || id));
        await this.projSyncQueued();
      } catch (e) { this.toast(T("Не удалось открыть: ") + (e.message || e), true); }
    },
    async projNew() {
      if (this.run.active) { this.toast(T("Идёт генерация — дождитесь окончания"), true); return; }
      await this.projAutosave(true);
      const p = { id: C.newId("p"), name: T("H3 проект"), settings: { aspect: this.p.settings.aspect, megapixels: this.p.settings.megapixels, settings_scope: "global", ...(this._glob || {}), accel: {...(this._glob?.accel||{}),hourglass_auto:true} },
        segments: [{ id: C.newId("s"), frames: 124, color: 0, link: "extend" }] };
      // Embed a snapshot of the selected library preset so this project stays reproducible.
      const defaultId = this.mpDefaultId?.() || "";
      if (defaultId) {
        const preset = this.mpLib?.().find((item) => item.id === defaultId);
        if (preset) {
          p.settings.model_preset = preset.id;
          p.model_presets = { [preset.id]: JSON.parse(JSON.stringify(preset)) };
        } else {
          this.toast(T("Пресет по умолчанию не найден в библиотеке; создан проект без пресета"), true);
        }
      }
      this.loadProject(p, T("Новый проект · прошлый сохранён в «Проекты»"));
      this.projAutosave(true).then(() => this.projFill(true));
    },
    async projDuplicate(p) {
      try {
        const name = prompt(T("Имя копии"), (p.name || T("H3 проект")) + T(" (копия)")); if (name === null) return;
        if (p.id === this.p.id) await this.projAutosave(true);
        const copy = await this.host.call("/h3lab/project/duplicate", { project: p, new_id: C.newId("p"), name: name.trim() || undefined });
        await this.host.call("/h3lab/project/save", { project: copy, meta: this.projMeta(C.normalizeProject(copy)) });
        this.toast(T("Копия «{0}» сохранена в «Проекты»", copy.name), false, { label: T("Открыть"), fn: () => this.projOpen(copy.id) });
        this.projFill(true);
      } catch (e) { this.toast(T("Не удалось дублировать: ") + (e.message || e), true); }
    },
    async projRename(m) {
      const n = prompt(T("Имя проекта"), m.name || ""); if (n === null || !n.trim()) return;
      try {
        if (m.id === this.p.id) { this.mutate((p) => { p.name = n.trim(); }, { render: "light" }); await this.projAutosave(true); }
        else await this.host.call("/h3lab/project/rename", { id: m.id, name: n.trim() });
        this.projFill(true); if (m.id === this.p.id) this.renderLeft();
      } catch (e) { this.toast(T("Не удалось переименовать: ") + (e.message || e), true); }
    },
    /** Delete dialog: the project from the list, and (default) its whole folder — assets, generations, cache,
     *  takes, exports. Shared files of older versions are never touched here («Очистить неиспользуемое»). */
    async projDelete(m) {
      if (m.id === this.p.id) return;
      this.closeSaveDialog?.();
      let files = true;
      const sz = h("em", { class: "h3l-note" }, T("считаю…"));
      const ft = this.toggle(T("Удалить все файлы проекта"), files, (v) => { files = v; });
      ft.onclick = () => { files = !files; ft.classList.toggle("on", files); };
      ft.classList.add("on"); ft.classList.add("h3l-del-files");
      const go = h("button", { class: "h3l-btn danger" }, T("Удалить"));
      const close = () => this.closeSaveDialog();
      this.host.get("/h3lab/project/size", { id: m.id })
        .then((r) => { sz.textContent = r.files ? T("освободится {0} · файлов: {1} (ассеты, генерации, кэш, дубли, экспорт)", fmtMB(r.bytes), r.files) : T("файлов на диске нет"); })
        .catch(() => { sz.textContent = ""; });
      go.onclick = async () => {
        go.disabled = true;
        try {
          const q=projectQueueState(await this.host.getRaw("/queue"));
          if(submitting.has(m.id)||q.projects.has(m.id))
            throw new Error(T("Нельзя удалить проект, пока он выполняется или стоит в очереди."));
          await this.host.call("/h3lab/project/delete", { id: m.id, files });
          this.toast(T("Проект «{0}» удалён", m.name || m.id) + (files ? T(" вместе с файлами") : T(" (файлы оставлены)"))); close(); this.projFill(true);
        } catch (e) { this.toast(T("Не удалось удалить: ") + (e.message || e), true); go.disabled = false; }
      };
      const box = h("div", { class: "h3l-save h3l-glass h3l-del" }, h("div", { class: "hd" }, h("b", null, T("✕ Удалить проект «{0}»?", m.name || m.id)), h("i", { class: "grow" }), h("button", { class: "h3l-btn sm icon", onclick: close }, "✕")),
        h("div", { class: "h3l-note" }, T("Проект исчезнет из списка. Отменить это нельзя.")), ft, sz,
        h("div", { class: "h3l-row" }, h("i", { class: "grow" }), h("button", { class: "h3l-btn", onclick: close }, T("Отмена")), go));
      const modal = this.$.saveModal = h("div", { class: "h3l-modal" }, box);
      modal.addEventListener("pointerdown", (x) => { if (x.target === modal) close(); });
      box.addEventListener("keydown", (x) => { x.stopPropagation(); if (x.key === "Escape") close(); });
      this.root.append(modal);
      go.focus();
    },

    /** Older projects point into the shared input/h3labstudio folder: copy what this one uses into its own folder
     *  (originals untouched) and relink. Quiet, no undo step; cache keys stay (assets keep their old place in kf). */
    async filesSync() {
      const pid = this.p.id;
      const ext = (this.p.assets || []).some((a) => !String(a.subfolder || "").startsWith(`h3labstudio/${pid}/`) || (a.type || "input") !== "output");
      if (!ext || this._filesSyncing === pid) return;
      this._filesSyncing = pid;
      try {
        const r = await this.host.call("/h3lab/project/localize", { project: this.p });
        if (!this.root || this.p.id !== pid || !r?.moved) return;
        const byId = Object.fromEntries(r.assets.map((a) => [a.id, a]));
        this.p.assets = this.p.assets.map((a) => byId[a.id] ? { ...a, ...byId[a.id] } : a);
        this.p = C.normalizeProject(this.p); this.flushSave?.(); this.renderAll();
        this.toast(T("Файлы проекта собраны в его папку: {0}", r.moved) + (r.missing?.length ? T(" · не найдено: {0}", r.missing.length) : ""));
      } catch (e) { console.warn("[H3ZS] localize", e); }
      finally { this._filesSyncing = null; }
    },

    projExportDialog(p) {
      this.closeSaveDialog?.();
      const ld = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch (x) { return d; } };
      const folder = h("input", { class: "h3l-in", value: ld("h3ls.zipDir", ""), placeholder: T("по умолчанию: папка проекта / export") });
      let cache = ld("h3ls.zipCache", "1") === "1";
      const ct = this.toggle(T("С кэшем латентов (большой архив: продолжение и апскейл без перегенерации)"), cache, (v) => { cache = v; });
      ct.onclick = () => { cache = !cache; ct.classList.toggle("on", cache); };
      if (cache) ct.classList.add("on");
      const info = h("div", { class: "h3l-note" }, T("В архив попадут проект, все его ассеты (картинки, аудио, видео) и папка генераций: дубли, финалы, зафиксированные отрезки."));
      const go = h("button", { class: "h3l-btn primary" }, T("Экспорт"));
      const close = () => this.closeSaveDialog();
      go.onclick = async () => {
        go.disabled = true; info.textContent = T("Собираю архив…"); info.classList.remove("err");
        try { localStorage.setItem("h3ls.zipDir", folder.value.trim()); localStorage.setItem("h3ls.zipCache", cache ? "1" : "0"); } catch (x) {}
        try {
          if (p.id === this.p.id) await this.projAutosave(true);
          const r = await this.host.call("/h3lab/project/export_zip", { project: p.id === this.p.id ? this.p : p, include_cache: cache, folder: folder.value.trim() });
          info.textContent = T("✓ {0} · {1} МБ · файлов {2} ", r.path, (r.size / 1048576).toFixed(1), r.files);
          if (r.ref) info.append(h("a", { href: this.host.url(r.ref), download: r.ref.filename, class: "h3l-btn sm" }, T("Скачать")));
          info.append(" ", h("button", { class: "h3l-btn sm", onclick: () => { navigator.clipboard?.writeText(r.path); this.toast(T("Путь скопирован")); } }, T("Скопировать путь")));
          this.toast(T("Экспортировано: ") + r.path);
        } catch (e) { info.textContent = T("Ошибка: ") + (e.message || e); info.classList.add("err"); }
        finally { go.disabled = false; }
      };
      const box = h("div", { class: "h3l-save h3l-glass" }, h("div", { class: "hd" }, h("b", null, T("⇩ Экспорт «{0}» в zip", p.name || p.id)), h("i", { class: "grow" }), h("button", { class: "h3l-btn sm icon", onclick: close }, "✕")),
        this.field(T("Папка"), this.folderPicker(folder)), ct, info, h("div", { class: "h3l-row" }, h("i", { class: "grow" }), h("button", { class: "h3l-btn", onclick: close }, T("Закрыть")), go));
      const modal = this.$.saveModal = h("div", { class: "h3l-modal" }, box);
      modal.addEventListener("pointerdown", (x) => { if (x.target === modal) close(); });
      box.addEventListener("keydown", (x) => { x.stopPropagation(); if (x.key === "Escape") close(); });
      this.root.append(modal);
    },

    async projImport(file) {
      if (this.run.active) { this.toast(T("Идёт генерация — дождитесь окончания"), true); return; }
      this.toast(T("Импорт «{0}»…", file.name));
      try {
        await this.projAutosave(true);
        const p = await this.host.importZip(file, C.newId("p"));
        this.loadProject(p, T("Импортирован и открыт проект «{0}»", p.name || p.id));
        this.projFill(true);
      } catch (e) { this.toast(T("Не удалось импортировать: ") + (e.message || e), true); }
    },
  });
}
