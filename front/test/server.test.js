import assert from "node:assert/strict";
import http from "node:http";
import { after, before, describe, it } from "node:test";
import { createApp } from "../server.js";

function listen(server) {
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      resolve(`http://127.0.0.1:${port}`);
    });
  });
}

function close(server) {
  return new Promise((resolve) => server.close(resolve));
}

describe("Front Web + Proxy hacia API_Central", () => {
  let mockCentral;
  let frontServer;
  let mockUrl;
  let frontUrl;
  let lastRequest = null;

  before(async () => {
    // Mock mínimo de API_Central
    mockCentral = http.createServer((req, res) => {
      let rawBody = "";
      req.on("data", (chunk) => {
        rawBody += chunk;
      });
      req.on("end", () => {
        lastRequest = { method: req.method, url: req.url, body: rawBody };
        res.setHeader("Content-Type", "application/json");

        if (req.method === "GET" && req.url === "/api/stations") {
          res.end(JSON.stringify({ stations: [{ ws_id: "WS-01", status: "ACTIVE" }] }));
          return;
        }
        if (req.method === "GET" && req.url.startsWith("/api/audit")) {
          res.end(JSON.stringify({ events: [{ id: 1, source: "WM_W", level: "WARNING" }] }));
          return;
        }
        if (req.method === "POST" && req.url === "/api/stations/WS-01/commands") {
          const parsed = JSON.parse(rawBody || "{}");
          res.end(
            JSON.stringify({
              ws_id: "WS-01",
              action: parsed.action,
              ok: true,
              message: "Command executed",
            })
          );
          return;
        }

        res.statusCode = 404;
        res.end(JSON.stringify({ error: "Not found" }));
      });
    });

    mockUrl = await listen(mockCentral);
    frontServer = http.createServer(createApp(mockUrl));
    frontUrl = await listen(frontServer);
  });

  after(async () => {
    await close(frontServer);
    await close(mockCentral);
  });

  it("GET /health devuelve estado ok y la URL configurada", async () => {
    const res = await fetch(`${frontUrl}/health`);
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.status, "ok");
    assert.equal(body.api_central_url, mockUrl);
  });

  it("GET / sirve el dashboard HTML", async () => {
    const res = await fetch(`${frontUrl}/`);
    assert.equal(res.status, 200);
    assert.match(res.headers.get("content-type"), /text\/html/);
    const html = await res.text();
    assert.match(html, /Water Management/);
  });

  it("GET /api/stations hace proxy hacia API_Central", async () => {
    const res = await fetch(`${frontUrl}/api/stations`);
    assert.equal(res.status, 200);
    const data = await res.json();
    assert.equal(data.stations[0].ws_id, "WS-01");
  });

  it("GET /api/audit conserva los query params de filtro", async () => {
    const res = await fetch(`${frontUrl}/api/audit?limit=10&level=WARNING&source=WM_W`);
    assert.equal(res.status, 200);
    assert.equal(lastRequest.url, "/api/audit?limit=10&level=WARNING&source=WM_W");
  });

  it("POST /api/stations/WS-01/commands reenvía el JSON de la orden", async () => {
    const res = await fetch(`${frontUrl}/api/stations/WS-01/commands`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "revoke_key" }),
    });
    assert.equal(res.status, 200);
    const data = await res.json();
    assert.equal(data.action, "revoke_key");
    assert.equal(data.ok, true);
  });

  it("Devuelve 502 JSON si API_Central no está disponible", async () => {
    // Apuntamos a un puerto cerrado para simular caída de Central
    const brokenServer = http.createServer(createApp("http://127.0.0.1:1"));
    const brokenUrl = await listen(brokenServer);
    try {
      const res = await fetch(`${brokenUrl}/api/stations`);
      assert.equal(res.status, 502);
      const data = await res.json();
      assert.match(data.error, /API_Central/);
    } finally {
      await close(brokenServer);
    }
  });
});