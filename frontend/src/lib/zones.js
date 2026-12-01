// Railway zones and simulation regions over the live feed: which trains are
// in an area, which are heading into it, and which of its sections carry the
// most traffic. An area is { type: "zone" | "region", id }.

export function stationArea(topo, id, type) {
  const s = topo.stationById.get(id);
  return (type === "region" ? s?.region : s?.zone) || "";
}

export function stationZone(topo, id) {
  return stationArea(topo, id, "zone");
}

function active(t) {
  return t.status !== "completed" && t.status !== "available";
}

/** A train is in an area while it stands at one of its stations, or is out on
 *  a section towards one (moving or stopped). */
export function isInArea(t, topo, area) {
  const route = t.route || [];
  const i = t.route_idx || 0;
  if (stationArea(topo, route[i], area.type) === area.id) return true;
  return (t.progress || 0) > 0 && stationArea(topo, route[i + 1], area.type) === area.id;
}

const ORDER = { emergency: 0, passenger: 1, freight: 2 };
const byService = (a, b) => (ORDER[a.type] ?? 3) - (ORDER[b.type] ?? 3)
  || String(a.service_id).localeCompare(String(b.service_id));

/** Trains in the area now, and trains whose route still enters it (nearest first). */
export function areaTrains(live, topo, area) {
  const now = [];
  const due = [];
  for (const t of live?.trains || []) {
    if (!active(t)) continue;
    if (isInArea(t, topo, area)) {
      now.push(t);
      continue;
    }
    const route = t.route || [];
    const i = t.route_idx || 0;
    for (let k = i + 1; k < route.length; k++) {
      if (stationArea(topo, route[k], area.type) === area.id) {
        due.push({ t, stops: k - i, entry: route[k] });
        break;
      }
    }
  }
  now.sort(byService);
  due.sort((a, b) => a.stops - b.stops || byService(a.t, b.t));
  return { now, due };
}

/** Live trains per zone or per region, by the station each one is at or leaving. */
export function trainsPerArea(live, topo, type) {
  const counts = new Map();
  for (const t of live?.trains || []) {
    if (!active(t)) continue;
    const a = stationArea(topo, t.route?.[t.route_idx || 0], type);
    if (a) counts.set(a, (counts.get(a) || 0) + 1);
  }
  return counts;
}

export function edgeTouchesArea(topo, edge, area) {
  return stationArea(topo, edge.from_id, area.type) === area.id || stationArea(topo, edge.to_id, area.type) === area.id;
}

/** The main-line section inside the area that most trains still have to run over. */
export function busiestSection(trains, topo, area, skip) {
  const inside = area.type === "region" ? topo.edgeRegion : topo.edgeZone;
  const uses = new Map();
  for (const t of trains) {
    const route = t.route || [];
    for (let k = t.route_idx || 0; k < route.length - 1; k++) {
      const e = topo.edgeBetween(route[k], route[k + 1]);
      if (!e || e.freight_only || skip.has(e.id) || inside[topo.edgeIndex.get(e.id)] !== area.id) continue;
      uses.set(e.id, (uses.get(e.id) || 0) + 1);
    }
  }
  let best = null;
  for (const [id, n] of uses) {
    if (!best || n > best.trains) best = { edge: topo.edgeById.get(id), trains: n };
  }
  return best;
}

/** The zones a train still has to pass through, in order. */
export function zonesAhead(t, topo) {
  const out = [];
  const route = t.route || [];
  for (let k = t.route_idx || 0; k < route.length; k++) {
    const z = stationZone(topo, route[k]);
    if (z && out[out.length - 1] !== z) out.push(z);
  }
  return out;
}
