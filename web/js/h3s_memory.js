import {T} from "./h3s_i18n.js";

const ROLES={identity:"Внешность",wardrobe:"Одежда",location:"Локация",prop:"Реквизит",style:"Стиль"};
export function memoryAttachPlan(C,p,i,id){
  const s=p.segments[i],a=p.assets.find(a=>a.id===id);
  if(!s||!a?.memory||s.freeze||s.locked||C.isFootage(s)||C.kfMode(p,s)!=="t2v")throw Error("Отрезок заблокирован или не Ref2VA");
  if(s.refs.includes(id))throw Error("Этот кадр уже подключён");
  const refs=C.orderedRefs(p,s),n=refs.length;
  const cards=C.cardLabels(p,s,i).reduce((sum,r)=>sum+r.image.length,0);
  const cp=C.continuityPicture(p,i)?1:0;
  if(n+cards+cp+1>C.MAX_REF_IMAGES)throw Error("Лимит изображений H3 исчерпан");
  if(refs.filter(a=>a.memory).length>=2)throw Error("Не более двух кадров памяти на сегмент");
  // A new ordinary image shifts subsequent continuity/card slots. Never silently reinterpret explicit labels.
  const text=[p.settings.prompt,s.prompt,p.settings.continuity_phrase,...C.segmentMarkers(p,i,C.plan(p)).map(m=>m.text)].join("\n");
  if([...text.matchAll(/<Picture\s+(\d+)>/gi)].some(m=>Number(m[1])>n))
    throw Error("Подключение сдвинет существующие метки кадров/карточек. Добавьте вручную и проверьте нумерацию.");
  const pics=refs.map(a=>a.id),set=new Set(pics);
  return {refs:[...pics,...s.refs.filter(x=>!set.has(x)),id],refs_manual_order:true,number:n+1};
}
export function bibleContext(p,i){
  const b=p.story_bible||{},s=p.segments[i],prev=p.segments[i-1];
  const rows=[];
  if(b.text)rows.push("User-approved story bible (stable facts, not new dialogue): "+b.text);
  if(s&&b.states?.[s.id])rows.push("User-approved state for this segment: "+b.states[s.id]);
  if(s?.link==="extend"&&!s.gap&&prev&&b.states?.[prev.id])rows.push("Previous approved state, continue without replaying actions: "+b.states[prev.id]);
  return rows.join("\n");
}
export function installMemory(Editor,{C,h}){
  Object.assign(Editor.prototype,{
    async memoryCapture(i){
      if(this.run?.active||this._memoryBusy||this._qualityBusy)return;
      const target=this.qualityTarget(i);
      if(!target)return this.toast(T("Выберите актуальный готовый дубль"),true);
      const s=this.seg(i),it=this.items()[i];
      const suggested=Math.max(0,Math.min((s.frames-1)/C.FPS,((this.playhead||0)-(it?.start||0)+(it?.overlap||0))/C.FPS));
      const dlg=h("div",{style:"position:absolute;inset:0;z-index:2000;display:grid;place-items:center;background:#0009;"});
      const panel=h("div",{style:"background:var(--comfy-menu-bg,#252525);padding:16px;border:1px solid #777;border-radius:8px;width:min(480px,92%);display:grid;gap:10px;"});
      const time=h("input",{type:"number",min:0,step:.041667,value:suggested.toFixed(3),class:"h3l-in"});
      const role=h("select",{class:"h3l-in"},...Object.entries(ROLES).map(([v,label])=>h("option",{value:v},label)));
      const note=h("input",{class:"h3l-in",maxlength:400,placeholder:"Например: Максим, куртка в кафе"});
      const close=()=>dlg.remove();
      panel.append(h("strong",{},T("Visual Memory · сохранить кадр")),h("label",{},T("Время в исходном дубле, секунды"),time),h("label",{},T("Что запоминаем"),role),note,
        h("button",{class:"h3l-btn",onclick:async()=>{
          if(this.qualityCurrent(target)<0||this.run?.active||this._memoryBusy)return this.toast(T("Дубль изменился или занят"),true);
          const t=Number(time.value);
          if(!Number.isFinite(t)||t<0||!time.value.trim())return this.toast(T("Некорректное время"),true);
          close();this._memoryBusy=true;
          try{
            await this.projAutosave(true);
            if(this.qualityCurrent(target)<0)return;
            const a=await this.host.call("/h3lab/memory/capture",{...target,seconds:t,role:role.value,note:note.value});
            if(this.qualityCurrent(target)<0)return;
            this.mutate(p=>p.assets.push(a));this.flushSave();
            this.toast(T("Кадр памяти сохранён в ассеты проекта"));
          }catch(e){this.toast(T("Не удалось сохранить кадр: ")+(e.message||e),true);}
          finally{this._memoryBusy=false;}
        }},T("Сохранить кадр")),h("button",{class:"h3l-btn",onclick:close},T("Отмена")));
      dlg.append(panel);dlg.onclick=e=>{if(e.target===dlg)close();};this.root.append(dlg);
    },
    memoryAttach(i,id){
      if(this.run?.active)return;
      try{
        const plan=memoryAttachPlan(C,this.p,i,id);
        this.mutate(p=>{p.segments[i].refs=plan.refs;p.segments[i].refs_manual_order=true;});
        this.flushSave();this.toast(T("Кадр памяти подключён как <Picture {0}>",plan.number));
      }catch(e){this.toast(e.message,true);}
    },
    memoryMenu(i){
      const s=this.seg(i),busy=this.run?.active;
      const assets=this.p.assets.filter(a=>a.memory);
      return [
        {label:T("Сохранить кадр дубля в память…"),fn:()=>this.memoryCapture(i),dis:busy||!this.qualityTarget(i)||!!this._memoryBusy},
        {label:T("Подключить кадр памяти"),dis:busy||!assets.length||!!s.freeze,sub:assets.map(a=>({label:a.name,dis:s.refs.includes(a.id),fn:()=>this.memoryAttach(i,a.id)}))},
        {label:T("Story Bible · сюжет и состояния…"),dis:busy,fn:()=>this.bibleDialog(i)}
      ];
    },
    bibleDialog(i){
      const root=this.root,pid=this.p.id,sid=this.seg(i)?.id,b=this.p.story_bible||{};
      const dlg=h("div",{style:"position:absolute;inset:0;z-index:2000;display:grid;place-items:center;background:#0009;"});
      const panel=h("div",{style:"background:var(--comfy-menu-bg,#252525);padding:16px;border:1px solid #777;border-radius:8px;width:min(700px,94%);max-height:90%;overflow:auto;display:grid;gap:10px;"});
      const global=h("textarea",{class:"h3l-in",rows:8,maxlength:8000,placeholder:"Персонажи, неизменные факты, география, правила мира, одежда и реквизит"},b.text||"");
      const local=h("textarea",{class:"h3l-in",rows:5,maxlength:2000,placeholder:"Состояние персонажей в этом сегменте: одежда, поза, предметы, место, изменения"},b.states?.[sid]||"");
      const close=()=>dlg.remove();
      panel.append(h("strong",{},T("Story Bible · утверждённые факты")),h("div",{},T("Общая библия проекта")),global,h("div",{},T("Состояние сегмента {0}",i+1)),local,
        h("div",{},T("Используется в контексте Ассистента и улучшения промпта. Не меняет уже созданные дубли.")),
        h("button",{class:"h3l-btn",onclick:()=>{
          if(this.root!==root||this.p.id!==pid||this.run?.active||!this.p.segments.some(s=>s.id===sid))return;
          this.mutate(p=>{
            const states={...(p.story_bible?.states||{})};
            if(local.value.trim())states[sid]=local.value.trim();else delete states[sid];
            p.story_bible={text:global.value.trim(),states};
          });this.flushSave();close();this.toast(T("Story Bible сохранена"));
        }},T("Сохранить")),h("button",{class:"h3l-btn",onclick:close},T("Отмена")));
      dlg.append(panel);dlg.onclick=e=>{if(e.target===dlg)close();};root.append(dlg);
    }
  });
}
