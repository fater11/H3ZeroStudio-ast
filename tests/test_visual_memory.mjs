import assert from "node:assert/strict";
import * as C from "../web/js/h3s_core.js";
import {memoryAttachPlan,bibleContext} from "../web/js/h3s_memory.js";
import {H3Editor} from "../web/js/h3s_editor.js";
const p=C.normalizeProject({id:"mem",story_bible:{text:"Maxim drives on the left",states:{s1:"Maxim wears a coat",s2:"Alice has the key"}},assets:[
{id:"hero",file:"hero.png",category:"character"},{id:"loc",file:"loc.png",category:"location"},{id:"m",file:"memory.png",category:"other",memory:{role:"wardrobe",note:"Maxim's coat",segment:"s1",key:"k",time:1.5}}],
segments:[{id:"s1",prompt:"<Picture 1>.",refs:["hero"]},{id:"s2",link:"extend",refs:["loc","hero"],prompt:"<Picture 1> and <Picture 2>."}]});
const before=C.segmentSigs(p);
const plan=memoryAttachPlan(C,p,1,"m");
assert.deepEqual(plan.refs,["hero","loc","m"]);
Object.assign(p.segments[1],plan);
assert.equal(C.orderedRefs(p,p.segments[1])[2].id,"m");
assert.match(C.composePrompt(p,1),/Visual memory <Picture 3>: retain wardrobe only/);
assert.equal(C.segmentSigs(p)[0],before[0]);
assert.notEqual(C.segmentSigs(p)[1],before[1]);
assert.match(bibleContext(p,1),/Maxim wears a coat/);
p.segments[1].link="cut";assert.doesNotMatch(bibleContext(p,1),/Maxim wears a coat/);
const e=Object.create(H3Editor.prototype);e.p=p;e.sel=1;e.items=()=>C.plan(p);
assert.match(e.astContext(1),/Maxim drives on the left/);
p.segments[1].refs=["hero","loc"];p.segments[1].prompt="<Picture 3>";
assert.throws(()=>memoryAttachPlan(C,p,1,"m"),/метки/);
p.segments[1].prompt="ok";p.segments[1].freeze={key:"f"};
assert.throws(()=>memoryAttachPlan(C,p,1,"m"),/заблокирован/);
assert.equal(C.normalizeProject(p).assets[2].memory.role,"wardrobe");
console.log("Visual memory: stable slots, cache invalidation, story scope, frozen guard PASS");
