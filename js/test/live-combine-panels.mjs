// In a live JupyterLab: selections in several panels combined (Trellis(link=, combine=)), in a
// wrap shown a page at a time. Python selects in a panel of the last page and in one shown: what
// is in both stands out here; a brush drawn in a third reaches Python; the header's switch sets
// Trellis.combine, and Trellis.combine the header. The notebook's cells:
//
//   from anytrellis import Trellis
//   from anytrellis.datasets import load
//   t = Trellis(load("gapminder"), wrap="year", cols=3, rows=1, link="country", combine="all",
//               panel_height=220).points(x="fertility", y="life_expect", color="region")
//   display(t)
//   t.select(x=(6, 9), panel="1955"); t.select(x=(0, 3), panel="2005");
//
//   node test/live-combine-panels.mjs <notebook url> [screenshot] [chromium]
import { chromium } from "@playwright/test";

const [, , url, shot, exe] = process.argv;
const browser = await chromium.launch({ executablePath: exe, args: ["--enable-unsafe-webgpu", ...(process.platform === "darwin" ? ["--use-angle=metal"] : ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])] });
const page = await browser.newPage({ viewport: { width: 1280, height: 1100 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
const failures = [];
const check = (ok, what) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failures.push(what);
};
await page.goto(url);
await page.waitForSelector(".jp-Notebook", { timeout: 60000 });
await page.waitForTimeout(2000);
await page.click("text=Run", { timeout: 10000 });
await page.click("text=Run All Cells");
await page.waitForSelector(".atr-root[data-renderer]", { timeout: 90000 });
await page.waitForTimeout(2500);
const root = page.locator(".atr-root").first();
const said = () => root.locator("[data-chip='select'] > span").textContent({ timeout: 3000 }).catch(() => null);
const press = async (name) => {
  await root.locator("[data-chip='select'] button", { hasText: new RegExp(`^${name}$`) }).click();
  await page.waitForTimeout(700);
};
async function run(code) {
  const cells = await page.$$(".jp-Cell");
  await cells[cells.length - 1].click({ position: { x: 5, y: 5 } });
  await page.keyboard.press("Escape");
  await page.keyboard.press("b");
  await page.keyboard.press("Enter");
  await page.keyboard.type(code);
  await page.keyboard.press("Shift+Enter");
  await page.waitForTimeout(1500);
  const outs = await page.$$eval(".jp-OutputArea-output", (o) => o.map((x) => x.textContent.trim()));
  return outs[outs.length - 1];
}

const first = await said();
check(first === "16 values of country in both selections", `two from Python, one on the last page: ${first}`);
if (shot) await page.screenshot({ path: shot });
await root.scrollIntoViewIfNeeded();
const box = await root.locator(".atr-stage").boundingBox();
const at = (fx, fy) => [box.x + box.width * fx, box.y + box.height * fy];
await page.mouse.click(...at(0.64, 0.2));
await page.keyboard.press("s");
await page.mouse.move(...at(0.4, 0.3)); // the second panel
await page.mouse.down();
await page.mouse.move(...at(0.57, 0.6), { steps: 10 });
await page.mouse.up();
await page.waitForTimeout(800);
const third = await said();
const n = await run("print(t.selected()['country'].n_unique(), len(t.selection))");
check(/in all 3 selections$/.test(third) && n === `${parseInt(third)} 3`, `a third, drawn here: ${third}; Python: ${n}`);
await press("Don't combine");
check((await run("print(t.combine, t.selection['panel'])")) === "None 1960", "Don't combine: Python knows, the last stays");
await run("t.combine = 'all'");
await run("t.select(x=(6, 9), panel='1955');");
check(/in both selections$/.test(await said()), `Trellis.combine from Python: ${await said()}`);
await press("Clear all");
check((await run("print(t.selection)")) === "None", "Clear all: none");
check(errors.length === 0, `no page errors (${errors.join("; ")})`);
await browser.close();
if (failures.length) process.exit(1);
