import { T } from "./h3s_i18n.js";

export function qualityText(report) {
  const lines=[];
  const names={matched:"Реплики совпали по распознанным словам",review:"Нужна проверка",unverified:"Не проверено",not_applicable:"Нет размеченных реплик",no_issue_observed:"На выбранных кадрах проблем не замечено"};
  const a=report?.speech,v=report?.visual;
  if(a){
    lines.push("РЕЧЬ · "+(names[a.status]||a.status),a.expected?"Ожидалось: "+a.expected:"",a.heard?"Распознано: "+a.heard:"",a.wer!=null?"WER: "+Math.round(a.wer*100)+"%":"",a.reason||"");
    for(const x of (a.issues||[]).slice(0,40)){
      const time=x.start!=null?x.start.toFixed(2)+"–"+x.end.toFixed(2)+" с":x.after!=null||x.before!=null?"между "+(x.after??"началом")+" и "+(x.before??"концом")+" с":"время неизвестно";
      const label={missing:"пропуск",substitution:"замена",possible_repeat:"возможный повтор",extra:"лишнее слово"}[x.kind]||x.kind;
      lines.push(time+" · "+label+" · "+[x.expected,x.heard].filter(Boolean).join(" → "));
    }
    lines.push("Распознавание не проверяет тембр, дикцию и синхронизацию губ.");
  }
  if(v){
    lines.push("ВИДЕО · "+(names[v.status]||v.status),v.summary||"");
    for(const x of v.issues||[]) lines.push("~"+x.approx_time+" с · "+x.category+" · "+x.confidence+": "+x.observation+"\nИсправление: "+x.suggestion);
    lines.push("Проверены только 5 кадров, не весь видеоряд.");
  }
  const f=report?.face;
  if(f){
    lines.push("СХОДСТВО ЛИЦА · "+f.reference+" · "+f.model+" CPU");
    for(const x of f.frames||[])lines.push(x.time+" с · "+(x.faces===0?"лицо не обнаружено":x.faces>1?"несколько лиц (неоднозначно), сходства "+x.scores.join(", "):"cosine "+(x.best??"нет оценки")));
    if(f.single_face_median!=null)lines.push("Медиана кадров с одним лицом: "+f.single_face_median);
    lines.push("Это коэффициент сходства, не вероятность совпадения личности. Автоматического принятия дубля нет.");
  }
  const seam=report?.seam;
  if(seam){
    lines.push("СТЫК · "+(names[seam.status]||seam.status),seam.reason||"",seam.note||"");
    for(const x of seam.issues||[])lines.push(x);
    if(seam.video)lines.push("Визуальный скачок ×"+seam.video.ratio,"Видео: "+JSON.stringify(seam.video.quality||{}));
    if(seam.audio)lines.push("Звук: "+JSON.stringify(seam.audio));
    if(seam.audio_overlap)lines.push("AV overlap: "+JSON.stringify(seam.audio_overlap));
  }
  if(report?.evidence)lines.push("ДОКАЗАТЕЛЬСТВА · "+report.evidence.checks.map(x=>x.modality+": "+x.status).join(" · "));
  if(report?.rerun)lines.push("Зависимые при изменении дубля: "+report.rerun.affected.join(", "),"Зафиксированные: "+(report.rerun.locked.join(", ")||"нет"));
  return lines.filter(Boolean).join("\n");
}

export function installQuality(Editor,{C,h}){
  Object.assign(Editor.prototype,{
    qualityAuto(){
      try{return localStorage.getItem("h3lab.qa.auto."+this.p.id)==="1";}catch(_){return false;}
    },
    qualityToggle(){
      try{
        const on=!this.qualityAuto();
        localStorage.setItem("h3lab.qa.auto."+this.p.id,on?"1":"0");
        this.toast(on?T("Автопроверка речи и стыков включена для проекта"):T("Автопроверка речи и стыков выключена"));
      }catch(e){this.toast(String(e),true);}
    },
    qualityTarget(i){
      const s=this.seg(i);
      if(!s?.result?.video||!s.result.key||C.isFootage(s)||this.isStale(i))return null;
      return {id:this.p.id,segment:s.id,key:s.result.key,prompt:s.prompt||""};
    },
    qualityCurrent(target){
      if(!this.root||this.p.id!==target.id)return -1;
      const i=this.p.segments.findIndex(s=>s.id===target.segment);
      return i>=0&&JSON.stringify(this.qualityTarget(i))===JSON.stringify(target)?i:-1;
    },
    storyAdaptTarget(i){
      const s=this.seg(i),prev=i>0?this.qualityTarget(i-1):null;
      if(!prev||!s||s.link!=="extend"||s.freeze||s.locked||s.pin||C.isFootage(s)||!s.prompt?.trim())return null;
      const signature=JSON.stringify([s.id,s.prompt,s.refs,s.cards,s.voice_bindings,s.frames,s.link,s.overrides,s.kf,s.freeze,s.locked,s.pin,s.active_take,s.result,this.p.assets,this.p.story_bible,this.p.settings?.prompt]);
      return {id:this.p.id,previous_segment:prev.segment,previous_key:prev.key,previous_prompt:prev.prompt,
        target_segment:s.id,target_prompt:s.prompt,signature};
    },
    storyAdaptCurrent(target){
      if(!this.root||this.p.id!==target.id||this.run?.active)return -1;
      const i=this.p.segments.findIndex(s=>s.id===target.target_segment);
      return i>=1&&JSON.stringify(this.storyAdaptTarget(i))===JSON.stringify(target)?i:-1;
    },
    async storyAdapt(i){
      if(this.run?.active||this._qualityBusy||this._quickImprove||this._ast?.busy||this._ast?.unloading||this.pe)return;
      const target=this.storyAdaptTarget(i),cfg=this.p.assistant?.cfg||{};
      if(!target)return this.toast(T("Выберите готовый актуальный предыдущий дубль и незаблокированный Extend"),true);
      if(cfg.backend==="comfy"||!cfg.api_model)return this.toast(T("Выберите VLM с OpenAI-совместимым API в настройках Ассистента"),true);
      const storageKey="h3lab.story.beat."+target.id+"."+target.target_segment;
      let saved="";try{saved=localStorage.getItem(storageKey)||"";}catch(_){}
      const beat=window.prompt(T("Зафиксированная цель следующего отрезка (необязательно; не будет переписана моделью)"),saved);
      if(beat===null)return;
      if(beat.length>1200)return this.toast(T("Цель не должна превышать 1200 символов"),true);
      if(!window.confirm(T("Отправить два кадра конца выбранного предыдущего дубля, текущий и предыдущий промпты, Story Bible и фиксированную цель в настроенную модель {0} ({1})? Будет только предложен вариант; генерация не запускается.",cfg.api_model,cfg.api_base||"localhost")))return;
      try{localStorage.setItem(storageKey,beat);}catch(_){}
      const lock={target};
      this._qualityBusy=lock;clearTimeout(this._astUnloadT);
      try{
        await this.projAutosave(true);
        if(this.storyAdaptCurrent(target)<0)return;
        this.toast(T("Story: анализируем фактический конец предыдущего дубля…"));
        const {signature,...body}=target;
        const report=await this.host.call("/h3lab/story/adapt",{...body,locked_beat:beat,
          cfg:{backend:cfg.backend,api_model:cfg.api_model,api_base:cfg.api_base,api_key:cfg.api_key,stream_timeout:cfg.stream_timeout}});
        if(this.storyAdaptCurrent(target)<0)return this.toast(T("Дубль или промпт изменился; предложение сохранено только в отчёте."),true);
        this.storyAdaptDialog(target,report);
      }catch(e){this.toast(T("Story: адаптация не выполнена: ")+(e.message||e),true);}
      finally{if(this._qualityBusy===lock)this._qualityBusy=null;if(this.storyAdaptCurrent(target)>=0)this.astScheduleUnload?.();}
    },
    storyAdaptDialog(target,report){
      if(!report?.candidate||!report?.observed)return this.toast(T("Нет проверенного предложения"),true);
      const lines=[T("Фактические наблюдения модели по двум кадрам (не доказательство всего видеоряда):"),
        ...Object.entries(report.observed).map(([key,value])=>key+": "+value),
        ...((report.warnings||[]).map(String)), T("Фиксированная цель:")+" "+(report.locked_beat||"—"),
        T("Кадры:")+" "+(report.sampled_times||[]).join(", ")+ " s",
        T("Отчёт:")+" "+(report.report_id||"")];
      const dlg=h("div",{class:"h3l-modal",style:"position:absolute;inset:0;z-index:2000;display:flex;align-items:center;justify-content:center;background:#0009;"});
      const panel=h("div",{class:"h3l-panel",style:"background:var(--comfy-menu-bg,#252525);padding:16px;border:1px solid #777;border-radius:8px;width:min(820px,94%);max-height:90%;display:flex;flex-direction:column;gap:12px;"});
      const close=()=>dlg.remove();
      panel.append(h("strong",{},T("Story · адаптация по предыдущему дублю")),
        h("pre",{style:"white-space:pre-wrap;overflow:auto;max-height:28vh;user-select:text;font:inherit;"},lines.join("\n")),
        h("pre",{style:"white-space:pre-wrap;overflow:auto;max-height:38vh;user-select:text;font:inherit;"},report.candidate),
        h("div",{style:"display:flex;gap:8px;flex-wrap:wrap;"},
          h("button",{class:"h3l-btn",onclick:()=>{
            const i=this.storyAdaptCurrent(target);
            if(i<0||this._qualityBusy||this._quickImprove||this._ast?.busy||this.pe)return this.toast(T("Проект или выбранный дубль изменился; повторите анализ."),true);
            if(report.candidate!==target.target_prompt){
              this.mutate(p=>{p.segments[i].prompt=report.candidate;});
              this.flushSave();
            }
            close();this.toast(T("Промпт адаптирован. Генерация не запускалась; Ctrl+Z — отменить."));
          }},T("Применить предложенный промпт")),
          h("button",{class:"h3l-btn",onclick:close},T("Закрыть без изменений"))));
      dlg.append(panel);dlg.onclick=e=>{if(e.target===dlg)close();};this.root.append(dlg);
    },
    async qualityOne(i,mode="speech",quiet=false,faceAsset=null){
      if(this.run?.active||this._qualityBusy||this._quickImprove||this._ast?.busy||this._ast?.unloading||this.pe)return;
      const target=this.qualityTarget(i);
      if(!target)return this.toast(T("Сначала выберите актуальный готовый дубль"),true);
      const cfg=this.p.assistant?.cfg||{};
      if(mode==="visual"){
        if(cfg.backend==="comfy"||!cfg.api_model)return this.toast(T("Выберите VLM с OpenAI-совместимым API в настройках Ассистента"),true);
        if(!window.confirm(T("Отправить 5 кадров текущего дубля, референсы и промпт в настроенную модель {0} ({1})? Только анализ, без изменения проекта.",cfg.api_model,cfg.api_base||"localhost")))return;
      }
      if(mode==="face"&&!window.confirm(T("Локальная проверка сходства вымышленного персонажа по выбранному портрету. Модель buffalo_l: стандартные веса InsightFace предназначены для некоммерческих исследований. Продолжайте только при наличии соответствующих прав на использование.")))return;
      const lock={target};
      this._qualityBusy=lock;
      clearTimeout(this._astUnloadT);
      try{
        if(!quiet)this.toast(T("Проверяем дубль {0}…",i+1));
        await this.projAutosave(true);
        if(this.qualityCurrent(target)<0)return;
        let report;
        if(mode==="report")report=await this.host.call("/h3lab/quality/report",target);
        else report=await this.host.call("/h3lab/quality/audit",{...target,mode,
          ...(mode==="visual"?{cfg:{backend:cfg.backend,api_model:cfg.api_model,api_base:cfg.api_base,api_key:cfg.api_key,stream_timeout:cfg.stream_timeout},refs:this.astAttachments(this.qualityCurrent(target),false)}:mode==="face"?{cfg:{asset_id:faceAsset}}:{})});
        if(this.qualityCurrent(target)<0)return;
        if(!report){if(!quiet)this.toast(T("Для этого дубля ещё нет отчёта"));return;}
        if(!quiet)this.qualityDialog(target,report);
        return report;
      }catch(e){
        if(!quiet&&this.qualityCurrent(target)>=0)this.toast(T("Проверка не выполнена: ")+(e.message||e),true);
        if(quiet)throw e;
      }finally{
        if(this._qualityBusy===lock)this._qualityBusy=null;
        if(mode==="visual"&&this.qualityCurrent(target)>=0)this.astScheduleUnload?.();
      }
    },
    async qualitySuite(i){
      if(this.run?.active||this._qualityBusy||this._qualitySuite)return;
      const target=this.qualityTarget(i);
      if(!target)return this.toast(T("Сначала выберите актуальный готовый дубль"),true);
      this._qualitySuite=true;
      try{
        let r=await this.qualityOne(i,"seam",true);
        if(this.qualityCurrent(target)<0)return;
        r=await this.qualityOne(i,"speech",true)||r;
        if(this.qualityCurrent(target)<0)return;
        const cfg=this.p.assistant?.cfg||{};
        if(cfg.api_model&&cfg.backend!=="comfy")r=await this.qualityOne(i,"visual",true)||r;
        if(r&&this.qualityCurrent(target)>=0)this.qualityDialog(target,r);
      }catch(e){this.toast(T("Проверка не завершена: ")+(e.message||e),true);}
      finally{this._qualitySuite=false;}
    },
    qualityRerun(target,report){
      const i=this.qualityCurrent(target);
      if(i<0||this.run?.active)return this.toast(T("Дубль изменился или очередь занята"),true);
      const items=this.items();
      let end=i;
      while(end+1<items.length&&items[end+1].link==="extend"&&items[end+1].overlap)end++;
      const affected=this.p.segments.slice(i,end+1);
      if(JSON.stringify(affected.map(s=>s.id))!==JSON.stringify(report.rerun?.affected))return this.toast(T("Границы цепочки изменились. Повторите проверку."),true);
      if(affected.some(s=>s.freeze||s.locked||s.pin)||this.p.segments.slice(0,i).some((_,j)=>this.isStale(j)))return this.toast(T("Есть закреплённый дубль или неготовый предшественник. Выборочная перегенерация остановлена."),true);
      if(!window.confirm(T("Создать новый дубль отрезка {0} и пересчитать зависимые до {1}? Существующие дубли сохранятся; независимые сцены не затрагиваются.",i+1,end+1)))return;
      this.mutate(p=>{p.segments[i].overrides={...(p.segments[i].overrides||{}),seed:Math.floor(Math.random()*2147483647)};},{render:"none"});
      this.sel=i;
      this.generate({upto:end,operation:"generate"});
    },
    qualityDialog(target,report){
      const text=qualityText(report);
      // Text only: never render model-generated HTML.
      const dlg=h("div",{class:"h3l-modal",style:"position:absolute;inset:0;z-index:2000;display:flex;align-items:center;justify-content:center;background:#0009;"});
      const panel=h("div",{class:"h3l-panel",style:"background:var(--comfy-menu-bg,#252525);padding:16px;border:1px solid #777;border-radius:8px;width:min(760px,92%);max-height:85%;display:flex;flex-direction:column;gap:12px;"});
      const close=()=>dlg.remove();
      const pre=h("pre",{style:"white-space:pre-wrap;overflow:auto;max-height:60vh;user-select:text;font:inherit;"},text||T("Нет результатов"));
      const copy=h("button",{class:"h3l-btn",onclick:async()=>{
        if(this.qualityCurrent(target)<0)return this.toast(T("Дубль изменился; повторите проверку"),true);
        const task="Исправь только подтверждённые проблемы текущего сегмента. Сохрани исходные реплики, референсы, таймкоды и структуру H3. Не считай предположения ASR/VLM фактами.\n\n"+text+"\n\nИсходный промпт:\n"+target.prompt;
        try{await navigator.clipboard.writeText(task);this.toast(T("Задание скопировано"));}catch(e){this.toast(String(e),true);}
      }},T("Копировать задание на исправление"));
      const fix=h("button",{class:"h3l-btn",disabled:!(report.speech?.status==="review"||report.visual?.status==="review"),onclick:()=>{
        const i=this.qualityCurrent(target);
        if(i<0||this.run?.active||this.seg(i).freeze)return this.toast(T("Дубль изменился или заблокирован"),true);
        if(!window.confirm(T("Отправить отчёт в LLM и улучшить промпт? Реплики и референсы будут проверены. Генерация не запускается автоматически.")))return;
        close();this.quickImproveSegment(i,text);
      }},T("Улучшить промпт по отчёту"));
      const rerun=h("button",{class:"h3l-btn",disabled:!report.rerun?.affected?.length||!!report.rerun?.locked?.length||report.evidence?.status!=="review",onclick:()=>{
        close();this.qualityRerun(target,report);
      }},T("Перегенерировать зависимую цепочку"));
      panel.append(h("strong",{},T("AI Quality Control · отчёт по дублю")),pre,h("div",{style:"display:flex;gap:8px;flex-wrap:wrap;"},copy,fix,rerun,h("button",{class:"h3l-btn",onclick:close},T("Закрыть"))));
      dlg.append(panel);dlg.onclick=e=>{if(e.target===dlg)close();};
      this.root.append(dlg);
    },
    async qualityBatch(targets=null,auto=false){
      if(this._qualityBatch||this._qualityBusy||this.run?.active)return;
      const pid=this.p.id,root=this.root;
      targets=targets||this.p.segments.map((_,i)=>this.qualityTarget(i)).filter(Boolean);
      if(!targets.length)return;
      this._qualityBatch=true;
      let done=0,review=0,failed=0;
      try{
        for(const target of targets){
          if(this.root!==root||this.p.id!==pid||this.run?.active)break;
          const i=this.qualityCurrent(target);
          if(i<0)continue;
          if(auto&&!this.qualityAuto())break;
          try{
            const r=await this.qualityOne(i,"speech",true);
            if(!r)break;
            const av=await this.qualityOne(i,"seam",true);
            if(!av)break;
            done++;if(["review","unverified"].includes(r.speech?.status)||["review","unverified"].includes(av.seam?.status))review++;
          }catch(e){failed++;console.warn("[H3Lab QA]",e);break;}
          if(!auto)this.toast(T("Проверка речи и стыков: {0}/{1}",done,targets.length));
        }
      }finally{
        this._qualityBatch=false;
        if(this.root===root&&this.p.id===pid)this.toast(T("AI QA: проверено {0}, требуют внимания {1}, ошибок {2}",done,review,failed),!!failed);
      }
    },
    async qualityAfterRun(d){
      if(d.operation!=="generate"||!this.qualityAuto()||this._seedHunter||this._pendingVideoSave)return;
      const pid=this.p.id,root=this.root;
      const targets=(d.segments||[]).filter(r=>!r.cached).map(r=>this.qualityTarget(r.index)).filter(Boolean);
      if(!targets.length)return;
      // Wait for the queue to settle, but never interrupt a queued render or auto-assembly.
      for(let attempt=0;attempt<15;attempt++){
        await new Promise(resolve=>setTimeout(resolve,1000));
        if(this.root!==root||this.p.id!==pid||!this.qualityAuto())return;
        if(this.run?.active)continue;
        try{
          const q=await this.host.getRaw("/queue");
          if(!q.queue_running?.length&&!q.queue_pending?.length){await this.qualityBatch(targets,true);return;}
        }catch(_){return;}
      }
      if(this.root===root&&this.p.id===pid)this.toast(T("AI QA отложен: очередь занята. Запустите проверку речи и стыков вручную."));
    }
  });
}
