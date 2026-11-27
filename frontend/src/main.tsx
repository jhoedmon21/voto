import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import SegundaVueltaApp from "./sv/SegundaVueltaApp";
import LoginGate from "./LoginGate";
import "./index.css";

/**
 * El sistema queda dedicado a la **segunda elección regional de Arequipa
 * (6-dic-2026)**, donde la cédula tiene una sola columna con dos fórmulas.
 *
 * La vista de primera vuelta (`ONPEPaucarpataDashboard`, 4 columnas y 16
 * organizaciones) ya no se monta en la aplicación: su código y sus datos
 * quedan archivados en el repositorio y en las tablas `records` /
 * `acta_metadata` / `regional_candidates`, que nadie debe volver a usar para
 * operar la jornada del balotaje. Ver docs/NORMAS_ONPE_SEGUNDA_VUELTA.md §1.
 */
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <LoginGate>
      <SegundaVueltaApp />
    </LoginGate>
  </StrictMode>
);
