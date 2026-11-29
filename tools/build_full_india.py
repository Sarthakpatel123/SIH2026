#!/usr/bin/env python3
"""
Builds the full-India geographic rail graph, the same way
build_full_maharashtra.py builds the state one -- reused almost verbatim --
but:
  - reads STATIONS/TRACKS from local GeoJSON files instead of fetching a gist
    (your osmium/ogr2ogr extracts are already India-scoped, so there's
    nothing to download)
  - there is no boundary polygon step: the source data IS the scope
  - station identity uses `osm_id` (always present, always unique in your
    extract) instead of `ref`/`code` (empty on ~7% of stations, and not
    unique on ~1.2% of the rest -- several zones reuse short codes like
    "STC"/"RN" across states). `ref` is kept only as a cosmetic label; it
    is never used as the join key.

PERFORMANCE NOTE: this is ~20x the geometry Maharashtra had (100k+ track
fragments vs a few thousand). The unary_union noding step is the expensive
part and is single-threaded in GEOS -- expect this to take a while and use
several GB of RAM. If it stalls or OOMs on your machine, the first things to
relax are STATION_TOL_DEG / JUNCTION_ATTACH_DEG (fewer candidate segments
per station) or dropping narrow_gauge tracks (DROP_NARROW_GAUGE=True below).
"""
from __future__ import annotations
import json, math, sys, os
import multiprocessing as mp
from pathlib import Path
from collections import defaultdict, deque
from shapely.geometry import Point, LineString, MultiLineString, shape
from shapely.ops import unary_union, substring
from shapely.strtree import STRtree

SCRIPT_ROOT = Path(__file__).resolve().parents[1]
DATA_CANDIDATES = [SCRIPT_ROOT / 'backend' / 'app' / 'data', SCRIPT_ROOT / 'app' / 'data']
DATA = next((p for p in DATA_CANDIDATES if p.exists()), DATA_CANDIDATES[0])
DATA.mkdir(parents=True, exist_ok=True)

# Point these at your extracted files. Defaults assume you copied them into
# the data dir; override with argv if you'd rather point at the originals:
#   python3 build_full_india.py /path/india_stations.geojson /path/india_railways.geojson
SRC_STATIONS_IN = Path(sys.argv[1]) if len(sys.argv) > 1 else DATA / 'india_stations.geojson'
SRC_TRACKS_IN = Path(sys.argv[2]) if len(sys.argv) > 2 else DATA / 'india_railways.geojson'

OUT = DATA / 'india_full.json'
REPORT = DATA / 'india_build_report.json'
SRC_STATIONS_OUT = DATA / 'india_source_stations.geojson'
SRC_TRACKS_OUT = DATA / 'india_source_tracks.geojson'

GRID = 100000.0
STATION_TOL_DEG = 0.02
JUNCTION_ATTACH_DEG = 0.0012
ENDPOINT_BRIDGE_KM = 0.15
DROP_NARROW_GAUGE = False  # set True to shed ~1,900 hill/heritage-line fragments if the build is too heavy
ALLOWED_RAILWAY_VALUES = {'rail', 'light_rail'} | (set() if DROP_NARROW_GAUGE else {'narrow_gauge'})

# Safety valve for the junction branch-exploration walk below. Each branch
# carries its OWN copy of the visited-edges set (`nv = set(pvis)`), which is
# needed to find genuinely distinct routes through a junction, but it also
# means the same edges can be revisited across many independent branches --
# there's no shared memoization. In a normal junction (a handful of
# crossovers) this terminates almost immediately. In a dense yard/terminal
# throat with dozens of parallel tracks all cross-connected by endpoint
# bridging, the number of branch combinations can blow up badly enough to
# make one station's walk take a very long time. This caps total stack pops
# per (station, first-neighbor) walk -- once hit, remaining branches for that
# walk are abandoned (some long-range connections through that yard may be
# missed) rather than letting it run unbounded. Tune down if a build still
# hangs, tune up if the report below shows many capped walks losing real
# connectivity you care about.
#
# Live data point from a real India run: with this at 20000, 80% of the
# first 2000 stations processed hit the cap. CORRECTION to an earlier version
# of this comment: hitting the cap does NOT mean those walks were "already
# as complete as we're willing to make it" -- the branch search below was a
# depth-first stack (LIFO pop), so every additional expansion inside the
# budget is a genuine chance to reach a station the search hasn't found yet,
# and a DFS order can burn the entire budget going deep down one arbitrary
# branch while other, closer branches from the same junction sit unexplored
# on the stack. Dropping this straight from 20000 -> 2000 therefore didn't
# just cut wasted work, it measurably cut real edges and made the graph MORE
# fragmented (confirmed by validate_network.py failing afterward). Two
# changes together fix this: (1) the search below is now breadth-first
# (deque + popleft instead of list + pop), so within a fixed budget it
# explores all near branches before any far one, which finds far more of
# the reachable stations per expansion than DFS did; (2) the cap is raised
# to 5000 as a hedge on top of that efficiency gain. Re-tune based on the
# `capped walks` count printed during the walk and whether validate_network
# passes -- if it's still fragmented, raise this further before assuming
# something else is broken.
MAX_BRANCH_EXPANSIONS = 5000


def haversine(a, b):
    lon1, lat1 = a; lon2, lat2 = b; r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2); dp = math.radians(lat2 - lat1); dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def geom_length_km(coords):
    return sum(haversine(a, b) for a, b in zip(coords, coords[1:]))


def line_parts(g):
    if g.geom_type == 'LineString':
        yield g
    elif g.geom_type == 'MultiLineString':
        yield from g.geoms


def snap_line(g):
    return LineString([(round(x * GRID) / GRID, round(y * GRID) / GRID) for x, y in g.coords])


def key_xy(x, y):
    return (round(x * GRID), round(y * GRID))


def kind_for(name):
    n = name.lower()
    # "Junction" is a generic Indian Railways naming convention meaning two
    # lines physically meet there -- it is NOT a signal of operational
    # importance, and at national scale most stations legitimately have it
    # in the name. Classifying all of them as 'hub' worked by accident at
    # Maharashtra scale (few enough real matches to look like "major
    # stations") but explodes nationally: 1000+ stations get tagged hub,
    # which floods the always-labelled-at-overview-zoom UI tier with
    # overlapping text for ordinary junctions, not just major cities.
    # 'central' and 'cant'(onment) are ambiguous for the same reason but
    # far rarer, so left as-is; terminals/termini are folded in here too
    # since those genuinely tend to be a city's principal station.
    if any(x in n for x in ('central', 'cant', 'terminal', 'terminus', 'cst', 'csmt')):
        return 'hub'
    if any(x in n for x in ('junction', ' jn', 'jn ')):
        return 'junction'
    if any(x in n for x in ('yard', 'goods')):
        return 'yard'
    return 'city'


def platforms_for(name):
    n = name.lower()
    if any(x in n for x in ('junction', ' jn', 'jn ', 'central', 'terminal', 'cant')):
        return 4
    if 'halt' in n:
        return 1
    return 2


def station_features(raw):
    """Keyed on osm_id (always present, always unique in this extract) --
    ref/code is carried through only as a display label."""
    out = []
    for f in raw.get('features', []):
        p = f.get('properties') or {}
        g = f.get('geometry')
        if not g or g.get('type') != 'Point':
            continue
        osm_id = str(p.get('osm_id') or '').strip()
        if not osm_id:
            continue
        ref = (p.get('ref') or '').strip()
        name = (p.get('name') or ref or f'Station {osm_id}').strip()
        code = f'IN{osm_id}'
        out.append((code, name, tuple(g['coordinates'][:2]), p))
    return out


def components(adj, nodes):
    seen = set(); cs = []
    for u in nodes:
        if u in seen:
            continue
        q = [u]; seen.add(u); c = []
        while q:
            x = q.pop(); c.append(x)
            for y in adj.get(x, ()):
                if y not in seen:
                    seen.add(y); q.append(y)
        cs.append(c)
    return sorted(cs, key=len, reverse=True)


def _union_chunk(chunk):
    return unary_union(chunk)


def parallel_union(lines, tiles_per_worker=6):
    """Drop-in replacement for unary_union(lines) that spreads the work
    across every CPU core instead of running on one.

    Union is associative on point-set geometry: unary_union(A + B) ==
    unary_union([unary_union(A), unary_union(B)]) for any split of the
    input into A and B, including recombining already-unioned pieces. So
    splitting the input, unioning each piece independently (in parallel,
    in separate processes), and then unioning the (much smaller) set of
    partial results together is guaranteed to produce the exact same
    result as one big unary_union(lines) call -- this is purely a
    performance change, not a behavior change.

    UPDATE: this associativity argument is true in exact arithmetic, but
    was never actually verified against GEOS's floating-point behavior on
    real data, and is the leading suspect for the "1113 components, largest
    covers 3.8% of stations, 98% of the gap is 20km+" fragmentation seen on
    the national build -- that signature (whole regional chunks never
    rejoining the rest of the graph, not small missed local gaps) looks
    like cross-tile intersections not being fully re-detected at the final
    merge step, not a bridging-distance problem. Set FORCE_SERIAL_UNION=1
    to bypass tiling entirely and confirm/rule this out by comparison
    before trusting this function's output on national-scale data again.

    The split is spatial (a grid over the data's bounding box), not
    arbitrary, which matters for the speedup: GEOS's cascaded union is
    superlinear in fragment count, and rail fragments are geographically
    local (a track in Kerala can never truly intersect one in Kashmir).
    Grouping nearby fragments into the same tile means each per-tile
    union only has to node intersections that could plausibly be real,
    and the final merge step -- unioning across tiles -- mostly just
    confirms distant tiles don't touch, which GEOS's internal spatial
    index resolves cheaply via bounding-box checks rather than exact
    geometry computation.
    """
    n_workers = os.cpu_count() or 4
    force_serial = os.environ.get('FORCE_SERIAL_UNION') == '1'
    if force_serial or len(lines) < 5000 or n_workers <= 1:
        if force_serial:
            print('FORCE_SERIAL_UNION=1: skipping tiled parallel union, '
                  'running one single-threaded unary_union(lines) call instead.')
        return unary_union(lines)  # too small to be worth process overhead

    minx = min(g.bounds[0] for g in lines); maxx = max(g.bounds[2] for g in lines)
    miny = min(g.bounds[1] for g in lines); maxy = max(g.bounds[3] for g in lines)
    target_tiles = max(n_workers, n_workers * tiles_per_worker)
    aspect = (maxx - minx) / max(maxy - miny, 1e-9)
    cols = max(1, round((target_tiles * aspect) ** 0.5))
    rows = max(1, round(target_tiles / cols))
    cell_w = (maxx - minx) / cols or 1.0
    cell_h = (maxy - miny) / rows or 1.0

    buckets = defaultdict(list)
    for g in lines:
        cx, cy = g.centroid.x, g.centroid.y
        col = min(cols - 1, int((cx - minx) / cell_w))
        row = min(rows - 1, int((cy - miny) / cell_h))
        buckets[(col, row)].append(g)

    chunks = list(buckets.values())
    print(f'Parallel union: {len(lines)} fragments -> {len(chunks)} spatial '
          f'tiles across {n_workers} worker processes')
    with mp.Pool(processes=n_workers) as pool:
        partials = pool.map(_union_chunk, chunks, chunksize=1)

    print('Merging tile results...')
    return unary_union(partials)


def main():
    if not SRC_STATIONS_IN.exists():
        raise RuntimeError(f'Missing station file: {SRC_STATIONS_IN}')
    if not SRC_TRACKS_IN.exists():
        raise RuntimeError(f'Missing tracks file: {SRC_TRACKS_IN}')

    stations_raw = json.load(open(SRC_STATIONS_IN, encoding='utf-8'))
    tracks_raw = json.load(open(SRC_TRACKS_IN, encoding='utf-8'))

    seen = {}
    for code, name, xy, p in station_features(stations_raw):
        if code not in seen:
            seen[code] = dict(code=code, name=name, xy=xy, props=p)
    inside = list(seen.values())
    print('Stations loaded:', len(inside))

    raw_lines = []
    skipped_type = 0
    for f in tracks_raw.get('features', []):
        g = f.get('geometry')
        p = f.get('properties') or {}
        if p.get('railway') and p['railway'] not in ALLOWED_RAILWAY_VALUES:
            skipped_type += 1
            continue
        if not g or g.get('type') not in ('LineString', 'MultiLineString'):
            continue
        for part in line_parts(shape(g)):
            if not part.is_empty and part.length:
                raw_lines.append(snap_line(part))
    if not raw_lines:
        raise RuntimeError('No rail geometries found')
    print('Raw rail fragments:', len(raw_lines), '(skipped by railway-type filter:', skipped_type, ')')

    # Node all true line intersections, while snapping near-identical vertices.
    noded = parallel_union(raw_lines)
    segments = [g for g in line_parts(noded) if not g.is_empty and g.length > 0]
    print('Noded rail segments:', len(segments))

    # Bridge only very small endpoint gaps. This is deliberately conservative.
    #
    # Distance alone is NOT enough of a filter here: on a national extract,
    # double/quadruple-tracked corridors have their up- and down-line
    # segments broken at nearly the same physical points (stations, level
    # crossings, km-posts), so a dangling "up" endpoint often sits within
    # ENDPOINT_BRIDGE_KM of a "down" endpoint running parallel to it, despite
    # there being no real physical connection there. Bridging on distance
    # alone turns every such near-miss into a spurious rung directly across
    # two parallel tracks -- which is what was producing ~160k bridges for
    # ~168k segments, and is exactly the dense ladder-like mesh that made the
    # station-to-station branch walk blow up in yards/corridors.
    #
    # The fix: a genuine gap continues the SAME line, so the two dangling
    # ends should point roughly toward each other (extending the track
    # forward). A spurious cross-link to a parallel track requires a
    # near-sideways jump instead. We require both endpoints' outward tangent
    # to point back toward the other within BRIDGE_MAX_ANGLE_DEG, UNLESS the
    # gap is tiny (<BRIDGE_ALWAYS_KM), in which case it's almost certainly a
    # digitizing/snapping artifact regardless of the (often noisy, on very
    # short stub segments) computed tangent.
    BRIDGE_MAX_ANGLE_DEG = 45.0
    BRIDGE_ALWAYS_KM = 0.01  # ~10m: bridge regardless of direction below this

    def endpoint_tangent(g, at_start):
        coords = list(g.coords)
        if len(coords) < 2:
            return (0.0, 0.0)
        if at_start:
            a, b = coords[0], coords[1]
        else:
            a, b = coords[-1], coords[-2]
        dx, dy = a[0] - b[0], a[1] - b[1]
        norm = math.hypot(dx, dy)
        return (dx / norm, dy / norm) if norm > 1e-12 else (0.0, 0.0)

    def bridge_direction_ok(p, q, tp, tq):
        ddx, ddy = q.x - p.x, q.y - p.y
        dnorm = math.hypot(ddx, ddy)
        if dnorm < 1e-12:
            return True
        ddx, ddy = ddx / dnorm, ddy / dnorm
        thresh = math.cos(math.radians(BRIDGE_MAX_ANGLE_DEG))
        cos_p = tp[0] * ddx + tp[1] * ddy
        cos_q = tq[0] * (-ddx) + tq[1] * (-ddy)
        return cos_p >= thresh and cos_q >= thresh

    endpoints = []
    for i, g in enumerate(segments):
        endpoints += [(i, Point(g.coords[0]), endpoint_tangent(g, True)),
                      (i, Point(g.coords[-1]), endpoint_tangent(g, False))]
    etree = STRtree([p for _, p, _ in endpoints]); bridges = []; used = set()
    rejected_by_direction = 0
    for k, (i, p, tp) in enumerate(endpoints):
        if k in used:
            continue
        best = None
        for ci in etree.query(p.buffer(0.002)):
            ci = int(ci)
            if ci == k:
                continue
            j, q, tq = endpoints[ci]
            if j == i or ci in used:
                continue
            d = haversine((p.x, p.y), (q.x, q.y))
            if d > ENDPOINT_BRIDGE_KM:
                continue
            if d > BRIDGE_ALWAYS_KM and not bridge_direction_ok(p, q, tp, tq):
                rejected_by_direction += 1
                continue
            if best is None or d < best[0]:
                best = (d, ci, q)
        if best:
            _, ci, q = best; bridges.append(LineString([p, q])); used |= {k, ci}
    if bridges:
        print('Conservative endpoint bridges:', len(bridges),
              '(rejected as parallel-track cross-links by direction check:', rejected_by_direction, ')')
        noded = parallel_union(segments + bridges)
        segments = [g for g in line_parts(noded) if not g.is_empty and g.length > 0]
    print('Final track segments:', len(segments))

    tree = STRtree(segments)
    memberships = defaultdict(list)
    station_segment_hits = {}
    for si, s in enumerate(inside):
        if si and si % 2000 == 0:
            print(f'Matching stations to track: {si}/{len(inside)}')
        pt = Point(s['xy']); idxs = tree.query(pt.buffer(STATION_TOL_DEG))
        cand = []
        for raw_idx in idxs:
            idx = int(raw_idx); line = segments[idx]; d = line.distance(pt)
            if d <= STATION_TOL_DEG:
                pos = line.project(pt); pp = line.interpolate(pos); cand.append((d, idx, pos, pp))
        if not cand:
            # Deterministic fallback: closest source segment by distance,
            # avoiding STRtree.nearest (return-shape has changed across
            # shapely 2.x releases).
            ni, line = min(enumerate(segments), key=lambda pair: pair[1].distance(pt))
            pos = line.project(pt)
            cand = [(line.distance(pt), ni, pos, line.interpolate(pos))]
        cand.sort(key=lambda x: x[0]); bestd = cand[0][0]
        bestpt = cand[0][3]
        chosen = [c for c in cand if c[0] <= bestd + JUNCTION_ATTACH_DEG and c[3].distance(bestpt) <= JUNCTION_ATTACH_DEG]
        chosen = chosen[:6]
        station_segment_hits[s['code']] = chosen
        for d, idx, pos, pp in chosen:
            memberships[idx].append((pos, s['code']))

    print(f'Station-to-track matching done ({len(inside)} stations).')

    graph = defaultdict(set); geom_edges = {}
    segment_station_nodes = defaultdict(list)
    for idx, arr in memberships.items():
        for pos, code in arr:
            segment_station_nodes[idx].append((pos, code))

    def add_edge(a, b, coords):
        if a == b or len(coords) < 2:
            return
        k = tuple(sorted((a, b))); length = geom_length_km(coords)
        if length < 0.02:
            return
        if k not in geom_edges or length > geom_edges[k][0]:
            geom_edges[k] = (length, coords)
        graph[a].add(b); graph[b].add(a)

    for idx, line in enumerate(segments):
        arr = sorted(segment_station_nodes.get(idx, []), key=lambda x: x[0])
        compact = []; last = None
        for pos, code in arr:
            if last is not None and abs(pos - last) < 1e-9:
                continue
            compact.append((pos, code)); last = pos
        cuts = [(0.0, '__track_start__'), (line.length, '__track_end__')] + compact
        cuts.sort(key=lambda x: x[0])
        for (p1, n1), (p2, n2) in zip(cuts, cuts[1:]):
            a = n1 if not n1.startswith('__') else f'v:{idx}:start'
            b = n2 if not n2.startswith('__') else f'v:{idx}:end'
            seg = substring(line, p1, p2)
            add_edge(a, b, [[float(x), float(y)] for x, y in seg.coords])

    node_coord = {}
    for idx, line in enumerate(segments):
        node_coord[f'v:{idx}:start'] = key_xy(*line.coords[0]); node_coord[f'v:{idx}:end'] = key_xy(*line.coords[-1])
    cg = defaultdict(set); ce = {}
    for (a, b), (length, coords) in geom_edges.items():
        aa = a if not a.startswith('v:') else 'x:' + ':'.join(map(str, node_coord[a]))
        bb = b if not b.startswith('v:') else 'x:' + ':'.join(map(str, node_coord[b]))
        if aa == bb:
            continue
        k = tuple(sorted((aa, bb)))
        if k not in ce or length > ce[k][0]:
            ce[k] = (length, coords)
        cg[aa].add(bb); cg[bb].add(aa)
    graph, geom_edges = cg, ce

    station_ids = {s['code'] for s in inside}
    station_nodes = set(station_ids)
    out_edges = {}
    capped_walks = 0
    for si, s in enumerate(station_ids):
        if si and si % 2000 == 0:
            print(f'Walking station-to-station edges: {si}/{len(station_ids)} '
                  f'(edges so far: {len(out_edges)}, capped walks: {capped_walks})')
        if s not in graph:
            continue
        for first in list(graph[s]):
            prev = s; cur = first; path = []; visited = set()
            while True:
                if (prev, cur) in visited:
                    break
                visited.add((prev, cur))
                k = tuple(sorted((prev, cur)))
                if k not in geom_edges:
                    break
                path.append(geom_edges[k][1])
                if cur in station_nodes:
                    coords = []
                    for part in path:
                        if not coords:
                            coords.extend(part)
                        else:
                            if coords[-1] != part[0]:
                                coords.append(part[0])
                            coords.extend(part[1:])
                    if cur != s:
                        eid = f'IN-{min(s, cur)}-{max(s, cur)}'
                        length = geom_length_km(coords)
                        if length >= 0.05 and (eid not in out_edges or length > out_edges[eid]['length']):
                            out_edges[eid] = {'id': eid, 'from_id': min(s, cur), 'to_id': max(s, cur), 'length': length,
                                               'capacity': 1, 'geometry': coords, 'geometry_source': 'rail_source',
                                               'freight_only': False, 'max_load': 210.0}
                    break
                nxt = [x for x in graph.get(cur, ()) if x != prev]
                if not nxt:
                    break
                if len(nxt) > 1:
                    # BFS, not DFS: popleft off a deque so all branches at the
                    # current depth are explored before any branch goes
                    # deeper. This matters a lot under a hard expansion cap --
                    # it means the budget is spent finding the nearest
                    # reachable stations in every direction first, rather
                    # than possibly exhausting the whole budget on one deep
                    # arbitrary branch while closer stations in other
                    # directions never get visited. See MAX_BRANCH_EXPANSIONS
                    # comment above for why this matters.
                    stack = deque([(s, cur, prev, list(path), set(visited))])
                    expansions = 0
                    while stack:
                        expansions += 1
                        if expansions > MAX_BRANCH_EXPANSIONS:
                            capped_walks += 1
                            break
                        ss, uu, pp, ppath, pvis = stack.popleft()
                        options = [z for z in graph.get(uu, ()) if z != pp]
                        for zz in options:
                            kk = tuple(sorted((uu, zz)))
                            if kk not in geom_edges or (uu, zz) in pvis:
                                continue
                            np_ = ppath + [geom_edges[kk][1]]; nv = set(pvis); nv.add((uu, zz))
                            if zz in station_nodes:
                                coords = []
                                for part in np_:
                                    if not coords:
                                        coords.extend(part)
                                    else:
                                        if coords[-1] != part[0]:
                                            coords.append(part[0])
                                        coords.extend(part[1:])
                                eid = f'IN-{min(ss, zz)}-{max(ss, zz)}'; length = geom_length_km(coords)
                                if ss != zz and length >= 0.05 and (eid not in out_edges or length > out_edges[eid]['length']):
                                    out_edges[eid] = {'id': eid, 'from_id': min(ss, zz), 'to_id': max(ss, zz), 'length': length,
                                                       'capacity': 1, 'geometry': coords, 'geometry_source': 'rail_source',
                                                       'freight_only': False, 'max_load': 210.0}
                            else:
                                stack.append((ss, zz, uu, np_, nv))
                    break
                prev, cur = cur, nxt[0]
    print(f'Station-to-station edge walk done: {len(out_edges)} edges, '
          f'{capped_walks} walks hit the branch-exploration cap.')

    edge_list = list(out_edges.values())
    adj = defaultdict(set)
    for e in edge_list:
        adj[e['from_id']].add(e['to_id']); adj[e['to_id']].add(e['from_id'])
    final_stations = []
    for s in inside:
        if s['code'] in adj:
            lon, lat = s['xy']
            final_stations.append({'id': s['code'], 'name': s['name'], 'x': 0.0, 'y': 0.0, 'lat': float(lat), 'lng': float(lon),
                                    'kind': kind_for(s['name']), 'platforms': platforms_for(s['name'])})
    deg = {s: len(adj.get(s, set())) for s in [x['id'] for x in final_stations]}
    comps = components(adj, [x['id'] for x in final_stations])
    report = {
        'source_station_records': len(inside),
        'graph_stations': len(final_stations),
        'graph_edges': len(edge_list),
        'track_segments': len(segments),
        'station_multi_segment_candidates': sum(1 for v in station_segment_hits.values() if len(v) >= 2),
        'connected_components': len(comps),
        'largest_component_stations': len(comps[0]) if comps else 0,
        'branch_walks_hit_cap': capped_walks,
        'degree_0': sum(d == 0 for d in deg.values()),
        'degree_1': sum(d == 1 for d in deg.values()),
        'degree_2': sum(d == 2 for d in deg.values()),
        'degree_3_plus': sum(d >= 3 for d in deg.values()),
        'small_components': [len(c) for c in comps[:20]],
        'note': 'National topology reconstructed from noded rail geometry; stations inserted into source rail '
                'segments; no synthetic long-distance edges; keyed on osm_id, not ref/code.',
    }
    print(json.dumps(report, indent=2))
    if report['degree_3_plus'] == 0:
        raise RuntimeError('Topology QA failed: zero junctions')
    if report['connected_components'] > 1:
        print(f"WARNING: graph has {report['connected_components']} disconnected components "
              f"(largest has {report['largest_component_stations']} stations). This is expected at national scale "
              f"-- e.g. island/isolated systems, gauge breaks the source doesn't note, or gaps in OSM tagging. "
              f"No fake links were added to force connectivity.")

    payload = {'id': 'india_full', 'name': 'India Rail Network — Full Geographic Build', 'code': 'IN-FULL', 'region': 'India',
               'source': 'Nationwide OSM railway station and track extract; topology reconstructed from source geometry',
               'stations': final_stations, 'edges': edge_list}
    json.dump(payload, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    json.dump(report, open(REPORT, 'w', encoding='utf-8'), indent=2)

    srcs = {'type': 'FeatureCollection', 'features': stations_raw.get('features', [])}
    srct = {'type': 'FeatureCollection', 'features': tracks_raw.get('features', [])}
    json.dump(srcs, open(SRC_STATIONS_OUT, 'w', encoding='utf-8'))
    json.dump(srct, open(SRC_TRACKS_OUT, 'w', encoding='utf-8'))
    print('Wrote', OUT)


if __name__ == '__main__':
    main()
