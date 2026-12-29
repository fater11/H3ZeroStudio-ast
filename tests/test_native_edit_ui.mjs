import assert from "node:assert/strict";
import * as C from "../web/js/h3s_core.js";
import {installRegions} from "../web/js/h3s_regions.js";
import {needsLegacyVideoAssembly} from "../web/js/h3s_menus.js";
class Editor {
  items(){return C.plan(this.p);}
  seg(i){return this.p.segments[i];}
  mutate(fn){fn(this.p);}
  isStale(){return false;}
  renderTimeline(){}
  renderAll(){}
  toast(){}
}
installRegions(Editor,{C});
const e=new Editor();
e.p=C.normalizeProject({segments:[0,1,2].map(i=>({id:"s"+i,frames:124,link:"cut",prompt:"p",result:{video:{filename:"a.mp4"}}}))});
const before=JSON.stringify(e.p.segments);
const id=e.replaceScene(1);
assert.ok(id);
const r=e.region(id);
assert.equal(r.start,124);
assert.equal(r.end,248);
assert.ok(r.native_edit && r.keep_audio);
const tk=e.maskedRetake(177);
assert.ok(e.region(tk).keep_audio);
assert.equal(JSON.stringify(e.p.segments),before);
const normalized=C.normalizeProject(e.p);
assert.ok(normalized.regions[0].native_edit);
const sig=C.regionSig(e.p,r);
assert.notEqual(C.regionSig(e.p,{...r,native_edit:false}),sig);
r.active_take="test";
assert.equal(needsLegacyVideoAssembly(e.p,e.items()),false);
console.log("PASS replace, masked retake, fixed timing, signature, stream");
