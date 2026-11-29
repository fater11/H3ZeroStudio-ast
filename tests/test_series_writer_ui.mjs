import assert from "node:assert/strict";
import { installSeries } from "../web/js/h3s_series.js";

class MockEditor {}
installSeries(MockEditor, { C: {}, h: () => {}, ICON: {} });

const editor = new MockEditor();
editor.p = { assistant: { cfg: {} }, assets: [] };
editor.srState = {
  plan: { beats: [
    { index: 0, link: "cut" },
    { index: 1, link: "extend" },
    { index: 2, link: "cut" },
    { index: 3, link: "extend" },
  ] },
  written: { segments: [], title: "", logline: "" },
  idea: "A dancer performs three distinct street-dance phrases.",
  style: "Natural daylight.", sound: "City traffic.", extra: "",
  refIds: [], cardIds: [], cardSnaps: [],
};
editor.srNotes = () => [];
editor.srSong = () => null;
const requests = [];
editor.host = { call: async (url, body) => {
  assert.equal(url, "/h3lab/series/write");
  requests.push(body);
  return { used: "llm", written: { segments: [{ index: body.only, prompt: "action " + body.only }] } };
} };

for (let i = 0; i < 4; i++) await editor.srWriteOne(i, true);
assert.deepEqual(requests.map((r) => r.previous_prompt), ["", "action 0", "", "action 2"]);
assert.deepEqual(requests.map((r) => r.only), [0, 1, 2, 3]);
assert.deepEqual(editor.srState.written.segments.map((s) => s.prompt),
  ["action 0", "action 1", "action 2", "action 3"]);

// Rewriting a following scene must use the most recent approved predecessor.
editor.srState.written.segments[2].prompt = "edited scene 2";
await editor.srWriteOne(3, true);
assert.equal(requests.at(-1).previous_prompt, "edited scene 2");

console.log("Series writer UI: previous prompt only for extend and latest edits: PASS");
