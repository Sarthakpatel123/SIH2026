<<<<<<< HEAD
// In Docker, the browser reaches the frontend through Nginx.
// Keep API calls relative so Nginx can proxy /api/* to the backend container.
const API_BASE = "";
=======
const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16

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

<<<<<<< HEAD
async function get(path) {
  const res = await fetch(`${API_BASE}${path}`);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `${path} failed: ${res.status}`);
  return data;
}

export const api = {
  getServers: () => get("/api/servers"),
  selectServer: (server_id) => post("/api/server/select", { server_id }),
  setRunning: (running) => post("/api/run", { running }),
  setSpeed: (mult) => post("/api/speed", { mult }),
  setOptimizer: (on) => post("/api/optimizer", { on }),
  triggerDisaster: (edge_id, duration_min = 42, incident_type) =>
    post("/api/disaster/trigger", { edge_id, duration_min, incident_type }),
  // Pass an array of 2+ ids to trigger several incidents in one shot, e.g. ["BC","CD"].
  triggerDisasters: (edge_ids, duration_min = 42, incident_type) =>
    post("/api/disaster/trigger", { edge_ids, duration_min, incident_type }),
  trackControl: (edge_id, action, duration_min = 42) =>
    post("/api/track/control", { edge_id, action, duration_min }),
  // Pass an array of 2+ ids to fail/block/clear several tracks at once.
  trackControlMulti: (edge_ids, action, duration_min = 42) =>
    post("/api/track/control", { edge_ids, action, duration_min }),
=======
export const api = {
  setRunning: (running) => post("/api/run", { running }),
  setSpeed: (mult) => post("/api/speed", { mult }),
  setOptimizer: (on) => post("/api/optimizer", { on }),
  triggerDisaster: (edge_id = "BC", duration_min = 42, incident_type = "flood") =>
    post("/api/disaster/trigger", { edge_id, duration_min, incident_type }),
  trackControl: (edge_id, action, duration_min = 42) =>
    post("/api/track/control", { edge_id, action, duration_min }),
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
  reset: () => post("/api/reset"),
  freightOrder: (origin, destination, cargo, quantity) =>
    post("/api/freight-order", { origin, destination, cargo, quantity }),
  holdTrain: (train_id, hold) => post("/api/hold", { train_id, hold }),
<<<<<<< HEAD
  changeRoute: (train_id, destination, via = []) =>
    post("/api/route", { train_id, destination, via }),
  whatIf: (edge_id, duration_min = 42, horizon_min = 120) =>
=======
  changeRoute: (train_id, destination, via = []) => post("/api/route", { train_id, destination, via }),
  whatIf: (edge_id = "BC", duration_min = 42, horizon_min = 120) =>
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
    post("/api/whatif", { edge_id, duration_min, horizon_min }),
};
