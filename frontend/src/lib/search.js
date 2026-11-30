// Station / train lookup for the search box and the station pickers.

function norm(s) {
  return (s || "").toLowerCase().normalize("NFKD").replace(/[^a-z0-9ऀ-ॿ ]+/g, " ").trim();
}

export function searchStations(topo, query, limit = 8) {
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
  return hits.slice(0, limit).map((h) => h.s);
}

export function searchZones(topo, query, limit = 3) {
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
  return hits.slice(0, limit).map((h) => h.z);
}

export function searchRegions(topo, query, limit = 2) {
  const q = norm(query);
  if (!topo?.regions?.length || q.length < 2) return [];
  return topo.regions
    .filter((r) => [r.name, r.title, r.hq].some((text) => norm(text).startsWith(q) || norm(text).includes(` ${q}`)))
    .slice(0, limit);
}

export function searchTrains(trains, query, limit = 4) {
  const q = norm(query);
  if (!q) return [];
  return (trains || [])
    .filter((t) => t.status !== "completed")
    .filter((t) => norm(t.service_id).includes(q) || norm(t.id).includes(q))
    .slice(0, limit);
}
