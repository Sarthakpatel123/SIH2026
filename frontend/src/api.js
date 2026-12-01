// Relative paths: Vite (dev) and nginx (Docker) proxy /api and /ws to the backend.

async function request(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("; ") : data.detail;
    throw new Error(data.error || detail || `${path} failed (${res.status})`);
  }
  if (data && data.ok === false) throw new Error(data.error || "The backend rejected the request.");
  return data;
}

const post = (path, body) => request("POST", path, body || {});
const get = (path) => request("GET", path);

export const api = {
  getServers: () => get("/api/servers"),
  selectServer: (server_id) => post("/api/server/select", { server_id }),
  setRunning: (running) => post("/api/run", { running }),
  setSpeed: (mult) => post("/api/speed", { mult }),
  setOptimizer: (on) => post("/api/optimizer", { on }),
  reset: () => post("/api/reset"),
  // toward: close only the line leading to that station (double and multiple lines).
  trackControl: (edge_id, action, duration_min = 42, limit_kmh = null, toward = null) =>
    post("/api/track/control", {
      edge_id, action, duration_min, ...(limit_kmh ? { limit_kmh } : {}), ...(toward ? { toward } : {}),
    }),
  // Several sections of a disruption area at once: pattern "continuous" or "scattered";
  // lines "both", "forward" (towards the area's last station) or "backward".
  disruptArea: (area_id, pattern, count, action, duration_min, lines) =>
    post("/api/area/disrupt", { area_id, pattern, count, action, duration_min, lines }),
  clearArea: (area_id) => post("/api/area/clear", { area_id }),
  startDemo: (area_type, area_id) => post("/api/demo", { area_type, area_id }),
  holdTrain: (train_id, hold) => post("/api/hold", { train_id, hold }),
  changeRoute: (train_id, destination, via = []) => post("/api/route", { train_id, destination, via }),
  freightOrder: (origin, destination, cargo, quantity) => post("/api/freight-order", { origin, destination, cargo, quantity }),
  whatIf: (edge_id, duration_min = 42, horizon_min = 120) => post("/api/whatif", { edge_id, duration_min, horizon_min }),
};
