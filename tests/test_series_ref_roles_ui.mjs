import assert from "node:assert/strict";
import * as C from "../web/js/h3s_core.js";
import { installSeries } from "../web/js/h3s_series.js";
class MockEditor {}
installSeries(MockEditor, { C, h: () => {}, ICON: {} });
const e=new MockEditor();
e.p=C.normalizeProject({id:"ref_roles",assets:[
 {id:"look",name:"Lookbook",category:"character",file:"look.png"},
 {id:"face",name:"Face photo",category:"character",file:"face.png"},
 {id:"location",name:"Club",category:"location",file:"club.png"}],
 segments:[{id:"s1",frames:124}]});
e.srState={refIds:["look","face","location"],refRoles:{look:{role:"appearance",subject:1},face:{role:"face",subject:1},location:{role:"location"}},cardIds:[],cardSnaps:{},songId:""};
assert.deepEqual(e.srNotes(),["<Picture 1> - role=appearance; subject=1","<Picture 2> - role=face; subject=1","<Picture 3> - role=location"]);
e.srState.refIds=["face","look","location"];
assert.deepEqual(e.srNotes(),["<Picture 1> - role=face; subject=1","<Picture 2> - role=appearance; subject=1","<Picture 3> - role=location"]);
delete e.srState.refRoles.location;
assert.match(e.srNotes()[2],/metadata only/);
const store=new Map();
Object.defineProperty(globalThis,"sessionStorage",{configurable:true,value:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)}});
e.srState.idea="A story";e.srSaveDraft();
assert.deepEqual(e.srLoadDraft().refRoles,e.srState.refRoles);
console.log("Reference roles follow asset IDs and persist in draft: PASS");

e.srState.refIds=["face","missing1","look","face","missing2"];
assert.deepEqual(e.srActiveRefIds(),["face","look"]);
assert.deepEqual(e.srNotes(),["<Picture 1> - role=face; subject=1","<Picture 2> - role=appearance; subject=1"]);
assert.deepEqual(e.srPayload().refs,["face","look"]);
console.log("Stale and duplicate reference IDs excluded: PASS");
