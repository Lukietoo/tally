// Records the demo video: drives the real app and pipes one JPEG per frame to ffmpeg.
// Animation is stepped per frame (not wall clock), so playback is smooth however slow the machine is.
//
//   python -m tally.seed --reset --demo-activity 90   (then start the API and `next start`)
//   node record.js out.mp4
//
// It rejects one claim and releases another, so reseed before recording again.
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const { once } = require("events");

const OUT = process.argv[2] || "tally-demo.mp4";
const WEB = process.env.TALLY_WEB || "http://localhost:3000";
const FPS = 30;
const W = 1280;
const H = 720;
const ease = (t) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2);
const secs = (s) => Math.max(1, Math.round(s * FPS));

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1.5, colorScheme: "light" });
  const ff = spawn("ffmpeg", [
    "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(FPS), "-c:v", "mjpeg", "-i", "-",
    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", OUT,
  ], { stdio: ["pipe", "inherit", "inherit"] });

  let frames = 0;
  const state = { x: W / 2, y: H / 2, press: 0, caption: "", captionOn: 0, card: null, cardOn: 0 };

  const draw = () => page.evaluate((s) => {
    let root = document.getElementById("demo-overlay");
    if (!root) {
      root = document.createElement("div");
      root.id = "demo-overlay";
      root.style.cssText = "position:fixed;inset:0;z-index:9999;pointer-events:none;font-family:Inter,system-ui,sans-serif";
      root.innerHTML = `
        <div data-cap style="position:absolute;left:50%;bottom:32px;transform:translateX(-50%);background:#161616;color:#fff;font-size:21px;font-weight:500;letter-spacing:-.01em;padding:13px 22px;border-radius:12px;white-space:nowrap;box-shadow:0 8px 30px rgba(0,0,0,.22)"></div>
        <svg data-cur width="26" height="26" viewBox="0 0 24 24" style="position:absolute;filter:drop-shadow(0 2px 3px rgba(0,0,0,.35))"><path d="M4 2l15 11.5-6.6.9 3.8 7-3 1.6-3.8-7.1L4 20.5z" fill="#111" stroke="#fff" stroke-width="1.5"/></svg>
        <div data-card style="position:absolute;inset:0;background:#f6f6f4;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;color:#161616"></div>`;
      document.documentElement.appendChild(root);
    }
    const cap = root.querySelector("[data-cap]");
    cap.textContent = s.caption;
    cap.style.opacity = s.caption ? s.captionOn : 0;
    const cur = root.querySelector("[data-cur]");
    cur.style.left = `${s.x - 4}px`;
    cur.style.top = `${s.y - 2}px`;
    cur.style.transform = `scale(${1 - 0.18 * s.press})`;
    const card = root.querySelector("[data-card]");
    if (s.card && card.dataset.html !== s.card) { card.innerHTML = s.card; card.dataset.html = s.card; }
    card.style.opacity = s.cardOn;
  }, state);

  const write = async (jpg, n = 1) => {
    for (let i = 0; i < n; i++) {
      if (!ff.stdin.write(jpg)) await once(ff.stdin, "drain");
      frames++;
    }
  };
  const shot = async () => { await draw(); return page.screenshot({ type: "jpeg", quality: 92 }); };
  const hold = async (s) => write(await shot(), secs(s));
  const animate = async (s, step) => {
    const n = secs(s);
    for (let i = 1; i <= n; i++) { await step(ease(i / n)); await write(await shot()); }
  };
  const caption = async (text) => {
    if (state.caption) await animate(0.2, (t) => { state.captionOn = 1 - t; });
    state.caption = text;
    if (text) await animate(0.3, (t) => { state.captionOn = t; });
  };
  const scrollTo = async (target, s = 0.9) => {
    const from = await page.evaluate(() => window.scrollY);
    const max = await page.evaluate(() => document.documentElement.scrollHeight - innerHeight);
    const to = Math.max(0, Math.min(target, max));
    if (Math.abs(to - from) > 2) await animate(s, (t) => page.evaluate((y) => window.scrollTo(0, y), from + (to - from) * t));
  };
  const reveal = async (loc, at = 0.45) => {
    const box = await loc.boundingBox();
    const y = await page.evaluate(() => window.scrollY);
    await scrollTo(y + box.y + box.height / 2 - H * at);
  };
  const moveTo = async (loc, s = 0.6) => {
    const b = await loc.boundingBox();
    const [x0, y0] = [state.x, state.y];
    const [x1, y1] = [b.x + Math.min(b.width / 2, 120), b.y + b.height / 2];
    await animate(s, (t) => { state.x = x0 + (x1 - x0) * t; state.y = y0 + (y1 - y0) * t; });
    await page.mouse.move(x1, y1);
  };
  const click = async (loc, ready) => {
    await moveTo(loc);
    await animate(0.1, (t) => { state.press = t; });
    await loc.click();
    if (ready) await ready();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(250); // let real-time CSS transitions finish between frames
    await animate(0.1, (t) => { state.press = 1 - t; });
  };
  const nav = (name) => page.locator("aside").getByRole("link", { name });
  const seen = (text) => () => page.getByText(text).first().waitFor();

  const small = 'style="font-size:22px;color:#666;margin-top:14px"';
  await page.goto(WEB, { waitUntil: "networkidle" });
  await page.getByText("Detection scoreboard").waitFor();

  // Title
  state.card = `<div style="font-size:76px;font-weight:650;letter-spacing:-.04em">Tally</div><div ${small}>Travel reimbursements for a 300-person hackathon</div>`;
  state.cardOn = 1;
  await hold(2.2);
  await animate(0.5, (t) => { state.cardOn = 1 - t; });

  // Overview
  await caption("403 claims against a $150K budget");
  await hold(2.4);
  await scrollTo(9999, 1.4);
  await caption("20 problems are hidden in the data");
  await hold(2.6);

  // An inflated fare that stays under the cap
  await click(page.getByRole("link", { name: /All flagged/ }), () => page.waitForURL(/status=flagged/));
  await caption("Every flag links to its evidence");
  await hold(1.4);
  const fare = page.getByRole("link", { name: /Chloe Evans/ }).first();
  await reveal(fare);
  await click(fare, seen("Fare vs peers"));
  await page.evaluate(() => window.scrollTo(0, 0));
  await caption("$541 is under the $600 cap, but 3x what peers paid");
  await hold(3.6);
  const note = page.locator("textarea");
  await reveal(note);
  await caption("");
  await click(note);
  for (const ch of "3x the SAN median. Ask for the itinerary.") { await page.keyboard.type(ch); await write(await shot(), 1); }
  await click(page.getByRole("button", { name: "Reject" }), () => page.getByRole("button", { name: "Reject" }).waitFor({ state: "detached" }));
  await hold(1);

  // A resubmitted receipt with an edited total
  await click(nav("Claims"), () => page.waitForURL(/\/claims$/));
  await click(page.getByRole("tab", { name: /^Flagged/i }));
  const dup = page.locator('a[href="/claims/401"]').first();
  await reveal(dup);
  await click(dup, seen("Duplicate image"));
  await page.evaluate(() => window.scrollTo(0, 0));
  await caption("Resubmitted with edited details. The image still matches.");
  await hold(3.6);

  // Approve, then pay as the controller
  await click(nav("Claims"), () => page.waitForURL(/\/claims$/));
  await caption("Clean claims move fast");
  await click(page.getByRole("tab", { name: /^Ready/i }));
  await click(page.locator('main a[href^="/claims/"]').first(), seen("Decision"));
  const approve = page.getByRole("button", { name: "Approve" });
  await reveal(approve);
  await click(approve, () => page.getByRole("button", { name: /Release/ }).waitFor());
  await caption("Organizers approve. Only the controller can pay.");
  await hold(1.6);
  await click(page.getByRole("radio", { name: "Controller" }));
  await click(page.getByRole("button", { name: /Release/ }), seen("Released by the controller"));
  await scrollTo(9999);
  await hold(2);

  // Ledger
  await click(nav("Ledger"), seen("Account balances"));
  await page.evaluate(() => window.scrollTo(0, 0));
  await caption("Each payout posts balanced entries to an append-only ledger");
  await hold(2);
  await click(page.getByRole("button", { name: /expenses:travel:flight/ }));
  await hold(2);

  // End card
  await caption("");
  state.card = `<div style="font-size:60px;font-weight:650;letter-spacing:-.035em">20 of 20 caught</div><div ${small}>0 false positives on the demo event</div><div style="font-size:15px;color:#888;margin-top:44px">Next.js, FastAPI, SQLAlchemy. Fictional data, simulated payouts.</div>`;
  await animate(0.5, (t) => { state.cardOn = t; });
  await hold(3);

  ff.stdin.end();
  await once(ff, "close");
  await browser.close();
  console.log(`${OUT}: ${frames} frames, ${(frames / FPS).toFixed(1)} s`);
})().catch((e) => { console.error(e); process.exit(1); });
