import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import assert from "node:assert/strict";
const { chromium } = createRequire(import.meta.url)("playwright");
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const server = http.createServer((req, res) => {
  const file = path.resolve(root, "." + decodeURIComponent(req.url.split("?")[0]));
  if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
    res.writeHead(404); res.end(); return;
  }
  res.writeHead(200, { "Content-Type": file.endsWith(".js") ? "text/javascript; charset=utf-8" : file.endsWith(".html") ? "text/html; charset=utf-8" : "application/octet-stream", "Cache-Control":"no-store" });
  fs.createReadStream(file).pipe(res);
});
await new Promise(r => server.listen(0, "127.0.0.1", r));
let browser;
try {
  browser = await chromium.launch({ channel: "chrome", headless: true });
  for (const [w,h,scale] of [[1920,1080,100],[1366,768,100],[1920,1080,125],[2560,1440,100],[1600,900,100],[1366,768,90]]) {
    const page = await browser.newPage({ viewport: {width:w,height:h} });
    try {
      page.on("pageerror", e => console.error("PAGE",e.message));
      await page.goto("http://127.0.0.1:"+server.address().port+"/tests/harness/studio_layout.html?w="+w+"&h="+h+"&scale="+scale);
      await page.waitForFunction(() => window.__H3_STUDIO__?.last, null, {timeout: 20000});
      const result = await page.evaluate(() => {
        const ed=window.__H3_STUDIO__.ed;
        ed.renderHeader(); ed.renderHeader();
        ed._modernError="Long Writer error: "+"canonical description differs ".repeat(20);
        ed.renderModernStatus();
        const q=ed.$.modernQuick, ribbon=ed.$.modernRibbon, head=ed.$.head;
        const buttons=()=>[...q.querySelectorAll("button")];
        const fullTitle=ed.$.modernState.title===ed._modernError;
        const bound=ribbon.getBoundingClientRect();
        const contained=[...ribbon.querySelectorAll("button, .h3l-modern-state, .h3l-modern-progress, .h3l-modern-metric")].every(el=>{
          const r=el.getBoundingClientRect();return r.left>=bound.left-2&&r.right<=bound.right+2&&r.top>=bound.top-2&&r.bottom<=bound.bottom+2;
        });
        const heights=[...ribbon.children].map(c=>Math.round(c.getBoundingClientRect().top));
        const count=ed.root.querySelectorAll(".h3l-head .h3l-modern-ribbon .h3l-modern-quick").length;
        const outside=ed.root.querySelectorAll(".h3l-center .h3l-modern-quick").length;
        const labels=buttons().map(b=>b.textContent);
        const previous=buttons()[0].disabled,next=buttons()[1].disabled;
        let invoked=-1;
        ed.genSegment=i=>{invoked=i};
        ed.segGenState=()=>({ok:true});
        ed.renderModernQuick();
        // Buttons are recreated; select the new generation control.
        buttons()[2].click();
        const clickOk=invoked===ed.sel;
        ed.run.active=true;
        ed.renderModernQuick();
        ed.renderModernStatus();
        const busy=buttons().slice(2,5).every(b=>b.disabled);
        const browse=buttons().slice(5).every(b=>!b.disabled);
        const activeTitle=ed.$.modernState.title===ed.$.modernState.textContent;
        return {count,outside,labels,previous,next,fullTitle,activeTitle,contained,overflow:ribbon.scrollWidth-ribbon.clientWidth,heights,clickOk,busy,browse,head:Math.round(head.getBoundingClientRect().height)};
      });
      console.log(w,h,scale,JSON.stringify(result));
      assert.equal(result.count,1); assert.equal(result.outside,0);
      assert.equal(result.labels.length,7);
      assert.ok(result.previous && result.next && result.fullTitle && result.activeTitle && result.contained && result.overflow<=2 && result.clickOk && result.busy && result.browse);
      if (w===1920 && scale===100) assert.ok(Math.max(...result.heights)-Math.min(...result.heights)<15,"Desktop ribbon forms one row");
    } finally { await page.close(); }
  }
  console.log("Modern segment ribbon: PASS");
} finally {
  if(browser) await browser.close();
  server.close();
}
