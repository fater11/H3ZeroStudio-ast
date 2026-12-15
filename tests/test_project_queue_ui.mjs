import assert from "node:assert/strict";
import * as C from "../web/js/h3s_core.js";
import {installProjects,projectQueueState,buildProjectQueuePrompt} from "../web/js/h3s_projects.js";

const project=(id)=>C.normalizeProject({id,name:id,settings:{model_preset:"mp",seed:123,auto_assemble:false},model_presets:{mp:{id:"mp",name:"Test model",base:"unet",model:"model.safetensors",clip:"clip.safetensors",vae:"vae.safetensors",audio_vae:"audio.safetensors"}},segments:[{id:"s1",frames:124,prompt:"one"},{id:"s2",frames:124,prompt:"two",link:"extend"}],run:{operation:"assemble",only:0,region:"r1"}});
const a=project("project-a"),b=project("project-b");
const original=JSON.stringify(b);
const graph=buildProjectQueuePrompt(C,b,"token-test");
const node=Object.values(graph.prompt)[0],p=JSON.parse(node.inputs.project);
assert.equal(JSON.stringify(b),original);
assert.equal(p.id,b.id);assert.equal(p.settings.seed,123);
assert.deepEqual(p.run,{operation:"generate",upto:-1,only:-1,kind:"",region:"",client_token:"token-test"});
assert.equal(node.class_type,"ZL_H3ZeroStudioLab");
assert.equal(Object.keys(graph.prompt)[0],"h3lab-project-token-test");
assert.throws(()=>buildProjectQueuePrompt(C,{id:"no-model",segments:[{frames:124}]},"bad"),/VAE/);
const queue={queue_running:[[0,"running",buildProjectQueuePrompt(C,a,"a").prompt,{},[]]],queue_pending:[[4,"b",graph.prompt,{},[]],[1,"other",{x:{class_type:"Other"}}, {},[]]]};
assert.equal(projectQueueState(queue).projects.get(a.id).state,"running");
assert.equal(projectQueueState(queue).projects.get(b.id).position,2);
assert.equal(projectQueueState(queue).projects.get(b.id).token,"token-test");
assert.equal(projectQueueState({queue_running:[],queue_pending:[]}).busy,false);

class Editor {}
installProjects(Editor,{C,h:()=>{},ICON:{}});
const e=new Editor();
e.p=a;e.run={active:false};e.$={};e.projMeta=()=>({name:a.name});e.projQueueRefresh=()=>{};
let q={queue_running:[],queue_pending:[]},calls=[],toasts=[];
e.toast=(...args)=>toasts.push(args);
e.host={
  getRaw:async path=>{assert.equal(path,"/queue");return q;},
  get:async(path,{id})=>{assert.equal(path,"/h3lab/project");assert.equal(id,b.id);return b;},
  call:async(path,body)=>{calls.push({path,body});},
  queueSavedProject:async body=>{calls.push({body});return {prompt_id:"accepted"};}
};
const openBefore=JSON.stringify(e.p);
assert.equal((await e.projSubmit({id:b.id},"start")).prompt_id,"accepted");
assert.equal(calls.length,1);assert.equal(JSON.stringify(e.p),openBefore);
assert.equal(JSON.parse(Object.values(calls[0].body.prompt)[0].inputs.project).id,b.id);
calls=[];q=queue;
assert.equal(await e.projSubmit({id:b.id},"queue"),null);assert.equal(calls.length,0);
q={queue_running:queue.queue_running,queue_pending:[]};
assert.equal(await e.projSubmit({id:b.id},"start"),null);assert.equal(calls.length,0);
assert.equal((await e.projSubmit({id:b.id},"queue")).prompt_id,"accepted");
assert.equal(calls.length,1);
q={queue_running:[],queue_pending:[]};calls=[];
await e.projSubmit({id:a.id},"start");
assert.equal(calls[0].path,"/h3lab/project/save");
assert.equal(calls[1].body.prompt[Object.keys(calls[1].body.prompt)[0]].class_type,"ZL_H3ZeroStudioLab");
assert.equal(JSON.stringify(e.p),openBefore);
calls=[];
let resolve;
e.host.queueSavedProject=body=>{calls.push({body});return new Promise(r=>resolve=r);};
const first=e.projSubmit({id:b.id},"queue");
const second=e.projSubmit({id:b.id},"queue");
assert.equal(await second,undefined);
while(!resolve)await Promise.resolve();
resolve({prompt_id:"accepted"});await first;
assert.equal(calls.length,1);
let entries;
e.openMenu=(ev,title,x)=>entries=x;
e._projQueue=projectQueueState(queue);
e.projMenu({}, {id:b.id,name:b.name});
assert.equal(entries[0].dis,true);assert.equal(entries[1].dis,true);
console.log("Saved-project generation: snapshot, native queue, FIFO, duplicate guard, busy start, menu: PASS");
