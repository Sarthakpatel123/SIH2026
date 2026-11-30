"""Indian Railways zones: names, headquarters, station assignment and summaries.

Station zones come from the OpenStreetMap `operator` tags kept by the network
builder. Those tags are uneven: most use the short code ("NCR"), some spell
the zone out ("North Central Railway"), some say only "Indian Railways", and
about 1.5% of stations have none. `assign_zones` cleans that up in place so
every station on the national graph belongs to exactly one zone.
"""
from collections import Counter, defaultdict

ZONES = {
    "CR": {"name": "Central Railway", "hq": "Mumbai"},
    "ER": {"name": "Eastern Railway", "hq": "Kolkata"},
    "ECR": {"name": "East Central Railway", "hq": "Hajipur"},
    "ECoR": {"name": "East Coast Railway", "hq": "Bhubaneswar"},
    "NR": {"name": "Northern Railway", "hq": "New Delhi"},
    "NCR": {"name": "North Central Railway", "hq": "Prayagraj", "divisions": ["Prayagraj", "Jhansi", "Agra"]},
    "NER": {"name": "North Eastern Railway", "hq": "Gorakhpur"},
    "NFR": {"name": "Northeast Frontier Railway", "hq": "Guwahati"},
    "NWR": {"name": "North Western Railway", "hq": "Jaipur"},
    "SR": {"name": "Southern Railway", "hq": "Chennai"},
    "SCR": {"name": "South Central Railway", "hq": "Secunderabad"},
    "SCoR": {"name": "South Coast Railway", "hq": "Visakhapatnam"},
    "SER": {"name": "South Eastern Railway", "hq": "Kolkata"},
    "SECR": {"name": "South East Central Railway", "hq": "Bilaspur"},
    "SWR": {"name": "South Western Railway", "hq": "Hubballi"},
    "WR": {"name": "Western Railway", "hq": "Mumbai"},
    "WCR": {"name": "West Central Railway", "hq": "Jabalpur"},
    "KR": {"name": "Konkan Railway", "hq": "Navi Mumbai", "operator": "Konkan Railway Corporation"},
}

_BY_CODE = {code.upper(): code for code in ZONES}
_BY_NAME = {meta["name"].lower(): code for code, meta in ZONES.items()}
_BY_NAME.update({
    "eastern railways": "ER",
    "north east frontier railway": "NFR",
    "konkan railway corporation": "KR",
    "krcl": "KR",
})

# Stations whose zone in the source data is missing or wrong.
ZONE_OVERRIDES = {
    "NGP": "CR",   # Nagpur Junction is on Central Railway's Nagpur division.
    "HRS": "NCR",  # Hathras Junction is on NCR's Delhi-Kanpur main line (Hathras City and Kila are NER).
}

# A zone tagged on only a handful of stations is a mapping artefact rather
# than a usable zone (the new South Coast Railway, for example, is still
# mapped under its old zones almost everywhere). Those stations take the
# zone of the stations around them instead.
MIN_ZONE_STATIONS = 10


def normalize_zone(raw: str) -> str:
    z = (raw or "").strip()
    if not z:
        return ""
    return _BY_CODE.get(z.upper()) or _BY_NAME.get(z.lower(), "")


def _fill_from_neighbours(stations, by_id, adj) -> int:
    """Give each zone-less station the most common zone among its neighbours
    (nearest neighbour breaks ties), spreading inward until nothing changes."""
    filled = 0
    pending = [s for s in stations if not s.zone]
    while pending:
        decided = []
        for s in pending:
            votes, nearest = Counter(), {}
            for other, km in adj.get(s.id, ()):
                z = by_id[other].zone
                if z:
                    votes[z] += 1
                    nearest[z] = min(nearest.get(z, float("inf")), km)
            if votes:
                decided.append((s, max(votes, key=lambda z: (votes[z], -nearest[z]))))
        if not decided:
            break
        # Apply after the pass so the result does not depend on list order.
        for s, z in decided:
            s.zone = z
        filled += len(decided)
        pending = [s for s in pending if not s.zone]
    return filled


def assign_zones(stations, edges) -> dict:
    """Normalise every station's zone in place. Returns counts for logging."""
    by_id = {s.id: s for s in stations}
    adj = defaultdict(list)
    for e in edges:
        adj[e.from_id].append((e.to_id, e.length))
        adj[e.to_id].append((e.from_id, e.length))

    overridden = 0
    for s in stations:
        forced = ZONE_OVERRIDES.get((s.ref or "").upper())
        if forced:
            overridden += s.zone != forced
            s.zone = forced
        else:
            s.zone = normalize_zone(s.zone)

    filled = _fill_from_neighbours(stations, by_id, adj)
    sizes = Counter(s.zone for s in stations if s.zone)
    tiny = {z for z, n in sizes.items() if n < MIN_ZONE_STATIONS}
    if tiny:
        for s in stations:
            if s.zone in tiny and (s.ref or "").upper() not in ZONE_OVERRIDES:
                s.zone = ""
        filled += _fill_from_neighbours(stations, by_id, adj)
    return {
        "overridden": overridden,
        "filled": filled,
        "folded_zones": sorted(tiny),
        "unassigned": sum(1 for s in stations if not s.zone),
    }


def zone_summaries(stations, edges, timetable_zones=()) -> list:
    """Static facts about each zone on this network, for the zone pages."""
    by_id = {s.id: s for s in stations}
    acc = defaultdict(lambda: {
        "stations": 0, "junctions": 0, "track_km": 0.0, "dfc_km": 0.0,
        "links": Counter(), "box": [180.0, 90.0, -180.0, -90.0],
    })
    for s in stations:
        if not s.zone:
            continue
        d = acc[s.zone]
        d["stations"] += 1
        if s.kind in ("junction", "hub"):
            d["junctions"] += 1
        if s.lat or s.lng:
            b = d["box"]
            b[0], b[1] = min(b[0], s.lng), min(b[1], s.lat)
            b[2], b[3] = max(b[2], s.lng), max(b[3], s.lat)
    for e in edges:
        za, zb = by_id[e.from_id].zone, by_id[e.to_id].zone
        if za and za == zb:
            acc[za]["track_km"] += e.length
            if e.freight_only:
                acc[za]["dfc_km"] += e.length
        elif za and zb:
            acc[za]["links"][zb] += 1
            acc[zb]["links"][za] += 1

    out = []
    for code, meta in ZONES.items():
        d = acc.get(code)
        if not d or not d["stations"]:
            continue
        b = d["box"]
        out.append({
            "code": code,
            "name": meta["name"],
            "hq": meta["hq"],
            "operator": meta.get("operator", "Indian Railways"),
            "divisions": meta.get("divisions", []),
            "stations": d["stations"],
            "junctions": d["junctions"],
            "track_km": round(d["track_km"]),
            "dfc_km": round(d["dfc_km"]),
            "neighbours": [{"code": z, "links": n} for z, n in d["links"].most_common()],
            "bounds": [[b[0], b[1]], [b[2], b[3]]] if b[0] <= b[2] else None,
            "timetable": code in timetable_zones,
        })
    return out
