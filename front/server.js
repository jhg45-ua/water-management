import path from "node:path";
import { fileURLToPath } from "node:url";
import express from "express";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

export function createApp(apiCentralUrl = process.env.API_CENTRAL_URL || "http://localhost:8000") {
    const app = express();
    const baseUrl = apiCentralUrl.replace(/\/+$/, "");

    app.use(express.json());
    app.use(express.static(path.join(__dirname, "public")));

    // Comprobación de estado del propio Front (útil en Docker/Cloud)
    app.get("/health", (_req, res) => {
        res.json({ status: "ok", api_central_url: baseUrl });
    });

    // Proxy ligero: reenvía /api/* (con sus query params y body) hacia API_Central
    app.use("/api", async (req, res) => {
        const targetUrl = `${baseUrl}${req.originalUrl}`;
        const options = {
        method: req.method,
        headers: { Accept: "application/json" },
        signal: AbortSignal.timeout(5000),
        };

        if (req.method !== "GET" && req.method !== "HEAD") {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(req.body ?? {});
        }

        try {
        const upstream = await fetch(targetUrl, options);
        const bodyText = await upstream.text();
        const contentType = upstream.headers.get("content-type") || "application/json";

        res.status(upstream.status).type(contentType).send(bodyText);
        } catch (err) {
        res.status(502).json({
            error: "No se pudo conectar con API_Central",
            details: err.message,
        });
        }
    });

    return app;
}

// Solo arranca el servidor si ejecutamos directamente `node server.js` (no al importarlo en los tests)
if (process.argv[1] && path.resolve(process.argv[1]) === __filename) {
  const port = Number(process.env.PORT || 3000);
  const apiCentralUrl = process.env.API_CENTRAL_URL || "http://localhost:8000";
  const app = createApp(apiCentralUrl);

  app.listen(port, "0.0.0.0", () => {
    console.log(`[FRONT] Dashboard disponible en http://localhost:${port}`);
    console.log(`[FRONT] Conectado a API_Central en ${apiCentralUrl}`);
  });
}