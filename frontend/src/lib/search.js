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

export function searchTrains(trains, query, limit = 4) {
  const q = norm(query);
  if (!q) return [];
  return (trains || [])
    .filter((t) => t.status !== "completed")
    .filter((t) => norm(t.service_id).includes(q) || norm(t.id).includes(q))
    .slice(0, limit);
}
