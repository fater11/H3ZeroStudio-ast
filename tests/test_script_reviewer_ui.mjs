import assert from "node:assert/strict";
import {installSeries} from "../web/js/h3s_series.js";
class MockEditor {}
installSeries(MockEditor,{C:{},h:()=>{},ICON:{}});
const e=new MockEditor();
e.p={id:"review-ui",assistant:{cfg:{}},assets:[]};
e.srState={idea:"Dancer",plan:{beats:[{index:0,link:"cut"},{index:1,link:"extend"}]},
  written:{segments:[{index:0,prompt:"old one"},{index:1,prompt:"old two"}]},
  useLlm:true,reviewAuto:true,reviewFix:true,reviewCycles:2,reviewModel:"review-model",refIds:[],cardIds:[],cardSnaps:{},
  writeStop:false,writerFailures:{}};
e.srSong=()=>null;
e.srNotes=()=>[];
e.srStatus=()=>{};
e.srRender=()=>{};
e.toast=()=>{};
e.srSaveDraft=()=>{};
let calls=0;
e.srWriterRequest=async (body)=>{
  calls++;
  assert.equal(body.writer_mode,"review");
  assert.equal(body.review_fix,true);
  assert.equal(body.review_cycles,2);
  assert.equal(body.api_model,"review-model");
  assert.equal(body.review_refs.length,2);
  assert.equal(body.written.review,undefined);
  const review={status:"passed",complete:true,changed_indices:[1],critical:0,warnings:0};
  return {review,written:{segments:[body.written.segments[0],{index:1,prompt:"fixed two"}],review}};
};
assert.equal(await e.srReview(e.srState,{api_model:"writer-model"}),true);
assert.equal(e.srState.written.segments[1].prompt,"fixed two");
assert.equal(e.srState.reviewContext,e.srReviewKey());
e.srState.written.segments[0].prompt="manually edited";
assert.notEqual(e.srState.reviewContext,e.srReviewKey());
await e.srReviewManual();
assert.equal(calls,2);
assert.equal(e.srState.writeBusy,false);
const prior=e.srState.written;
e.srWriterRequest=async ()=>{
  e.srState.written.segments[0].prompt="edit during request";
  return {review:{status:"passed"},written:{segments:[{index:0,prompt:"stale"},{index:1,prompt:"stale"}]}};
};
assert.equal(await e.srReview(),false);
assert.equal(e.srState.written,prior);
assert.equal(e.srState.written.segments[0].prompt,"edit during request");
// Automatic review only after a fully written script.
let reviewed=0;
e.srReview=async()=>{reviewed++;return true;};
e.srState.written={segments:[]};
e.srEnsureDirector=async()=>true;
e.srWriteOneSafe=async(k,st)=>{st.written.segments[k]={index:k,prompt:"new "+k};};
await e.srWrite();
assert.equal(reviewed,1);
e.srState.reviewAuto=false;
await e.srWrite();
assert.equal(reviewed,1);
console.log("Reviewer UI: settings, manual and automatic review, stale results and preservation: PASS");
