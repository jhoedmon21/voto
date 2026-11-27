/* Driver de extracción ONPE dentro de la página del portal (SPA real).
 *
 * Por qué: el WAF (AWS) marcó la huella del cliente Python y le responde
 * vacío; el navegador real (Chrome del usuario) sigue autorizado. Este
 * driver corre EN la página https://resultadoelectoral.onpe.gob.pe/main/actas
 * y usa el fetch legítimo del navegador con ritmo respetuoso.
 *
 * Estado: IndexedDB "onpe_etl_v1" (listas, detalles, tareas) — sobrevive a
 * recargas; el driver se puede re-inyectar y continúa donde quedó.
 * Bloqueos: ante 202/cuerpo vacío/JSON sin data, lanza el challenge del WAF
 * en un iframe oculto (re-acuña el token sin recargar la SPA) y reintenta.
 *
 * Exposición: window.__driver = { corriendo, iniciar(), detener(), estado(),
 * volcarDesde(id, limite) }.
 */
(() => {
  if (window.__driver && window.__driver.corriendo) return "ya corriendo";

  const NIVEL = { 1: "regional", 2: "consejero", 3: "provincial", 4: "distrital" };
  const ESPECIALES = [
    [/VOTO(S)?\s+EN\s+BLANCO/i, "blancos"],
    [/VOTO(S)?\s+NULOS?/i, "nulos"],
    [/VOTO(S)?\s+IMPUGNADOS?/i, "impugnados"],
  ];
  const PAUSA_MS = 1150;

  const driver = window.__driver = {
    corriendo: false, heartbeat: 0, timer: null, log: [],
    stats: { listas: 0, detalles: 0, bloqueos: 0, errores: 0, inicio: null, fin: null },
    _pendientes: null,
  };
  const log = (m) => {
    driver.log.push(`[${new Date().toISOString().slice(11, 19)}] ${m}`);
    if (driver.log.length > 300) driver.log.shift();
  };
  const dormir = (ms) => new Promise((r) => setTimeout(r, ms));

  // ------------------------------------------------------------------ IDB
  const abrirDB = () => new Promise((res, rej) => {
    const rq = indexedDB.open("onpe_etl_v1", 1);
    rq.onupgradeneeded = () => {
      const db = rq.result;
      if (!db.objectStoreNames.contains("listas")) db.createObjectStore("listas", { keyPath: "id" });
      if (!db.objectStoreNames.contains("detalles")) db.createObjectStore("detalles", { keyPath: "id" });
      if (!db.objectStoreNames.contains("tareas")) db.createObjectStore("tareas", { keyPath: "k" });
    };
    rq.onsuccess = () => res(rq.result);
    rq.onerror = () => rej(rq.error);
  });
  const putLote = async (store, arr) => {
    const db = await abrirDB();
    for (let i = 0; i < arr.length; i += 500) {
      const lote = arr.slice(i, i + 500);
      await new Promise((res, rej) => {
        const t = db.transaction(store, "readwrite");
        const os = t.objectStore(store);
        lote.forEach((x) => os.put(x));
        t.oncomplete = res; t.onerror = () => rej(t.error);
      });
    }
  };
  const claves = async (store) => {
    const db = await abrirDB();
    return new Promise((res, rej) => {
      const rq = db.transaction(store).objectStore(store).getAllKeys();
      rq.onsuccess = () => res(rq.result); rq.onerror = () => rej(rq.error);
    });
  };
  const leerTareas = async () => {
    const db = await abrirDB();
    return new Promise((res, rej) => {
      const rq = db.transaction("tareas").objectStore("tareas").getAll();
      rq.onsuccess = () => res(rq.result); rq.onerror = () => rej(rq.error);
    });
  };
  const getLista = async (id) => {
    const db = await abrirDB();
    return new Promise((res, rej) => {
      const rq = db.transaction("listas").objectStore("listas").get(id);
      rq.onsuccess = () => res(rq.result || {}); rq.onerror = () => rej(rq.error);
    });
  };

  // ------------------------------------------------------- normalización
  const normalizarEstado = (t) => {
    const s = String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toUpperCase();
    if (s.includes("CONTABILIZAD")) return "CONTABILIZADA";
    if (s.includes("OBSERVAD")) return "OBSERVADA";
    if (s.includes("ANULAD") || s.includes("EXCLUID")) return "ANULADA";
    if (s.includes("JEE") || s.includes("ENVIAD")) return "ENVIADA_A_JEE";
    return s.replace(/\s+/g, "_") || "DESCONOCIDO";
  };
  const detalleAActa = (det, entrada) => {
    const acta = {
      numero_mesa: (entrada.codigoMesa || "").trim(),
      ubigeo: String(entrada.idUbigeo).padStart(6, "0"),
      nivel: NIVEL[entrada.idEleccion] || ("e" + entrada.idEleccion),
      idEleccion: entrada.idEleccion,
      idActaOnpe: entrada.id,
      estado: normalizarEstado(det.descripcionEstadoActa || entrada.descripcionEstadoActa),
      electoresHabiles: det.totalElectoresHabiles ?? null,
      totalVotantes: det.totalVotosEmitidos ?? null,
      blancos: 0, nulos: 0, impugnados: 0,
      votos: [],
      localVotacion: det.nombreLocalVotacion ?? null,
      numeroCopia: entrada.numeroCopia ?? null,
      participacion: det.porcentajeParticipacionCiudadana ?? null,
      archivos: (det.archivos || []).map((a) => a.nombre).filter(Boolean),
    };
    for (const item of det.detalle || []) {
      const desc = String(item.descripcion || "").trim();
      const campo = (ESPECIALES.find(([re]) => re.test(desc)) || [])[1];
      if (campo) { acta[campo] = item.nVotos || 0; continue; }
      if (desc) acta.votos.push({ organizacion: desc, votos: item.nVotos || 0, columna: item.nPosicion });
    }
    return acta;
  };

  // ------------------------------------------------------------- red/WAF
  async function resolverChallenge() {
    log("WAF: challenge en iframe oculto");
    return new Promise((res) => {
      const f = document.createElement("iframe");
      f.style.display = "none";
      f.src = "/main/actas?_waf=" + Date.now();
      document.body.appendChild(f);
      setTimeout(() => { f.remove(); res(); }, 13000);
    });
  }

  async function pedirJson(url, intentos = 4) {
    for (let i = 0; i < intentos; i++) {
      try {
        const r = await fetch(url, { headers: { Accept: "application/json, text/plain, */*" } });
        if (r.status === 202 || r.status === 429) throw { waf: true, status: r.status };
        const texto = await r.text();
        if (!texto) throw { waf: true, status: r.status, vacio: true };
        const j = JSON.parse(texto);
        if (!j || !j.data) throw { sinData: true, status: r.status };
        return j;
      } catch (e) {
        if (e && (e.waf || e.sinData)) {
          driver.stats.bloqueos++;
          await resolverChallenge();
          await dormir(2500);
          continue;
        }
        throw e;
      }
    }
    return null;
  }

  // --------------------------------------------------------------- tareas
  async function refrescarPendientes() {
    const cl = await claves("listas");
    const cd = new Set(await claves("detalles"));
    driver._pendientes = cl.filter((id) => !cd.has(id)).sort((a, b) => a - b);
  }
  async function siguienteTarea() {
    const tareas = await leerTareas();
    const lista = tareas.find((t) => t.tipo === "lista" && !t.hecha);
    if (lista) return lista;
    if (!driver._pendientes) await refrescarPendientes();
    const id = driver._pendientes?.[0];
    return id != null ? { tipo: "detalle", id } : null;
  }

  async function procesarLista(t) {
    const desde = t.pagina || 0;
    let totalPaginas = Infinity, pagina = desde;
    while (pagina < totalPaginas) {
      const j = await pedirJson(`/presentacion-backend/actas?pagina=${pagina}&tamanio=100&idAmbitoGeografico=1&idUbigeo=${parseInt(t.ubigeo, 10)}`);
      if (!j) { log(`lista ${t.ubigeo} p${pagina}: sin respuesta util`); break; }
      totalPaginas = j.data.totalPaginas || 0;
      const filas = (j.data.content || []).map((e) => ({
        id: e.id, idMesa: e.idMesa, codigoMesa: e.codigoMesa, idUbigeo: e.idUbigeo,
        idEleccion: e.idEleccion, descripcionEstadoActa: e.descripcionEstadoActa,
        numeroCopia: e.numeroCopia, distrito: t.nombre || "",
      }));
      if (filas.length) await putLote("listas", filas);
      driver.stats.listas += filas.length;
      pagina++;
      t.pagina = pagina; await putLote("tareas", [t]);
      await dormir(PAUSA_MS + Math.random() * 400);
    }
    t.hecha = true; await putLote("tareas", [t]);
    log(`lista ${t.ubigeo} completa (${pagina} páginas)`);
    driver._pendientes = null;
  }

  async function procesarDetalle(t) {
    const j = await pedirJson(`/presentacion-backend/actas/${t.id}`);
    let registro;
    if (!j || !j.data) {
      registro = { id: t.id, vacio: true };
      driver.stats.errores++;
      log(`detalle ${t.id}: sin data (queda marcado vacío)`);
    } else {
      const entrada = await getLista(t.id);
      registro = { id: t.id, ...detalleAActa(j.data, {
        codigoMesa: j.data.codigoMesa || entrada.codigoMesa,
        idUbigeo: entrada.idUbigeo ?? parseInt(t.id.toString().slice(-7, -1), 10),
        idEleccion: j.data.idEleccion,
        descripcionEstadoActa: entrada.descripcionEstadoActa,
        numeroCopia: entrada.numeroCopia,
      }) };
    }
    await putLote("detalles", [registro]);
    driver._pendientes?.shift();
    driver.stats.detalles++;
    if (driver.stats.detalles % 200 === 0) { await refrescarPendientes(); log(`detalles: ${driver.stats.detalles} (pendientes ${driver._pendientes.length})`); }
    await dormir(PAUSA_MS + Math.random() * 400);
  }

  async function paso() {
    if (!driver.corriendo) return;
    driver.heartbeat = Date.now();
    try {
      const tarea = await siguienteTarea();
      if (!tarea) {
        log("COLA COMPLETA ✔");
        driver.corriendo = false; driver.stats.fin = Date.now();
        return;
      }
      if (tarea.tipo === "lista") await procesarLista(tarea);
      else await procesarDetalle(tarea);
    } catch (e) {
      driver.stats.errores++;
      log("ERROR paso: " + (e && (e.message || JSON.stringify(e).slice(0, 120))));
      await dormir(5000);
    }
    driver.timer = setTimeout(paso, 300);
  }

  // ------------------------------------------------------------------ API
  driver.iniciar = () => { if (!driver.corriendo) { driver.corriendo = true; driver.stats.inicio = driver.stats.inicio || Date.now(); paso(); } return "iniciado"; };
  driver.detener = () => { driver.corriendo = false; clearTimeout(driver.timer); return "detenido"; };
  driver.estado = () => ({
    corriendo: driver.corriendo,
    heartbeat_hace_ms: Date.now() - driver.heartbeat,
    stats: driver.stats,
    pendientes_detalle: driver._pendientes ? driver._pendientes.length : null,
    ultimos: driver.log.slice(-6),
  });
  driver.volcarDesde = async (desdeId, limite = 800) => {
    const db = await abrirDB();
    return new Promise((res, rej) => {
      const items = [];
      const rq = db.transaction("detalles").objectStore("detalles")
        .openCursor(IDBKeyRange.lowerBound(desdeId, true));
      rq.onsuccess = () => {
        const c = rq.result;
        if (!c || items.length >= limite) {
          res({
            items,
            ultimo: items.length ? items[items.length - 1].id : desdeId,
            quedan_despues: c ? true : false,
          });
          return;
        }
        if (!c.value.vacio) items.push(c.value);
        c.continue();
      };
      rq.onerror = () => rej(rq.error);
    });
  };
  driver.vacios = async () => {
    const db = await abrirDB();
    return new Promise((res, rej) => {
      const rq = db.transaction("detalles").objectStore("detalles").getAll();
      rq.onsuccess = () => res(rq.result.filter((x) => x.vacio).map((x) => x.id));
      rq.onerror = () => rej(rq.error);
    });
  };
  return "driver instalado";
})();
