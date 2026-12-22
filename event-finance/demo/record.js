// Records the demo video. The real app runs in an iframe on a stage (stage.html); this script
// drives it and pipes one JPEG per frame to ffmpeg. Animation is stepped per frame, not by the
// wall clock, so playback is smooth however slow the machine is.
//
//   python -m tally.seed --reset --demo-activity 90   (then start the API and `next start`)
//   node record.js out.mp4
//   node record.js --stills dir      only the opening, as a few JPEGs, for checking the design
//
// It rejects one claim and releases another, so reseed before recording again.
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const { once } = require("events");
const fs = require("fs");
const path = require("path");

const STILLS = process.argv[2] === "--stills" ? process.argv[3] : null;
const OUT = STILLS ? null : process.argv[2] || "tally-demo.mp4";
const WEB = process.env.TALLY_WEB || "http://localhost:3000";
const API = process.env.TALLY_API || "http://localhost:8000";
const FPS = 30;
const inOut = (t) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2);
const out = (t) => 1 - (1 - t) ** 3;
const mix = (a, b, t) => a + (b - a) * t;
const clamp = (t) => Math.max(0, Math.min(1, t));
const DRY = !!process.env.DRY; // walk through every step without filming
const secs = (s) => Math.max(1, DRY ? 1 : Math.round(s * FPS));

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
  await page.goto(`${WEB}/__demo/stage.html`);
  await page.evaluate(async (c) => { window.buildWall(c); await document.fonts.load("600 20px Geist"); await document.fonts.load("500 10px Plex"); await document.fonts.load("600 10px Plex"); }, claims);
  await page.evaluate((u) => { document.getElementById("app").src = u; }, `${WEB}/`);
  const app = page.frameLocator("#app");
  await app.getByText("Detection scoreboard").waitFor();
  const frame = page.frames().find((f) => f.parentFrame());
  await frame.waitForLoadState("networkidle");

  const ff = OUT && spawn("ffmpeg", [
    "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(FPS), "-c:v", "mjpeg", "-i", "-",
    "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", OUT,
  ], { stdio: ["pipe", "inherit", "inherit"] });

  let frames = 0;
  const s = {
    wall: { on: 1, z: 0, rx: 0, rz: 0, x: 0, y: 0 }, scan: 0, shade: 1, h1: 1, h2: 0, lift: 0,
    win: { on: 0, y: 1100, rx: 40, scale: 0.9 }, cam: { x: 640, y: 360, z: 1 },
    caption: "", capOn: 0, x: 1250, y: 700, press: 0, curOn: 0, end: 0,
  };
  const shot = async () => {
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

  // The opening, as a pure function of time so stills and video always agree.
  const OPEN = 5.4;
  const opening = (t) => {
    const pull = inOut(clamp(t / 2.9)) * 0.88 + clamp(t / OPEN) * 0.12;
    s.wall = { on: 1, z: mix(350, -3750, pull), rx: mix(48, 24, pull), rz: mix(-24, -9, pull), x: mix(260, 40, pull), y: mix(-60, -260, pull) };
    s.scan = clamp((t - 0.6) / 1.5);
    s.lift = inOut(clamp((t - 0.9) / 0.5));
    s.h2 = clamp((t - 1.2) / 0.35);
    s.h1 = 1;
    const up = out(clamp((t - 3.7) / 1.5));
    s.win = { on: up, y: mix(1000, 0, up), rx: mix(50, 0, up), scale: mix(0.86, 1, up) };
    const gone = 1 - clamp((t - 3.6) / 0.4);
    s.h1 *= gone; s.h2 *= gone; s.shade = mix(0.55, mix(1, 0.8, pull), gone);
    s.wall.on = mix(0.3, 1, 1 - clamp((t - 4.0) / 1.2));
  };

  if (STILLS) {
    fs.mkdirSync(STILLS, { recursive: true });
    for (const t of [0, 0.8, 1.5, 2.1, 3.0, 3.6, 4.1, 4.5, 5.4]) { opening(t); fs.writeFileSync(path.join(STILLS, `${t.toFixed(1)}.jpg`), await shot()); }
    await browser.close();
    return;
  }

  const caption = async (html) => {
    if (s.caption) await animate(0.13, (t) => { s.capOn = 1 - t; });
    s.caption = html;
    if (html) await animate(0.22, (t) => { s.capOn = t; }, out);
  };
  const scrollY = () => frame.evaluate(() => window.scrollY);
  const scrollTo = async (target, t = 0.6) => {
    const from = await scrollY();
    const max = await frame.evaluate(() => document.documentElement.scrollHeight - innerHeight);
    const to = Math.max(0, Math.min(target, max));
    if (Math.abs(to - from) > 2) await animate(t, (k) => frame.evaluate((y) => window.scrollTo(0, y), mix(from, to, k)));
  };
  // Position of an element inside the app, in app pixels.
  const inApp = (loc) => loc.evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2, cx: r.x + Math.min(r.width / 2, 120) }; });
  const zoom = async (to, t = 0.7) => { const c = { ...s.cam }; await animate(t, (k) => { s.cam = { x: mix(c.x, to.x, k), y: mix(c.y, to.y, k), z: mix(c.z, to.z, k) }; }); };
  const wide = (t = 0.5) => zoom({ x: 640, y: 360, z: 1 }, t);
  const reveal = async (loc, at = 360) => scrollTo((await scrollY()) + (await inApp(loc)).y - at);
  const click = async (loc, ready) => {
    await loc.waitFor();
    // Only called with the camera wide, where one app pixel is 1.2 stage pixels.
    const b = await inApp(loc);
    const [x0, y0, x1, y1] = [s.x, s.y, 192 + 1.2 * b.cx, 58 + 1.2 * b.y];
    await animate(0.42, (t) => { s.x = mix(x0, x1, t); s.y = mix(y0, y1, t); s.curOn = Math.max(s.curOn, t); });
    await animate(0.07, (t) => { s.press = t; });
    await loc.evaluate((el) => el.click()); // real clicks miss inside a scaled iframe
    if (ready) await ready();
    await frame.waitForLoadState("networkidle");
    await page.waitForTimeout(250); // let real-time CSS transitions finish between frames
    await animate(0.07, (t) => { s.press = 1 - t; });
  };
  const seen = (text) => () => app.getByText(text).first().waitFor();
  const link = (href) => app.locator(`main a[href="${href}"]`).first();
  const nav = (name) => app.locator("aside").getByRole("link", { name });

  for (let i = 0; i < OPEN * FPS; i += DRY ? 20 : 1) { opening(i / FPS); await write(await shot()); }

  // The wall stands still while the app is up: swap it for a picture of itself, which draws faster.
  const pose = structuredClone(s);
  s.win.on = 0;
  const still = (await shot()).toString("base64");
  await page.evaluate((b) => { document.getElementById("bg").style.background = `url(data:image/jpeg;base64,${b})`; }, still);
  Object.assign(s, pose, { wall: { ...pose.wall, on: 0 }, shade: 0 });

  await caption("Every claim checked. <em>Every flag explained.</em>");
  await hold(1.3);

  // An inflated fare that stays under the cap
  await click(app.getByRole("link", { name: /All flagged/ }), seen("20 shown"));
  await reveal(link("/claims/173"));
  await click(link("/claims/173"), seen("Claim #173"));
  await frame.evaluate(() => window.scrollTo(0, 0));
  await caption("$541 is under the $600 limit. <em>Others paid $181.</em>");
  const fare = await inApp(app.getByText("Fare vs peers").first());
  await zoom({ x: fare.x + 60, y: fare.y + 90, z: 1.75 });
  await hold(2.2);
  await caption("");
  await wide();

  // A resubmitted receipt
  await click(nav("Claims"), seen("403 shown"));
  await click(app.getByRole("tab", { name: /^Flagged/i }), seen("20 shown"));
  await click(link("/claims/401"), seen("Claim #401"));
  await frame.evaluate(() => window.scrollTo(0, 0));
  await caption("Same receipt, edited and resubmitted. <em>Caught by its image.</em>");
  const dup = await inApp(app.getByText("Duplicate image").first());
  await zoom({ x: dup.x - 60, y: dup.y + 90, z: 1.6 });
  await hold(2.2);
  await caption("");
  await wide();

  // Approve, then pay as the controller
  await click(nav("Claims"), seen("403 shown"));
  await click(app.getByRole("tab", { name: /^Ready/i }), seen("293 shown"));
  await caption("One person approves. <em>Another one pays.</em>");
  await click(app.locator('main a[href^="/claims/"]').first(), seen("Decision"));
  const approve = app.getByRole("button", { name: "Approve" });
  await reveal(approve, 470);
  await click(approve, () => app.getByRole("button", { name: /Release/ }).waitFor());
  await click(app.getByRole("radio", { name: "Controller" }));
  await click(app.getByRole("button", { name: /Release/ }), seen("Released by the controller"));
  await scrollTo(9999);
  await hold(0.9);

  await click(nav("Ledger"), seen("Account balances"));
  await frame.evaluate(() => window.scrollTo(0, 0));
  await caption("Every payment lands in a ledger <em>that has to balance.</em>");
  await zoom({ x: 900, y: 200, z: 1.35 });
  await hold(1.6);
  await wide(0.4);

  // The window drops away and the wall of receipts returns
  await caption("");
  await page.evaluate(() => { document.getElementById("bg").style.background = ""; });
  s.shade = pose.shade;
  await animate(1.0, (t) => {
    s.curOn = 1 - clamp(t * 3);
    s.win = { on: 1, y: mix(0, 1100, t), rx: mix(0, 40, t), scale: mix(1, 0.88, t) };
    s.wall.on = mix(0.3, 1, t);
    s.end = clamp((t - 0.55) / 0.45);
  });
  s.win.on = 0;
  const w = { ...s.wall };
  await animate(2.8, (t) => { s.wall.z = w.z + 260 * t; }, (t) => t);

  ff.stdin.end();
  await once(ff, "close");
  await browser.close();
  console.log(`${OUT}: ${frames} frames, ${(frames / FPS).toFixed(1)} s`);
})().catch((e) => { console.error(e); process.exit(1); });
