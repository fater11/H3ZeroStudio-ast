import assert from "node:assert/strict";
import { installSeries } from "../web/js/h3s_series.js";
class MockEditor {}
installSeries(MockEditor, { C: {}, h: () => {}, ICON: {} });
const editor = new MockEditor();
editor.p = { assets: [{ id: "song-a", category: "audio", file: "song.mp3", duration: 60 }],
  settings: {}, assistant: { cfg: {} } };
const state = editor.srState = {
  songId: "song-a", lyrics: "", vocalLang: "ru", words: [],
  splitMode: "vocal", linkMode: "mixed", minPause: 0.35,
  manualBreaks: null, refIds: [], cardIds: [], cardSnaps: {},
  idea: "Russian singer", seconds: 60, width: 960, height: 544,
  beats: 0, overlap: 1, cutEvery: 3
};
editor.srRender = () => {};
const words = [{ word: "Можно", start: 1, end: 1.4 },
  { word: "мне.", start: 1.6, end: 2.1 }];
let calls = 0;
editor.host = { call: async (path, args) => {
  assert.equal(path, "/h3lab/series/words");
  assert.equal(args.language, "ru");
  calls++;
  return { words, lyrics: "[0:01.00] Можно мне.", backend: "faster-whisper CPU" };
} };
await editor.srAnalyzeWords();
assert.equal(state.lyrics, "[0:01.00] Можно мне.");
assert.deepEqual(state.words, words);
assert.equal(state.wordBusy, false);
assert.equal(calls, 1);
assert.equal(editor.srPayload().split_mode, "vocal");
assert.equal(editor.srPayload().min_pause, 0.35);
assert.equal(editor.srPayload().link_mode, "mixed");
assert.deepEqual(editor.srPayload().word_timestamps, words);
state.lyrics = "[Припев]\nМои настоящие слова";
await editor.srAnalyzeWords();
assert.equal(state.lyrics, "[Припев]\nМои настоящие слова",
  "Whisper must not overwrite supplied lyrics");
assert.equal(calls, 2);
state.plan = { beats: [{ start_frame: 0 }, { start_frame: 170 },
  { start_frame: 340 }] };
editor.srPlan = async () => true;
await editor.srSetSeam(0, 7.8);
assert.deepEqual(state.manualBreaks, [7.8, 340 / 24]);
console.log("Series vocal UI: transcript draft, lyric preservation, word payload, manual seams: PASS");
