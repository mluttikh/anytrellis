// In a live JupyterLab: linked plots that combine their selections (link(combine="all")). Two
// selections made in Python show what is in both; a brush drawn in the third plot narrows them
// while it moves, and Python sees the same rows; the header's buttons switch and clear. The
// notebook's cells:
//
//   from anytrellis import Trellis, link
//   from anytrellis.datasets import load
//   cars = load("cars").drop_nulls(["mpg", "horsepower"])
//   a = Trellis(cars, title="Weight", panel_height=150).points(x="weight", y="mpg")
//   b = Trellis(cars, title="Horsepower", panel_height=150).hist(x="horsepower", binwidth=10)
//   c = Trellis(cars, title="Acceleration", panel_height=150).points(x="acceleration", y="displacement")
//   both = link(a, b, c, combine="all")
//   display(a, b, c)
//   a.select(x=(3000, 4000))
//   b.select(x=(80, 119))
//
//   node test/live-combine.mjs <notebook url> [screenshot] [chromium]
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
await page.waitForFunction(() => document.querySelectorAll(".atr-root[data-renderer]").length === 3, null, { timeout: 90000 });
await page.waitForTimeout(1500);

const plot = (title) => page.locator(".atr-root", { has: page.locator(".atr-title", { hasText: title }) });
const said = (title) => plot(title).locator("[data-chip='select'] > span").textContent({ timeout: 3000 }).catch(() => null);
const press = async (title, name) => {
  await plot(title).locator("[data-chip='select'] button", { hasText: new RegExp(`^${name}$`) }).click();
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

const first = [await said("Weight"), await said("Horsepower"), await said("Acceleration")];
const rows = Number(await run("print(c.selected().height)"));
check(rows > 0 && first.every((t) => t === `${rows} rows in both selections`), `two selections from Python: ${first[2]}, as selected() has (${rows})`);

await plot("Acceleration").scrollIntoViewIfNeeded();
const box = await plot("Acceleration").locator(".atr-stage").boundingBox();
const at = (fx, fy) => [box.x + box.width * fx, box.y + box.height * fy];
await page.mouse.click(...at(0.97, 0.15));
await page.keyboard.press("s");
await page.mouse.move(...at(0.4, 0.2));
await page.mouse.down();
await page.mouse.move(...at(0.5, 0.6), { steps: 10 });
await page.waitForTimeout(400);
const during = await said("Weight");
await page.mouse.move(...at(0.6, 0.6), { steps: 10 });
await page.mouse.up();
await page.waitForTimeout(800);
const third = await said("Weight");
if (shot) await page.screenshot({ path: shot });
const now = (await run("print(a.selected().height, b.selected().height, c.selected().height, len(both._chosen))")).split(" ");
check(/in all 3 selections$/.test(during) && /in all 3 selections$/.test(third), `a third, drawn here, narrows as it moves (${during} → ${third})`);
check(now[3] === "3" && now[0] === now[1] && now[1] === now[2] && third.startsWith(`${now[0]} `), `Python has the same rows in each plot (${now.slice(0, 3)})`);

await press("Acceleration", "Clear");
check((await said("Weight")) === first[0], "Clear: its own alone");
await press("Weight", "Don't combine");
const kept = (await run("print(both.combine, sum(p.selection is not None for p in both.plots))")).split(" ");
check(kept.join() === "None,1", `Don't combine: Python knows, and one selection is left (${kept})`);
await press("Weight", "Combine");
check((await run("print(both.combine)")) === "all", "Combine again");
await press("Weight", "Clear all");
check((await run("print(any(p.selection for p in both.plots))")) === "False", "Clear all: none");
check(errors.length === 0, `no page errors (${errors.join("; ")})`);
await browser.close();
if (failures.length) process.exit(1);
