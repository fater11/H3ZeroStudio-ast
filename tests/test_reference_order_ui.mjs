import assert from "node:assert/strict";
import * as C from "../web/js/h3s_core.js";
import { H3Editor } from "../web/js/h3s_editor.js";
const assets=[
 {id:"loc",category:"location",file:"loc.png",name:"Location"},
 {id:"hero",category:"character",file:"hero.png",name:"Hero"},
 {id:"new",category:"character",file:"new.png",name:"New"},
 {id:"a1",category:"audio",file:"a1.wav",name:"Audio 1"},
 {id:"a2",category:"audio",file:"a2.wav",name:"Audio 2"}
];
const prompt="Use <Picture 1> as the location, <Picture 2> as the hero.";
const editor=Object.create(H3Editor.prototype);
editor.p=C.normalizeProject({id:"ref_order",assets,segments:[
 {id:"s1",refs:["loc","a1","hero","a2"],prompt,link:"cut"},
 {id:"s2",refs:["hero","new"],prompt:"unchanged",link:"cut"}]});
editor.sel=0;
editor.seg=(i=editor.sel)=>editor.p.segments[i];
editor.toast=()=>{};
let edits=0;
editor.mutate=fn=>{edits++;fn(editor.p);editor.p=C.normalizeProject(editor.p);};
const pictures=i=>C.orderedRefs(editor.p,editor.seg(i)).map(a=>a.id);
assert.deepEqual(pictures(0),["hero","loc"]);
assert.equal(editor.moveRef(0,"loc","hero"),true);
assert.deepEqual(pictures(0),["loc","hero"]);
assert.equal(editor.seg(0).prompt,prompt);
assert.deepEqual(C.audioRefs(editor.p,editor.seg(0)).map(a=>a.id),["a1","a2"]);
assert.equal(editor.moveRef(0,"a2","a1"),true);
assert.deepEqual(C.audioRefs(editor.p,editor.seg(0)).map(a=>a.id),["a2","a1"]);
assert.deepEqual(pictures(0),["loc","hero"]);
assert.equal(editor.moveRef(0,"loc","a1"),false);
let entries;
editor.openMenu=(e,name,items)=>{entries=items;};
editor.assetMenu({},assets[2]);
const add=entries.find(x=>x?.label?.includes("all clips")||x?.label?.includes("\u0432\u0441\u0435\u0445 \u043e\u0442\u0440\u0435\u0437\u043a\u043e\u0432"));
assert.ok(add&&!add.dis);
add.fn();
assert.deepEqual(pictures(0),["loc","hero","new"]);
assert.deepEqual(pictures(1),["hero","new"]);
assert.equal(editor.addRefAll("new"),0);
assert.equal(edits,3);
assert.equal(editor.seg(0).prompt,prompt);
assert.equal(editor.seg(1).prompt,"unchanged");
assert.equal(editor.snapOf(editor.seg(0)).refs_manual_order,true);
assert.equal(editor.newSegment(editor.seg(0)).refs_manual_order,true);
console.log("Reference order, all clips, prompt unchanged: PASS");
