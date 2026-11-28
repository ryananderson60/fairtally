// Renders site/og-image.png and the PNG favicons. Usage: node tools/og/render.js <path-to-playwright>
const path = require("path");
const { chromium } = require(process.argv[2] || "playwright");
(async () => {
  const site = path.resolve(__dirname, "../../site");
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1200, height: 630 } });
  await p.goto("file://" + path.resolve(__dirname, "og-template.html"));
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(400);
  await p.screenshot({ path: path.join(site, "og-image.png") });
  for (const [n, f] of [[32, "favicon-32.png"], [180, "apple-touch-icon.png"]]) {
    const q = await b.newPage({ viewport: { width: n, height: n } });
    const svg = require("fs").readFileSync(path.join(site, "favicon.svg"), "utf8").replace("<svg ", `<svg width="${n}" height="${n}" `);
    await q.setContent(`<style>html,body{margin:0;background:transparent}svg{display:block}</style>${svg}`);
    await q.waitForTimeout(200);
    await q.screenshot({ path: path.join(site, f), omitBackground: true });
  }
  await b.close();
})();
