// Station / train lookup for the search box and the station pickers.

function norm(s) {
  return (s || "").toLowerCase().normalize("NFKD").replace(/[^a-z0-9ऀ-ॿ ]+/g, " ").trim();
}

// Match quality, shared by every kind of result: 0 exact code, 1 starts
// with the query, 2 a word starts with it, 3 contains it anywhere.

function stationHits(topo, query, limit) {
  const q = norm(query);
  if (!topo || q.length < 2) return [];
  const qCode = query.trim().toUpperCase();
  const hits = [];
  for (const s of topo.stations) {
    const name = norm(s.name);
    let score;
    if (s.ref && s.ref.toUpperCase() === qCode) score = 0;
    else if (name.startsWith(q)) score = 1;
    else if (name.includes(` ${q}`)) score = 2;
    else if (name.includes(q) || (s.name_hi && s.name_hi.includes(query.trim()))) score = 3;
    else continue;
    hits.push({ s, score, rank: topo.rank.get(s.id) || 1 });
  }
  hits.sort((a, b) => a.score - b.score || b.rank - a.rank || a.s.name.length - b.s.name.length);
  return hits.slice(0, limit);
}

export function searchStations(topo, query, limit = 8) {
  return stationHits(topo, query, limit).map((h) => h.s);
}

function zoneHits(topo, query, limit) {
  const q = norm(query);
  if (!topo?.zones?.length || q.length < 2) return [];
  const qCode = query.trim().toUpperCase();
  const hits = [];
  for (const z of topo.zones) {
    const name = norm(z.name);
    let score;
    if (z.code.toUpperCase() === qCode) score = 0;
    else if (name.startsWith(q) || name.includes(` ${q}`)) score = 1;
    else if (norm(z.hq).startsWith(q)) score = 2;
    else continue;
    hits.push({ z, score });
  }
  hits.sort((a, b) => a.score - b.score || a.z.name.localeCompare(b.z.name));
  return hits.slice(0, limit);
}

export function searchRegions(topo, query, limit = 2) {
  const q = norm(query);
  if (!topo?.regions?.length || q.length < 2) return [];
  return topo.regions
    .filter((r) => [r.name, r.title, r.hq].some((text) => norm(text).startsWith(q) || norm(text).includes(` ${q}`)))
    .slice(0, limit);
}

function trainHits(trains, query, limit) {
  const q = norm(query);
  if (!q) return [];
  const hits = [];
  for (const t of trains || []) {
    if (t.status === "completed") continue;
    const sid = norm(t.service_id);
    const id = norm(t.id);
    let score;
    // The service number or name is what people type; the unit id
    // (e.g. NCR-P05) only counts as a weak match.
    if (sid.startsWith(q)) score = 1;
    else if (sid.includes(` ${q}`)) score = 2;
    else if (sid.includes(q) || id.includes(q)) score = 3;
    else continue;
    hits.push({ t, score });
  }
  hits.sort((a, b) => a.score - b.score);
  return hits.slice(0, limit);
}

/** Everything the search box offers, best match first: a station or zone
 *  code typed exactly ("DR", "NCR") beats a train whose name merely contains
 *  those letters. Ties keep the order regions, zones, trains, stations. */
export function searchAll(topo, trains, query, limit = 8) {
  const out = [
    ...searchRegions(topo, query).map((r) => ({ kind: "region", id: r.code, r, score: 1 })),
    ...zoneHits(topo, query, 3).map((h) => ({ kind: "zone", id: h.z.code, z: h.z, score: h.score })),
    ...trainHits(trains, query, 4).map((h) => ({ kind: "train", id: h.t.id, t: h.t, score: h.score })),
    ...stationHits(topo, query, limit).map((h) => ({ kind: "station", id: h.s.id, s: h.s, score: h.score })),
  ];
  // Array.prototype.sort is stable, so equal scores keep the order above.
  return out.sort((a, b) => a.score - b.score).slice(0, limit);
}
