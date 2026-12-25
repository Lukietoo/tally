// Records the demo video. The real app runs in an iframe on a stage (stage.html); this script
// drives it and pipes one JPEG per frame to ffmpeg. Animation is stepped per frame, not by the
// wall clock, so playback is smooth however slow the machine is.
//
//   python -m tally.seed --reset --demo-activity 90 --papers ../demo/papers
//   (then start the API and `next start`)
//   node record.js out.mp4
//   FPS=3 node record.js draft.mp4   quick draft, for checking every scene
//
// It rejects one claim and pays another, so reseed before recording again.
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const { once } = require("events");
const path = require("path");

const OUT = process.argv[2] || "tally-demo.mp4";
const WEB = process.env.TALLY_WEB || "http://localhost:3000";
const API = process.env.TALLY_API || "http://localhost:8000";
const PAPERS = process.env.TALLY_PAPERS || path.join(__dirname, "papers");
const FPS = Number(process.env.FPS || 30);
const K = 1.45, APP = { w: 1324, h: 679 }, VIEW = { w: 1920, h: 984 }; // keep in step with stage.html
const inOut = (t) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2);
const out = (t) => 1 - (1 - t) ** 3;
const mix = (a, b, t) => a + (b - a) * t;
const clamp = (t) => Math.max(0, Math.min(1, t));
const secs = (s) => Math.max(1, Math.round(s * FPS));

(async () => {
  const claims = await (await fetch(`${API}/claims?limit=500`)).json();
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, colorScheme: "light" });
  page.setDefaultTimeout(10000);
  // Serve the stage from the app's own origin so the iframe behaves like a normal tab.
  await page.route("**/__demo/**", (route) => {
    const file = path.join(__dirname, new URL(route.request().url()).pathname.replace("/__demo/", ""));
    return route.fulfill({ path: file });
  });
  await page.route("**/__papers/*.png", (route) => route.fulfill({ path: path.join(PAPERS, path.basename(new URL(route.request().url()).pathname)) }));
  await page.goto(`${WEB}/__demo/stage.html`);
  await page.evaluate(async (c) => { await window.buildWall(c); await document.fonts.load('500 38px "Public Sans"'); }, claims);
  await page.evaluate((u) => { document.getElementById("app").src = u; }, `${WEB}/`);
  const app = page.frameLocator("#app");
  await app.locator("[data-claim]").first().waitFor();
  const frame = page.frames().find((f) => f.parentFrame());
  await frame.waitForLoadState("networkidle");

  const ff = spawn("ffmpeg", [
    "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(FPS), "-c:v", "mjpeg", "-i", "-",
    "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart", OUT,
  ], { stdio: ["pipe", "inherit", "inherit"] });

  let frames = 0;
  const s = {
    wall: { z: 0, rx: 0, rz: 0, x: 0, y: 0 }, fade: 0, fly: 0, ground: 0,
    cam: { x: APP.w / 2, y: APP.h / 2, z: 1 }, pan: { x: 0, y: 0 },
    caption: "", capOn: 0, x: 1500, y: 760, press: 0, curOn: 0,
  };
  const pan = () => {
    const k = K * s.cam.z;
    s.pan = {
      x: Math.max(VIEW.w - APP.w * k, Math.min(0, VIEW.w / 2 - s.cam.x * k)),
      y: Math.max(VIEW.h - APP.h * k, Math.min(0, VIEW.h / 2 - s.cam.y * k)),
    };
  };
  const shot = async () => {
    pan();
    await page.evaluate((v) => window.setStage(v), s);
    return page.screenshot({ type: "jpeg", quality: 93 });
  };
  const write = async (jpg, n = 1) => {
    for (let i = 0; i < n; i++) {
      if (!ff.stdin.write(jpg)) await once(ff.stdin, "drain");
      frames++;
    }
  };
  const hold = async (t) => write(await shot(), secs(t));
  const animate = async (t, step, ease = inOut) => {
    const n = secs(t);
    for (let i = 1; i <= n; i++) { await step(ease(i / n)); await write(await shot()); }
  };
  const caption = async (text) => {
    if (s.caption) await animate(0.1, (t) => { s.capOn = 1 - t; });
    s.caption = text;
    await animate(0.15, (t) => { s.capOn = t; }, out);
  };
  const box = (loc) => loc.evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });
  const zoom = async (to, t = 0.7) => { const c = { ...s.cam }; await animate(t, (k) => { s.cam = { x: mix(c.x, to.x, k), y: mix(c.y, to.y, k), z: mix(c.z, to.z, k) }; }); };
  const wide = (t = 0.5) => zoom({ x: APP.w / 2, y: APP.h / 2, z: 1 }, t);
  const settle = async () => { await frame.waitForLoadState("networkidle"); await page.waitForTimeout(200); };
  const point = async (loc) => {
    await loc.waitFor();
    const b = await box(loc);
    pan();
    const [x0, y0] = [s.x, s.y];
    const [x1, y1] = [s.pan.x + K * s.cam.z * (b.x + Math.min(b.w / 2, 70)), s.pan.y + K * s.cam.z * (b.y + b.h * 0.6)];
    await animate(0.5, (t) => { s.x = mix(x0, x1, t); s.y = mix(y0, y1, t); s.curOn = Math.max(s.curOn, t); });
  };
  const press = async (act) => {
    await animate(0.08, (t) => { s.press = t; });
    await act();
    await settle();
    await animate(0.08, (t) => { s.press = 1 - t; });
  };
  const click = async (loc, ready) => {
    await point(loc);
    await press(async () => { await loc.evaluate((el) => el.click()); if (ready) await ready(); }); // real clicks miss inside a scaled iframe
  };
  const seen = (text) => () => app.getByText(text).first().waitFor();
  const thumb = (id) => app.locator(`[data-claim="${id}"]`);

  // ---- the wall: close up, pull back, and only the flagged receipts stay
  const LAST = { z: -4450, rx: 0, rz: 0, x: 0, y: 0 };
  s.caption = `${claims.length} travel receipts from one hackathon`;
  s.capOn = 1;
  const OPEN = 3.6;
  for (let i = 0; i < OPEN * FPS; i++) {
    const t = i / FPS;
    const k = inOut(clamp(t / 3.2)) * 0.94 + clamp(t / OPEN) * 0.06;
    s.wall = { z: mix(780, LAST.z, k), rx: mix(46, 0, k), rz: mix(-22, 0, k), x: mix(120, 0, k), y: mix(-40, 0, k) };
    s.fade = clamp((t - 1.7) / 1.5);
    if (t > 2.2) s.caption = `${claims.filter((c) => c.status === "flagged").length} of them need a second look`;
    await write(await shot());
  }
  s.wall = LAST; s.fade = 1;
  await hold(0.3);

  // ---- they fly into the app, onto their own thumbnails
  const landing = await frame.evaluate(() => Object.fromEntries([...document.querySelectorAll("[data-claim]")].map((b) => {
    const r = b.getBoundingClientRect();
    return [b.dataset.claim, { x: r.x, y: r.y, w: r.width, h: r.height, src: b.querySelector("img").src }];
  })));
  const hide = await frame.addStyleTag({ content: "[data-claim] { opacity: 0 }" });
  await page.evaluate(([w, to]) => window.liftOff(w, to), [LAST, landing]);
  await animate(1.5, (t) => { s.fly = t; s.ground = inOut(clamp((t - 0.25) / 0.6)); }, (t) => t);
  await hide.evaluate((el) => el.remove());
  s.fly = 2; // the real thumbnails take over
  await hold(0.5);

  // ---- a fare that is under the cap but far above everyone else's
  await caption("This fare is under the $600 cap, so the cap alone would miss it");
  await click(thumb(173), seen("Chloe Evans paid"));
  await hold(0.7);
  await zoom({ x: 760, y: 320, z: 1.45 });
  await hold(1.9);
  await wide();

  // ---- the same photo again with a different amount
  await click(thumb(402), seen("Jon Kim sent"));
  await caption("The same photo was sent twice, with a higher amount the second time");
  await hold(0.6);
  await zoom({ x: 330, y: 390, z: 1.5 });
  await hold(1.8);
  await wide();
  await caption("Rejecting it brings up the next one");
  await click(app.getByRole("button", { name: "Reject" }), () => thumb(402).waitFor({ state: "detached" }));
  await hold(0.9);

  // ---- too early
  await click(thumb(51), seen("Fern Lopez"));
  await caption("These fries were bought seven weeks before the hackathon");
  await hold(2.0);

  // ---- approve, then pay as someone else
  await click(app.getByRole("link", { name: "All claims" }), seen("403 claims"));
  await click(app.getByRole("tab", { name: /^Ready/ }), seen("293 claims"));
  await caption("An organizer approves a claim, and only the controller can pay it");
  await click(app.locator('main a[href^="/claims/"]').first(), seen("checks passed"));
  await click(app.getByRole("button", { name: /^Approve/ }), seen("Only the controller"));
  await hold(0.4);
  const role = app.getByLabel("Demo role");
  await point(role);
  await press(() => role.selectOption("controller"));
  await click(app.getByRole("button", { name: /^Pay/ }), seen("The ledger entries are below"));
  await hold(0.7);

  await click(app.getByRole("link", { name: "Ledger" }), seen("Debits and credits match"));
  await caption("The payment is now in the ledger");
  await hold(0.5);
  await zoom({ x: 1000, y: 430, z: 1.42 });
  await hold(2.0);

  ff.stdin.end();
  await once(ff, "close");
  await browser.close();
  console.log(`${OUT}: ${frames} frames, ${(frames / FPS).toFixed(1)} s`);
})().catch((e) => { console.error(e); process.exit(1); });
