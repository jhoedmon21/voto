import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

/* Destino del backend para el proxy de desarrollo. Por defecto 8000 (el
 * puerto documentado en el README); se puede apuntar a otra instancia sin
 * tocar el código: API_TARGET=http://127.0.0.1:8010 npm run dev */
const API_TARGET = process.env.API_TARGET || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 3000,
    // Acceso desde otras PCs de la red: escucha en todas las interfaces y
    // acepta cualquier Host (la app se comparte por http://<IP>:3000).
    host: "0.0.0.0",
    allowedHosts: true,
    proxy: {
      "/api": {
        target: API_TARGET,
        changeOrigin: true,
      },
      "/storage": {
        target: API_TARGET,
        changeOrigin: true,
      },
    },
  },
});