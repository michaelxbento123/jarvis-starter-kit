// Opens the dashboard the way an iPhone would (Safari engine, iPhone screen size) and checks that it
// loads without errors. Used by the automatic GitHub tests; saves a screenshot for review.
import { webkit, chromium, devices } from "playwright";

const url = process.env.JARVIS_URL || "http://127.0.0.1:8765/app/";
const engine = (process.env.BROWSER || "webkit") === "chromium" ? chromium : webkit;
const out = process.env.SHOT || "phone.png";

const browser = await engine.launch();
const page = await browser.newPage({ ...devices["iPhone 13"] });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource|WebSocket/i.test(m.text())) errors.push(m.text()); });

const resp = await page.goto(url, { waitUntil: "load", timeout: 60000 });
await page.waitForTimeout(4000);
await page.screenshot({ path: out, fullPage: true });

const status = resp ? resp.status() : 0;
const text = (await page.locator("body").innerText()).trim();
const width = await page.evaluate(() => document.documentElement.scrollWidth);
await browser.close();

console.log(`status=${status} text_chars=${text.length} page_width=${width} errors=${errors.length}`);
errors.forEach((e) => console.log("ERROR:", e));
const problems = [];
if (status !== 200) problems.push(`dashboard answered ${status}`);
if (text.length < 20) problems.push("dashboard showed (almost) no text");
if (width > 400) problems.push(`page is ${width}px wide on a 390px phone (sideways scrolling)`);
if (errors.length) problems.push(`${errors.length} script error(s)`);
if (problems.length) { console.log("FAILED: " + problems.join("; ")); process.exit(1); }
console.log("PASSED: the phone dashboard loads cleanly");
