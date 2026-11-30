// Railway zones over the live feed: which trains are in a zone, which are
// heading into it, and which of its sections carry the most traffic.

export function stationZone(topo, id) {
  return topo.stationById.get(id)?.zone || "";
}

function active(t) {
  return t.status !== "completed" && t.status !== "available";
}

/** A train is in a zone while it stands at one of its stations, or runs towards one. */
export function isInZone(t, topo, code) {
  const route = t.route || [];
  const i = t.route_idx || 0;
  if (stationZone(topo, route[i]) === code) return true;
  return t.status === "running" && stationZone(topo, route[i + 1]) === code;
}

const ORDER = { emergency: 0, passenger: 1, freight: 2 };
const byService = (a, b) => (ORDER[a.type] ?? 3) - (ORDER[b.type] ?? 3)
  || String(a.service_id).localeCompare(String(b.service_id));

/** Trains in the zone now, and trains whose route still enters it (nearest first). */
export function zoneTrains(live, topo, code) {
  const now = [];
  const due = [];
  for (const t of live?.trains || []) {
    if (!active(t)) continue;
    if (isInZone(t, topo, code)) {
      now.push(t);
      continue;
    }
    const route = t.route || [];
    const i = t.route_idx || 0;
    for (let k = i + 1; k < route.length; k++) {
      if (stationZone(topo, route[k]) === code) {
        due.push({ t, stops: k - i, entry: route[k] });
        break;
      }
    }
  }
  now.sort(byService);
  due.sort((a, b) => a.stops - b.stops || byService(a.t, b.t));
  return { now, due };
}

/** Live trains per zone, by the station each one is at or leaving. */
export function trainsPerZone(live, topo) {
  const counts = new Map();
  for (const t of live?.trains || []) {
    if (!active(t)) continue;
    const z = stationZone(topo, t.route?.[t.route_idx || 0]);
    if (z) counts.set(z, (counts.get(z) || 0) + 1);
  }
  return counts;
}

export function edgeTouchesZone(topo, edge, code) {
  return stationZone(topo, edge.from_id) === code || stationZone(topo, edge.to_id) === code;
}

/** The main-line section inside the zone that most trains still have to run over. */
export function busiestSection(trains, topo, code, skip) {
  const uses = new Map();
  for (const t of trains) {
    const route = t.route || [];
    for (let k = t.route_idx || 0; k < route.length - 1; k++) {
      const e = topo.edgeBetween(route[k], route[k + 1]);
      if (!e || e.freight_only || skip.has(e.id) || topo.edgeZone[topo.edgeIndex.get(e.id)] !== code) continue;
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
