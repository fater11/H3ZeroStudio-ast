import assert from 'node:assert/strict';
import * as C from '../web/js/h3s_core.js';
import {installUpscale} from '../web/js/h3s_upscale.js';

const p=C.normalizeProject({settings:{studio_colour:false,seg_upscale:{method:'latent',mp:2,sigma:0.4}},segments:Array.from({length:23},()=>({upscale:{method:'latent',mp:2,sigma:0.4}}))});
assert.equal(p.settings.studio_colour,false);
assert.equal(p.segments.filter(s=>s.upscale?.mp===2).length,23);
class E { mutate(cb){cb(this.p)} globScope(){return false} }
installUpscale(E,{C});
const e=new E();e.p=p;e.upList=()=>p.segments.map((_,i)=>i);
p.segments[0].upscale=null;p.segments[1].upscale.mp=4.79;
e.upSetProfile('latent',{mp:2.5});
assert.equal(p.segments[0].upscale,null);assert.equal(p.segments[1].upscale.mp,4.79);
assert.equal(p.segments[2].upscale.mp,2.5);
console.log('PASS 23 clips, colour, sync, disabled and override');
