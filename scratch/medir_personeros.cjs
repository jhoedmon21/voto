/* Mide el peso vertical de cada bloque de la página de personeros. */
const { chromium } = require("C:/Users/Usuario/onpe-electoral-data/node_modules/playwright");

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto("http://127.0.0.1:3000", { waitUntil: "networkidle" });
  await page.fill('input[type="email"]', "admin@computoarequipa.gob.pe");
  await page.fill('input[type="password"]', "Admin.Arequipa2026");
  await page.click('button[type="submit"]');
  await page.waitForTimeout(2500);
  await page.goto("http://127.0.0.1:3000/#personeros", { waitUntil: "networkidle" });
  await page.waitForTimeout(4000);

  const datos = await page.evaluate(() => {
    const main = document.querySelector("main") || document.body;
    const hijos = [...main.querySelectorAll(":scope > div > *")];
    const filas = hijos.map((el) => {
      const r = el.getBoundingClientRect();
      const aria = el.getAttribute("aria-label");
      const titulo =
        el.querySelector("h2, h1")?.textContent?.trim() ||
        el.textContent?.trim().slice(0, 48) ||
        "(bloque)";
      return {
        etiqueta: aria || titulo,
        alto: Math.round(r.height),
        tope: Math.round(r.top + window.scrollY),
      };
    });
    return { total: document.documentElement.scrollHeight, filas };
  });

  console.log(JSON.stringify(datos, null, 2));
  await browser.close();
})();
