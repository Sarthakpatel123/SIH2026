// Topology indexing, train positioning and display formatting.

const ZONES = {
  CR: "Central Railway", WR: "Western Railway", NR: "Northern Railway", SR: "Southern Railway",
  ER: "Eastern Railway", NER: "North Eastern Railway", NFR: "Northeast Frontier Railway",
  SER: "South Eastern Railway", SCR: "South Central Railway", ECR: "East Central Railway",
  ECOR: "East Coast Railway", NCR: "North Central Railway", NWR: "North Western Railway",
  SECR: "South East Central Railway", SWR: "South Western Railway", WCR: "West Central Railway",
  SCOR: "South Coast Railway", KR: "Konkan Railway", KRCL: "Konkan Railway", MR: "Metro Railway, Kolkata",
};

export function zoneName(code) {
  if (!code) return "";
  return ZONES[code.toUpperCase()] || code;
}

// Principal stations shown on the national overview (by station code).
const PRINCIPAL = new Set(`NDLS DLI NZM ANVT MMCT CSMT LTT BDTS HWH SDAH KOAA MAS MS SBC YPR SC HYB KCG BZA NGP ET BPL JBP
KOTA RTM BRC ADI ST JP AII JU BKN UDZ LKO LJN CNB PRYJ DDU BSB PNBE GAYA DHN ASN KGP BBS PURI CTC VSKP RJY GNT GTL
KPD ED CBE SA MDU TPJ TEN CAPE TVC QLN ERS CLT MAQ MAO UBL MYS PUNE SUR MMR BSL AK GWL VGLJ AGC MTJ UMB LDH ASR JAT
SVDK DDN HW MB BE GKP NJP GHY DBRG LMG AGTL SBP R BSP RNC TATA JSG BKSC RE BTI FZR JUC BKN JSM BME OKHA RJT JAM PBR
VRL GIMB HAPA SBIB PNU AJJ KYQ DMV BGP MFP SPJ SEE CPR BJU RXL DBG NKE SHC KIR`.split(/\s+/));

function pairKey(a, b) {
  return a < b ? `${a}|${b}` : `${b}|${a}`;
}

function segLen(a, b) {
  const k = Math.cos(((a[1] + b[1]) / 2) * (Math.PI / 180));
  return Math.hypot((b[0] - a[0]) * k, b[1] - a[1]);
}

export function indexTopology(raw) {
  const stations = raw.stations || [];
  const edges = raw.edges || [];
  const isGeo = stations.some((s) => s.lat || s.lng);
  const stationById = new Map(stations.map((s) => [s.id, s]));
  const coords = new Map();
  for (const s of stations) {
    // Synthetic demo networks have no geography: lay their schematic x/y
    // out in an empty part of the map so the same renderer can show them.
    coords.set(s.id, isGeo ? [s.lng, s.lat] : [s.x / 100, -s.y / 100]);
  }
  const edgeById = new Map();
  const edgeIndex = new Map();
  const byPair = new Map();
  const neighbours = new Map();
  const lines = [];
  edges.forEach((e, i) => {
    edgeById.set(e.id, e);
    edgeIndex.set(e.id, i);
    byPair.set(pairKey(e.from_id, e.to_id), e);
    if (!neighbours.has(e.from_id)) neighbours.set(e.from_id, []);
    if (!neighbours.has(e.to_id)) neighbours.set(e.to_id, []);
    neighbours.get(e.from_id).push({ station: e.to_id, edge: e });
    neighbours.get(e.to_id).push({ station: e.from_id, edge: e });
    lines.push(isGeo && e.geometry && e.geometry.length >= 2 ? e.geometry : [coords.get(e.from_id), coords.get(e.to_id)]);
  });
  const rank = new Map();
  for (const s of stations) {
    const degree = (neighbours.get(s.id) || []).length;
    let r = 1;
    if (!isGeo || PRINCIPAL.has((s.ref || "").toUpperCase())) r = 4;
    else if (s.kind === "hub" || degree >= 4) r = 3;
    else if (degree >= 3 || s.kind === "junction") r = 2;
    rank.set(s.id, r);
  }
  let west = Infinity, south = Infinity, east = -Infinity, north = -Infinity;
  for (const [lng, lat] of coords.values()) {
    if (!Number.isFinite(lng) || !Number.isFinite(lat)) continue;
    west = Math.min(west, lng); east = Math.max(east, lng);
    south = Math.min(south, lat); north = Math.max(north, lat);
  }

  // Zones: the backend's per-zone facts, each zone's stations (most important
  // first) and, per edge, the zone it lies in ("" where it crosses a border).
  const zones = raw.zones || [];
  const zoneByCode = new Map(zones.map((z) => [z.code, z]));
  const stationsByZone = new Map();
  for (const s of stations) {
    if (!s.zone) continue;
    if (!stationsByZone.has(s.zone)) stationsByZone.set(s.zone, []);
    stationsByZone.get(s.zone).push(s);
  }
  for (const list of stationsByZone.values()) {
    list.sort((a, b) => rank.get(b.id) - rank.get(a.id) || a.name.localeCompare(b.name));
  }
  const edgeZone = edges.map((e) => {
    const za = stationById.get(e.from_id)?.zone;
    return za && za === stationById.get(e.to_id)?.zone ? za : "";
  });

  // Simulation regions (Jammu, Mumbai, Lucknow): same shape as zones.
  const regions = raw.regions || [];
  const regionByCode = new Map(regions.map((r) => [r.code, r]));
  const stationsByRegion = new Map();
  for (const s of stations) {
    if (!s.region) continue;
    if (!stationsByRegion.has(s.region)) stationsByRegion.set(s.region, []);
    stationsByRegion.get(s.region).push(s);
  }
  for (const list of stationsByRegion.values()) {
    list.sort((a, b) => rank.get(b.id) - rank.get(a.id) || a.name.localeCompare(b.name));
  }
  const edgeRegion = edges.map((e) => {
    const ra = stationById.get(e.from_id)?.region;
    return ra && ra === stationById.get(e.to_id)?.region ? ra : "";
  });

  const cumCache = new Map();
  /** Disruption areas: stretches where several sections can fail at once. */
  const areas = (raw.areas || []).filter((a) => (a.edges || []).every((id) => edgeById.has(id)));
  return {
    serverId: raw.server_id,
    isGeo,
    stations,
    edges,
    lines,
    stationById,
    edgeById,
    edgeIndex,
    areas,
    areaById: new Map(areas.map((a) => [a.id, a])),
    neighbours,
    coords,
    rank,
    zones,
    zoneByCode,
    stationsByZone,
    edgeZone,
    regions,
    regionByCode,
    stationsByRegion,
    /** Ready-made demos by "zone:NCR" / "region:mumbai": { title, text, incident }. */
    demos: raw.demos || {},
    edgeRegion,
    /** Zone or region facts by selection, e.g. { type: "region", id: "mumbai" }. */
    area(sel) {
      if (sel?.type === "zone") return zoneByCode.get(sel.id) || null;
      if (sel?.type === "region") return regionByCode.get(sel.id) || null;
      return null;
    },
    bounds: Number.isFinite(west) ? [[west, south], [east, north]] : null,
    edgeBetween: (a, b) => byPair.get(pairKey(a, b)),
    cumulative(i) {
      if (!cumCache.has(i)) {
        const line = lines[i];
        const cum = [0];
        for (let k = 1; k < line.length; k++) cum.push(cum[k - 1] + segLen(line[k - 1], line[k]));
        cumCache.set(i, cum);
      }
      return cumCache.get(i);
    },
  };
}

function pointAlong(line, cum, frac) {
  const total = cum[cum.length - 1];
  if (!(total > 0)) return line[0];
  const target = frac * total;
  let k = 1;
  while (k < cum.length - 1 && cum[k] < target) k++;
  const span = cum[k] - cum[k - 1] || 1;
  const t = Math.min(1, Math.max(0, (target - cum[k - 1]) / span));
  return [line[k - 1][0] + (line[k][0] - line[k - 1][0]) * t, line[k - 1][1] + (line[k][1] - line[k - 1][1]) * t];
}

/** True while a train is out on a section rather than standing at a station,
 *  whether it is moving or stopped there (by a flood, say). */
export function onSection(train) {
  const route = train.route || [];
  return (train.progress || 0) > 0 && (train.route_idx || 0) + 1 < route.length;
}

/** Where a train is right now, following the real track geometry. A train
 *  stopped part-way along a section is drawn where it stopped. */
export function trainCoords(train, topo) {
  const route = train.route || [];
  const idx = train.route_idx || 0;
  const a = route[idx];
  const b = route[idx + 1];
  const pa = topo.coords.get(a);
  if (!onSection(train) || !pa) return pa || null;
  const e = topo.edgeBetween(a, b);
  if (!e) return pa;
  const i = topo.edgeIndex.get(e.id);
  let frac = Math.min(1, Math.max(0, train.progress));
  if (e.from_id !== a) frac = 1 - frac; // geometry runs from_id -> to_id
  return pointAlong(topo.lines[i], topo.cumulative(i), frac);
}

/** Distance to each station along a route (km, as section lengths), cached
 *  per route array: a changed route arrives as a new array. */
const routeLegCache = new WeakMap();
function routeLegs(route, topo) {
  let legs = routeLegCache.get(route);
  if (!legs || legs.topo !== topo) {
    const cum = [0];
    const edges = [];
    for (let k = 0; k + 1 < route.length; k++) {
      const e = topo.edgeBetween(route[k], route[k + 1]) || null;
      edges.push(e);
      cum.push(cum[k] + Math.max(0.01, (e && e.length) || 0));
    }
    legs = { cum, edges, topo };
    routeLegCache.set(route, legs);
  }
  return legs;
}

/** How far along its route a train is, in km; null without a route. */
export function routeKm(train, topo) {
  const route = train.route || [];
  if (route.length < 2) return null;
  const idx = Math.min(Math.max(0, train.route_idx || 0), route.length - 1);
  const { cum } = routeLegs(route, topo);
  if (!onSection(train)) return cum[idx];
  return cum[idx] + (cum[idx + 1] - cum[idx]) * Math.min(1, Math.max(0, train.progress));
}

/** The point km along a route, on the real track geometry (as trainCoords). */
export function pointOnRoute(route, km, topo) {
  if (!route || route.length < 2) return null;
  const { cum, edges } = routeLegs(route, topo);
  let lo = 0;
  let hi = cum.length - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (cum[mid] <= km) lo = mid;
    else hi = mid;
  }
  const k = Math.min(lo, edges.length - 1);
  const span = cum[k + 1] - cum[k];
  const frac = span > 0 ? Math.min(1, Math.max(0, (km - cum[k]) / span)) : 0;
  const a = route[k];
  const e = edges[k];
  if (!e) {
    const pa = topo.coords.get(a);
    const pb = topo.coords.get(route[k + 1]);
    if (!pa || !pb) return pa || pb || null;
    return [pa[0] + (pb[0] - pa[0]) * frac, pa[1] + (pb[1] - pa[1]) * frac];
  }
  const i = topo.edgeIndex.get(e.id);
  return pointAlong(topo.lines[i], topo.cumulative(i), e.from_id === a ? frac : 1 - frac);
}

/** Edges a train still has to run over, in order. */
export function remainingRouteEdges(train, topo) {
  const route = train.route || [];
  const out = [];
  for (let k = Math.max(0, train.route_idx || 0); k < route.length - 1; k++) {
    const e = topo.edgeBetween(route[k], route[k + 1]);
    if (e) out.push(e);
  }
  return out;
}

/** Every edge of a train's working, start to finish. */
export function routeEdges(train, topo) {
  const route = train.route || [];
  const out = [];
  for (let k = 0; k < route.length - 1; k++) {
    const e = topo.edgeBetween(route[k], route[k + 1]);
    if (e) out.push(e);
  }
  return out;
}

/** A line cut at a share of its length: [up to the cut, from the cut]. */
function splitLine(line, frac) {
  const cum = [0];
  for (let k = 1; k < line.length; k++) cum.push(cum[k - 1] + segLen(line[k - 1], line[k]));
  const target = frac * cum[cum.length - 1];
  let k = 1;
  while (k < cum.length - 1 && cum[k] < target) k++;
  const at = pointAlong(line, cum, frac);
  return [[...line.slice(0, k), at], [at, ...line.slice(k)]];
}

/** The track of a train's whole working along the real geometry, cut where the
 *  train is now: `done` is what it has run, `ahead` what it still has to run.
 *  Each is a list of lines; a line breaks only where the route has a gap. */
export function routeShape(train, topo) {
  const route = train.route || [];
  const idx = train.route_idx || 0;
  const moving = onSection(train);
  const parts = { done: [], ahead: [] };
  let last = null;
  const add = (part, line) => {
    const runs = parts[part];
    if (last === part && runs.length) runs[runs.length - 1].push(...line.slice(1));
    else runs.push([...line]);
    last = part;
  };
  for (let k = 0; k < route.length - 1; k++) {
    const e = topo.edgeBetween(route[k], route[k + 1]);
    if (!e) { last = null; continue; }
    let line = topo.lines[topo.edgeIndex.get(e.id)];
    if (e.from_id !== route[k]) line = [...line].reverse(); // geometry runs from_id -> to_id
    if (k < idx) add("done", line);
    else if (k > idx || !moving) add("ahead", line);
    else {
      const [run, rest] = splitLine(line, Math.min(1, Math.max(0, train.progress || 0)));
      add("done", run);
      add("ahead", rest);
    }
  }
  return parts;
}

/** Every station of a train's working, in order, with its distance from the
 *  start, whether the train stops there, its timetabled time, and whether
 *  the train has passed it or is standing at it. */
export function routePoints(train, topo) {
  const route = train.route || [];
  const idx = train.route_idx || 0;
  const moving = onSection(train);
  const calls = new Set(train.calls || []);
  const sched = train.sched || [];
  const late = Math.max(0, (train.delay || 0) - (train.sched_delay || 0));
  const out = [];
  let s = 0;
  let km = 0;
  for (let j = 0; j < route.length; j++) {
    if (j > 0) km += topo.edgeBetween(route[j - 1], route[j])?.length || 0;
    const id = route[j];
    const end = j === 0 || j === route.length - 1;
    const stop = end || !!train.stops_all || calls.has(id);
    let due = null;
    if (stop && s < sched.length && sched[s][0] === id) { due = sched[s][1]; s += 1; }
    const passed = j < idx || (j === idx && moving);
    out.push({ id, idx: j, km, stop, end, due, expected: due == null ? null : due + late, late, passed, here: j === idx && !moving });
  }
  return out;
}

export function boundsOfEdges(edges, topo) {
  let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity;
  for (const edge of edges) {
    for (const [lng, lat] of topo.lines[topo.edgeIndex.get(edge.id)]) {
      w = Math.min(w, lng); e = Math.max(e, lng); s = Math.min(s, lat); n = Math.max(n, lat);
    }
  }
  return Number.isFinite(w) ? [[w, s], [e, n]] : null;
}

export function edgeMidpoint(edge, topo) {
  const i = topo.edgeIndex.get(edge.id);
  if (i === undefined) return null;
  return pointAlong(topo.lines[i], topo.cumulative(i), 0.5);
}

// ---- formatting --------------------------------------------------------------

const NUM = new Intl.NumberFormat("en-IN");
export const fmtNum = (n) => NUM.format(Math.round(n || 0));

export function fmtKm(km) {
  if (km == null) return "";
  return km >= 10 ? `${fmtNum(km)} km` : `${(Math.round(km * 10) / 10).toLocaleString("en-IN")} km`;
}

export function fmtClock(minutes) {
  const m = Math.floor(minutes || 0);
  return `${String(Math.floor(m / 60) % 24).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

export function fmtDuration(minutes) {
  const m = Math.round(minutes || 0);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return m % 60 ? `${h} h ${m % 60} min` : `${h} h`;
}

const WAITING = {
  platform: "Waiting for a free platform",
  congestion: "Waiting for the section ahead to clear",
  blocked: "Waiting at a blocked section",
  blocked_ahead: "Waiting at the closed section ahead; it goes round if it stays closed",
  safety_hold: "Stopped where it is until the section reopens",
  interlocking: "Waiting for the junction to clear",
  route: "Waiting for the junction to clear",
  invalid_route: "Waiting for a route",
  precedence: "Giving way to a higher-priority train",
};

/** Precedence on the line, highest first (the backend's CLASS_PRIORITY). */
const PRIORITY = {
  6: "Highest: relief train",
  5: "Very high: premium train",
  4: "High: mail or express",
  3: "Medium",
  2: "Normal: local or passenger train",
  1: "Low: freight",
};

export function priorityText(t) {
  return PRIORITY[t.priority] || "";
}

/** "12310 RAJENDRA NAGAR RAJDHANI" as "12310 Rajendra Nagar Rajdhani"; other ids as they are. */
export function serviceName(sid) {
  const m = /^(\d{5})\s+(.+)$/.exec(sid || "");
  return m ? `${m[1]} ${m[2].toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase())}` : sid || "";
}

export function trainStatusText(t) {
  if (t.type === "emergency") {
    if (t.relief_working) return "Working at the incident until the section reopens";
    if (t.status === "available") return "Standing by for the next incident";
    if (t.returning_home && t.status === "running") return "Returning to base";
  }
  switch (t.status) {
    case "scheduled": return "Not yet departed";
    case "running": return t.manual_hold ? "Running; to be held at the next station" : "Running";
    case "waiting":
      if (t.waiting_reason === "precedence" && t.giving_way_to) return `Giving way to ${serviceName(t.giving_way_to)}`;
      return WAITING[t.waiting_reason] || "Waiting";
    case "dwelling": return "Stopped at a station";
    case "arrived": return "Arrived";
    case "returning": return "Returning to base";
    case "available": return "Available for a new working";
    case "held": return "Held by controller";
    case "completed": return "Completed";
    default: return t.status || "";
  }
}

/** "Flood", "Track failure" or "Speed limit 60 km/h" for an incident. */
export function incidentLabel(d) {
  if (d?.incident_type === "speed_restriction") return `Speed limit ${Math.round(d.limit_kmh)} km/h`;
  return d?.incident_type === "flood" ? "Flood" : "Track failure";
}

/** Choices for how long a closure or speed limit is expected to last (minutes). */
export const DURATIONS = [30, 60, 120, 240];

/** At a closed section whose reopening time is not known, a train waits this
 *  long (simulated minutes) before going round (the backend's CLOSURE_WAIT_MIN). */
export const CLOSURE_WAIT_MIN = 10;

/** Is the time an incident should end known and still ahead? Incidents stay
 *  until the controller clears them; one with no time given, or past it, is
 *  open-ended, and trains go round it. */
export function reopenKnown(d, now) {
  return d?.clear_at != null && (now == null || now <= d.clear_at);
}

/** When an incident began and when it is expected to end, if anyone knows. */
export function incidentTiming(d, now) {
  const restriction = d?.incident_type === "speed_restriction";
  const since = d?.since != null ? `since ${fmtClock(d.since)}, ` : "";
  if (d?.clear_at == null) return `${since}${restriction ? "until you lift it" : "reopening time not known"}`;
  if (now != null && now > d.clear_at) {
    return `${since}expected to ${restriction ? "be lifted" : "reopen"} by ${fmtClock(d.clear_at)}: overdue`;
  }
  return `${since}expected to ${restriction ? "be lifted" : "reopen"} around ${fmtClock(d.clear_at)}`;
}

/** A train's timetabled stops still ahead: station, due time and expected
 *  time (due plus the time it has lost since the timetable was drawn up). */
export function stopsAhead(train) {
  const sched = train.sched || [];
  const route = train.route || [];
  const idx = train.route_idx || 0;
  const late = Math.max(0, (train.delay || 0) - (train.sched_delay || 0));
  const ahead = new Set(route.slice(idx + ((train.progress || 0) > 0 || train.started ? 1 : 0)));
  if (!train.started) ahead.add(route[0]);
  return sched
    .filter(([id]) => ahead.has(id))
    .map(([id, due]) => ({ id, due, expected: due + late, late }));
}

/** The relief train sent to a closed section, while it is on its way or working there. */
export function reliefFor(trains, edgeId) {
  return (trains || []).find((t) => t.type === "emergency" && t.mission_edge === edgeId
    && !t.returning_home && t.status !== "available" && t.status !== "completed");
}

/** "on its way from Kalyan Junction, due 08:09" or "working at Titwala until the section reopens". */
export function reliefStatus(t, topo) {
  const route = t.route || [];
  if (t.relief_working) return `working at ${stationName(topo, route[route.length - 1])} until the section reopens`;
  if (!t.started) return `setting out from ${stationName(topo, route[0])}`;
  const arrival = stopsAhead(t).pop();
  return `on its way from ${stationName(topo, route[0])}${arrival ? `, due ${fmtClock(arrival.expected)}` : ""}`;
}

/** Message after closing a section: what was done, and the relief train sent to it. */
export function closedMessage(topo, what) {
  return (r) => (r?.relief_train
    ? `${what} Relief train ${r.relief_train} is on its way from ${stationName(topo, r.relief_from)}.`
    : what);
}

export function stationName(topo, id) {
  return topo?.stationById.get(id)?.name || id || "";
}

export function edgeName(topo, edge) {
  if (!edge) return "";
  return `${stationName(topo, edge.from_id)} – ${stationName(topo, edge.to_id)}`;
}

export function trainTypeLabel(type) {
  return type === "freight" ? "Freight" : type === "emergency" ? "Relief" : "Passenger";
}
