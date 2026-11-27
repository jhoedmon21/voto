import { chromium } from "file:///C:/Users/Usuario/onpe-electoral-data/node_modules/playwright/index.mjs";

const errores = [];
const navegador = await chromium.launch();
const pagina = await navegador.newPage({ viewport: { width: 1440, height: 1100 } });
pagina.on("console", (m) => { if (m.type() === "error") errores.push(m.text()); });
pagina.on("pageerror", (e) => errores.push("pageerror: " + e.message));

await pagina.goto("http://127.0.0.1:3000/", { waitUntil: "networkidle" });
await pagina.fill('input[type="email"]', "admin@computoarequipa.gob.pe");
await pagina.fill('input[type="password"]', "Admin.Arequipa2026");
await pagina.click('button[type="submit"]');
await pagina.waitForTimeout(2500);
await pagina.goto("http://127.0.0.1:3000/#personeros", { waitUntil: "networkidle" });
await pagina.waitForTimeout(2500);

await pagina.fill('input[placeholder="Buscar distrito…"]', "TAURIA");
await pagina.waitForTimeout(1200);
await pagina.getByRole("button", { name: /TAURIA/ }).first().click();
await pagina.waitForTimeout(2000);

const t = await pagina.evaluate(() => document.body.innerText);
console.log("abre en Todas con las 2 mesas:", t.includes("009314") && t.includes("009315"));
console.log("orden Todas antes que Sin personero:", t.indexOf("Todas") < t.indexOf("Sin personero"));
console.log("cabecera 0 de 2:", /0 de 2 mesas sin personero/.test(t));
await pagina.screenshot({ path: "D:/voto/tmp_tauria.png", fullPage: true });
console.log("errores:", errores.length, errores.slice(0, 3));
await navegador.close();
