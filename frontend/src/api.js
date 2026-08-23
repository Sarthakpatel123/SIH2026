const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function post(path, body) {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `${path} failed: ${res.status}`);
  return data;
}

export const api = {
  setRunning: (running) => post("/api/run", { running }),
  setSpeed: (mult) => post("/api/speed", { mult }),
  setOptimizer: (on) => post("/api/optimizer", { on }),
  triggerDisaster: (edge_id = "BC", duration_min = 42, incident_type = "flood") =>
    post("/api/disaster/trigger", { edge_id, duration_min, incident_type }),
  trackControl: (edge_id, action, duration_min = 42) =>
    post("/api/track/control", { edge_id, action, duration_min }),
  reset: () => post("/api/reset"),
  freightOrder: (origin, destination, cargo, quantity) =>
    post("/api/freight-order", { origin, destination, cargo, quantity }),
  holdTrain: (train_id, hold) => post("/api/hold", { train_id, hold }),
  changeRoute: (train_id, destination, via = []) => post("/api/route", { train_id, destination, via }),
  whatIf: (edge_id = "BC", duration_min = 42, horizon_min = 120) =>
    post("/api/whatif", { edge_id, duration_min, horizon_min }),
};
