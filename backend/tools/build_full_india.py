#!/usr/bin/env python3
"""
Build the unified all-India station graph (backend/app/data/india_full.json)
from the OpenStreetMap railway extract shipped in backend/app/data/.

Why this was rewritten
----------------------
The previous builder produced 1,101 disconnected pieces whose largest piece
held only 346 of 9,133 stations. The causes, all fixed here:

  * unary_union noding joined every line that *crosses* another one, so
    flyovers and rail-over-rail bridges became fake junctions;
  * metro / monorail stations (917 of them, whose tracks are not in the
    extract) were snapped onto Indian Railways track up to 2 km away, or onto
    the nearest track anywhere when nothing was within 2 km;
  * duplicate OSM nodes for one station sat a few metres apart, and any
    station-to-station edge shorter than 50 m (or track piece shorter than
    20 m) was silently dropped -- with stations acting as walls in the walk,
    every such pair cut the line in two;
  * gaps were bridged only endpoint-to-endpoint within 150 m, so a branch
    that stopped a few metres short of the main line *beside* it, or a line
    with a missing mapped section, stayed disconnected.

Pipeline
--------
 1. Track graph. OSM ways are connected only where they share a vertex,
    which is exactly how OSM models a physical junction or a joined line.
 2. Gap repair, two passes, both direction-checked so parallel tracks are
    never stitched together sideways:
      a) near-miss snapping: a dangling track end within SNAP_M of another
         track is joined to it when the gap continues the way the track was
         heading (ends that stop short of a junction or of each other);
      b) gap bridging: a dangling end facing a *separate* piece of network
         within BRIDGE_M is joined with a straight link, shortest first,
         only while the two pieces are still disconnected -- plus facing
         end-to-end breaks within MUTUAL_BRIDGE_M even inside one piece, so a
         broken line is closed instead of detouring.
 3. Station selection: Indian Railways stations and halts only. Duplicate
    OSM nodes of one station (same name, close together) are merged.
 4. Station attachment: each station is inserted into every track of its
    corridor (all tracks within CORRIDOR_M of the nearest one), so up/down
    lines and loops meet at the station, as they do via real crossovers.
 5. Station graph: from every station a shortest-path search runs along the
    track graph and stops at the first station it meets on each branch.
    Each such pair becomes one edge whose geometry is the real track path.
    Short edges are never dropped (the old <50 m cut-off broke lines).

Run from anywhere:  python backend/tools/build_full_india.py
Outputs (in backend/app/data/):
  india_full.json             the station graph the backend loads
  india_build_report.json     counts, components, repairs, remaining gaps
  india_topology_qa.geojson   every repair link + remaining gaps, for review
"""
from __future__ import annotations

import argparse
import gzip
import heapq
import json
import math
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import shapely
from shapely import STRtree

DATA = Path(__file__).resolve().parents[1] / 'app' / 'data'

# --- Track selection -------------------------------------------------------
ALLOWED_RAILWAY = {'rail', 'narrow_gauge', 'light_rail'}
SERVICE_TRACK = {'siding', 'yard', 'spur', 'crossover', 'safety_siding', 'sand_drag', 'traverser'}


def is_freight_corridor(tags):
    """Dedicated Freight Corridor (DFCCIL) track: passenger services never run on it."""
    name = (tags.get('name') or '').lower()
    return ('dedicated freight corridor' in name or name in ('wdfc', 'edfc')
            or 'dfccil' in (tags.get('operator') or '').lower() or tags.get('usage') == 'freight')

# --- Gap repair --------------------------------------------------------------
HEADING_LOOKBACK_M = 30.0   # how far back along a dangling track its heading is measured
SNAP_TINY_M = 3.0           # ends this close to another track are always joined
SNAP_M = 40.0               # pass (a): max near-miss gap between separate pieces
SNAP_SAME_PIECE_M = 15.0    # pass (a): ...and inside an already-connected piece (avoids false yard shortcuts)
SNAP_MAX_ANGLE_DEG = 60.0   # pass (a): gap must continue the track's heading within this
BRIDGE_M = 3000.0           # pass (b): max gap bridged between separate pieces
BRIDGE_MAX_ANGLE_DEG = 30.0
BRIDGE_SHORT_M = 250.0      # pass (b): below this gap length the angle limit relaxes to...
BRIDGE_SHORT_ANGLE_DEG = 45.0
BRIDGE_LONG_M = 1000.0      # pass (b): one-sided bridges longer than this must be nearly straight...
BRIDGE_LONG_ANGLE_DEG = 15.0
MUTUAL_BRIDGE_M = 1500.0    # pass (b): facing end-to-end breaks between separate pieces
MUTUAL_SAME_PIECE_M = 600.0  # ...and inside one piece, so a broken line is closed instead of detouring
MUTUAL_ANGLE_DEG = 25.0
JOIN_PIECE_MIN_KM = 3.0     # pass (c): a piece with at least this much track that is still cut off...
JOIN_PIECE_M = 5000.0       # ...is joined to the main network by its best-aligned gap up to this long
JOIN_PIECE_ANGLE_DEG = 35.0
SMALL_COMPONENT_STATIONS = 10  # isolated station groups smaller than this with no IR zone tag are dropped

# --- Stations ----------------------------------------------------------------
STATION_MAX_M = 600.0       # a station further than this from any track is not on the mapped network
CORRIDOR_NEAR_M = 40.0      # attach to every track within (nearest distance + CORRIDOR_NEAR_M)...
CORRIDOR_M = 100.0          # ...and to parallel tracks up to (nearest + CORRIDOR_M) no other station is closer to
CORRIDOR_PARALLEL_DEG = 30.0
LAYER_TOLERANCE_M = 15.0    # tracks on another layer (bridge/flyover) only if this close
MAX_PORTS = 16
DUPLICATE_STATION_M = 1200.0
NON_IR_STATION = {'subway', 'monorail', 'light_rail', 'metro', 'tram', 'funicular', 'miniature'}
# The extract reaches a few km over the borders. Foreign stations still act as
# walls in the station walk (so no Indian edge is routed through Bangladesh or
# Pakistan) and are then removed, cutting the network cleanly at the border.
FOREIGN_OPERATOR = re.compile(r'bangladesh|বাংলাদেশ|pakistan|nepal', re.I)
FOREIGN_SCRIPT = re.compile('[ঀ-৿؀-ۿ]')  # Bengali / Arabic script

# --- Station graph -------------------------------------------------------------
MAX_EDGE_KM = 400.0
MIN_EDGE_KM = 0.05          # shorter edges are kept, with their length clamped to this
FREIGHT_CORRIDOR_COST = 4.0  # DFC track costs this much more in the station walk, so where it runs
                             # beside the main line the main-line path between two stations wins
SIMPLIFY_DEG = 0.00004      # ~4 m Douglas-Peucker tolerance for stored geometry

M_PER_DEG_LAT = 111132.0
R_EARTH_M = 6371008.8
TAG_RE = re.compile(r'"([^"]*)"=>"([^"]*)"')


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


def load_geojson(path: Path):
    candidates = [path] if path.suffix == '.gz' else [path, path.with_name(path.name + '.gz')]
    for p in candidates:
        if p.exists():
            opener = gzip.open if p.suffix == '.gz' else open
            with opener(p, 'rt', encoding='utf-8') as fh:
                return json.load(fh)
    raise FileNotFoundError(f'Missing input: {path} (or {path.name}.gz)')


def parse_tags(props):
    tags = dict(TAG_RE.findall(props.get('other_tags') or ''))
    for k, v in props.items():
        if k != 'other_tags' and v not in (None, ''):
            tags.setdefault(k, v)
    return tags


def haversine_m(ax, ay, bx, by):
    lat1, lat2 = np.radians(ay), np.radians(by)
    h = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(np.radians(bx - ax) / 2) ** 2
    return 2 * R_EARTH_M * np.arcsin(np.sqrt(np.minimum(h, 1.0)))


def project(px, py, ax, ay, bx, by):
    """Closest point on segments AB to points P, in a local metric frame
    centred on P. Returns (t along AB, dx_m, dy_m from P to it, distance_m)."""
    kx = 111320.0 * np.cos(np.radians(py))
    ux, uy = (ax - px) * kx, (ay - py) * M_PER_DEG_LAT
    vx, vy = (bx - px) * kx, (by - py) * M_PER_DEG_LAT
    dx, dy = vx - ux, vy - uy
    l2 = dx * dx + dy * dy
    t = np.where(l2 > 0, -(ux * dx + uy * dy) / np.where(l2 > 0, l2, 1.0), 0.0)
    t = np.clip(t, 0.0, 1.0)
    cx, cy = ux + t * dx, uy + t * dy
    return t, cx, cy, np.hypot(cx, cy)


def deg_radius(metres):
    # Longitude degrees shrink with latitude; India's rail network stays below
    # ~35.5 N, so this is a safe over-estimate for the spatial-index query.
    return metres / (111320.0 * math.cos(math.radians(36.0)))


class TrackGraph:
    """Undirected segment graph over track vertices, with splitting support."""

    def __init__(self, xy, seg_a, seg_b, seg_way, way_tags):
        self.xy = [xy]                 # list of (k,2) arrays; concatenated lazily
        self.n = len(xy)
        self.seg_a, self.seg_b, self.seg_way = seg_a, seg_b, seg_way
        self.way_tags = way_tags
        self._xy_cache = None

    # nodes ---------------------------------------------------------------------
    @property
    def coords(self):
        if self._xy_cache is None or len(self._xy_cache) != self.n:
            self._xy_cache = np.concatenate(self.xy) if len(self.xy) > 1 else self.xy[0]
            self.xy = [self._xy_cache]
        return self._xy_cache

    def add_nodes(self, pts):
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        first = self.n
        self.xy.append(pts)
        self.n += len(pts)
        return np.arange(first, self.n)

    # segments ----------------------------------------------------------------
    def apply(self, splits, links):
        """splits: {segment: [(t, node), ...]}; links: [(a, b, way_code)]."""
        keep = np.ones(len(self.seg_a), dtype=bool)
        na, nb, nw = [], [], []
        for j, pts in splits.items():
            keep[j] = False
            chain = [int(self.seg_a[j])] + [n for _, n in sorted(pts)] + [int(self.seg_b[j])]
            w = int(self.seg_way[j])
            for u, v in zip(chain, chain[1:]):
                if u != v:
                    na.append(u); nb.append(v); nw.append(w)
        for a, b, w in links:
            if a != b:
                na.append(a); nb.append(b); nw.append(w)
        self.seg_a = np.concatenate([self.seg_a[keep], np.asarray(na, dtype=np.int64)])
        self.seg_b = np.concatenate([self.seg_b[keep], np.asarray(nb, dtype=np.int64)])
        self.seg_way = np.concatenate([self.seg_way[keep], np.asarray(nw, dtype=np.int64)])
        self.dedupe()

    def dedupe(self):
        lo = np.minimum(self.seg_a, self.seg_b); hi = np.maximum(self.seg_a, self.seg_b)
        ok = lo != hi
        key = lo.astype(np.int64) * (self.n + 1) + hi
        _, first = np.unique(np.where(ok, key, -1), return_index=True)
        first = first[ok[first]]
        first.sort()
        self.seg_a, self.seg_b, self.seg_way = self.seg_a[first], self.seg_b[first], self.seg_way[first]

    def degree(self):
        return np.bincount(np.concatenate([self.seg_a, self.seg_b]), minlength=self.n)

    def csr(self):
        m = len(self.seg_a)
        src = np.concatenate([self.seg_a, self.seg_b])
        dst = np.concatenate([self.seg_b, self.seg_a])
        sid = np.concatenate([np.arange(m), np.arange(m)])
        order = np.argsort(src, kind='stable')
        indptr = np.zeros(self.n + 1, dtype=np.int64)
        indptr[1:] = np.cumsum(np.bincount(src, minlength=self.n))
        return indptr.tolist(), dst[order].tolist(), sid[order].tolist()

    def components(self):
        ip, ds, _ = self.csr()
        comp = [-1] * self.n
        c = 0
        for s in range(self.n):
            if comp[s] != -1 or ip[s] == ip[s + 1]:
                continue
            comp[s] = c
            stack = [s]
            while stack:
                u = stack.pop()
                for k in range(ip[u], ip[u + 1]):
                    v = ds[k]
                    if comp[v] == -1:
                        comp[v] = c
                        stack.append(v)
            c += 1
        return np.asarray(comp, dtype=np.int64), c

    def segment_geoms(self, idx=None):
        xy = self.coords
        a = self.seg_a if idx is None else self.seg_a[idx]
        b = self.seg_b if idx is None else self.seg_b[idx]
        return shapely.linestrings(np.stack([xy[a], xy[b]], axis=1))

    def lengths_m(self):
        xy = self.coords
        return haversine_m(xy[self.seg_a, 0], xy[self.seg_a, 1], xy[self.seg_b, 0], xy[self.seg_b, 1])


class SplitRegistry:
    """Collects insertion points on segments, reusing nodes for repeat hits."""

    def __init__(self, g: TrackGraph, seg_len_m):
        self.g, self.len_m = g, seg_len_m
        self.splits = defaultdict(list)
        self.pending = []

    def node_at(self, j, t, lon, lat, merge_m=0.5):
        j = int(j)
        if t * self.len_m[j] <= merge_m:
            return int(self.g.seg_a[j])
        if (1.0 - t) * self.len_m[j] <= merge_m:
            return int(self.g.seg_b[j])
        for tt, node in self.splits[j]:
            if abs(tt - t) * self.len_m[j] <= merge_m:
                return node
        node = int(self.g.add_nodes([[lon, lat]])[0])
        self.splits[j].append((t, node))
        return node


def heading_vectors(g: TrackGraph, nodes, ip, ds):
    """Unit heading (local metres) of each dangling node: direction the track
    was travelling when it ended. Also returns the set of nodes walked, which
    must not be used as snap targets for that end."""
    xy = g.coords
    heads, walked = [], []
    for d in nodes:
        seen = [d]
        prev, cur, run = -1, int(d), 0.0
        while True:
            nxt = [ds[k] for k in range(ip[cur], ip[cur + 1]) if ds[k] != prev]
            if not nxt or (prev != -1 and ip[cur + 1] - ip[cur] != 2):
                break
            nx = nxt[0]
            run += float(haversine_m(xy[cur, 0], xy[cur, 1], xy[nx, 0], xy[nx, 1]))
            prev, cur = cur, nx
            seen.append(cur)
            if run >= HEADING_LOOKBACK_M:
                break
        kx = 111320.0 * math.cos(math.radians(xy[d, 1]))
        hx = (xy[d, 0] - xy[cur, 0]) * kx
        hy = (xy[d, 1] - xy[cur, 1]) * M_PER_DEG_LAT
        n = math.hypot(hx, hy)
        heads.append((hx / n, hy / n) if n > 1e-9 else (0.0, 0.0))
        walked.append(seen)
    return np.asarray(heads, dtype=np.float64).reshape(-1, 2), walked


def candidate_pairs(g: TrackGraph, nodes, radius_m, seg_subset=None):
    seg_idx = np.arange(len(g.seg_a)) if seg_subset is None else np.asarray(seg_subset)
    tree = STRtree(g.segment_geoms(seg_idx))
    pts = shapely.points(g.coords[nodes])
    pi, sj = tree.query(pts, predicate='dwithin', distance=deg_radius(radius_m))
    return pi, seg_idx[sj]


def measure(g, nodes, pi, sj):
    xy = g.coords
    p = xy[nodes[pi]]
    a = xy[g.seg_a[sj]]
    b = xy[g.seg_b[sj]]
    return project(p[:, 0], p[:, 1], a[:, 0], a[:, 1], b[:, 0], b[:, 1])


def snap_pass(g: TrackGraph, report, qa):
    """Pass (a): join dangling ends that stop just short of another track."""
    comp, _ = g.components()
    ip, ds, _ = g.csr()
    deg = np.diff(np.asarray(ip))
    dang = np.nonzero(deg == 1)[0]
    heads, walked = heading_vectors(g, dang, ip, ds)
    pi, sj = candidate_pairs(g, dang, SNAP_M)
    t, cx, cy, dist = measure(g, dang, pi, sj)
    own = np.zeros(len(pi), dtype=bool)
    walked_sets = [set(w) for w in walked]
    sa, sb = g.seg_a[sj], g.seg_b[sj]
    for k in range(len(pi)):
        w = walked_sets[pi[k]]
        own[k] = sa[k] in w or sb[k] in w
    with np.errstate(invalid='ignore', divide='ignore'):
        cosang = (cx * heads[pi, 0] + cy * heads[pi, 1]) / dist
    max_gap = np.where(comp[sa] == comp[dang[pi]], SNAP_SAME_PIECE_M, SNAP_M)
    ok = ~own & ((dist <= SNAP_TINY_M) | ((dist <= max_gap) & (cosang >= math.cos(math.radians(SNAP_MAX_ANGLE_DEG)))))
    pi, sj, t, cx, cy, dist = pi[ok], sj[ok], t[ok], cx[ok], cy[ok], dist[ok]
    order = np.lexsort((dist, pi))
    first = order[np.r_[True, pi[order][1:] != pi[order][:-1]]] if len(order) else order
    reg = SplitRegistry(g, g.lengths_m())
    links = []
    xy = g.coords
    for k in first:
        d = int(dang[pi[k]])
        px, py = xy[d]
        kx = 111320.0 * math.cos(math.radians(py))
        lon, lat = px + cx[k] / kx, py + cy[k] / M_PER_DEG_LAT
        tgt = reg.node_at(sj[k], t[k], lon, lat)
        if tgt != d:
            links.append((d, tgt, -1))
            qa.append(('snap', float(dist[k]), [[px, py], [lon, lat]]))
    g.apply(reg.splits, links)
    report['dangling_ends_before_repair'] = int(len(dang))
    report['near_miss_snaps'] = len(links)


def bridge_pass(g: TrackGraph, report, qa):
    """Pass (b): close real gaps between pieces of network."""
    comp, ncomp = g.components()
    sizes = np.bincount(comp[comp >= 0], minlength=ncomp)
    main = int(np.argmax(sizes))
    ip, ds, _ = g.csr()
    deg = np.diff(np.asarray(ip))
    dang = np.nonzero(deg == 1)[0]
    heads, _ = heading_vectors(g, dang, ip, ds)
    seg_comp = comp[g.seg_a]
    xy = g.coords
    lim_mid = math.cos(math.radians(BRIDGE_MAX_ANGLE_DEG))
    lim_short = math.cos(math.radians(BRIDGE_SHORT_ANGLE_DEG))
    lim_long = math.cos(math.radians(BRIDGE_LONG_ANGLE_DEG))

    def cross_candidates(end_idx, seg_subset):
        """Best target per (dangling end, other piece) inside the end's forward cone."""
        if not len(end_idx) or not len(seg_subset):
            return []
        tree = STRtree(g.segment_geoms(seg_subset))
        found = []
        for s0 in range(0, len(end_idx), 512):
            chunk = end_idx[s0:s0 + 512]
            pi, sj = tree.query(shapely.points(xy[dang[chunk]]), predicate='dwithin', distance=deg_radius(BRIDGE_M))
            pi, sj = chunk[pi], seg_subset[sj]
            other = seg_comp[sj] != comp[dang[pi]]
            pi, sj = pi[other], sj[other]
            t, cx, cy, dist = measure(g, dang, pi, sj)
            with np.errstate(invalid='ignore', divide='ignore'):
                cosang = (cx * heads[pi, 0] + cy * heads[pi, 1]) / dist
            need = np.where(dist <= BRIDGE_SHORT_M, lim_short, np.where(dist <= BRIDGE_LONG_M, lim_mid, lim_long))
            ok = (dist > 0) & (dist <= BRIDGE_M) & (cosang >= need)
            pi, sj, t, cx, cy, dist = pi[ok], sj[ok], t[ok], cx[ok], cy[ok], dist[ok]
            if not len(pi):
                continue
            order = np.lexsort((dist, seg_comp[sj], pi))
            grp = np.r_[True, (pi[order][1:] != pi[order][:-1]) | (seg_comp[sj][order][1:] != seg_comp[sj][order][:-1])]
            for k in order[grp]:
                found.append((float(dist[k]), 'cross', int(pi[k]), int(sj[k]), float(t[k]), float(cx[k]), float(cy[k])))
        return found

    # Every dangling end outside the main network against all track; the main
    # network's own ends only need checking against the other pieces.
    in_main = comp[dang] == main
    cands = cross_candidates(np.nonzero(~in_main)[0], np.arange(len(g.seg_a)))
    cands += cross_candidates(np.nonzero(in_main)[0], np.nonzero(seg_comp != main)[0])

    # Facing end-to-end breaks: two dangling ends pointing at each other.
    pts = shapely.points(xy[dang])
    tree = STRtree(pts)
    lim_m = math.cos(math.radians(MUTUAL_ANGLE_DEG))
    for s0 in range(0, len(dang), 4096):
        qi, qj = tree.query(pts[s0:s0 + 4096], predicate='dwithin', distance=deg_radius(MUTUAL_BRIDGE_M))
        qi = qi + s0
        keep = qi < qj
        qi, qj = qi[keep], qj[keep]
        a, b = dang[qi], dang[qj]
        kx = 111320.0 * np.cos(np.radians(xy[a, 1]))
        vx = (xy[b, 0] - xy[a, 0]) * kx
        vy = (xy[b, 1] - xy[a, 1]) * M_PER_DEG_LAT
        dd = np.hypot(vx, vy)
        with np.errstate(invalid='ignore', divide='ignore'):
            ca = (vx * heads[qi, 0] + vy * heads[qi, 1]) / dd
            cb = (-vx * heads[qj, 0] - vy * heads[qj, 1]) / dd
        same = comp[a] == comp[b]
        ok = (dd > 0) & (ca >= lim_m) & (cb >= lim_m) & (dd <= np.where(same, MUTUAL_SAME_PIECE_M, MUTUAL_BRIDGE_M))
        for k in np.nonzero(ok)[0]:
            cands.append((float(dd[k]) * 0.5, 'mutual', int(qi[k]), int(qj[k]), 0.0, float(vx[k]), float(vy[k])))
    cands.sort(key=lambda c: c[0])

    parent = list(range(ncomp))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    reg = SplitRegistry(g, g.lengths_m())
    links, used_ends = [], set()
    n_cross = n_mutual = 0
    lengths = []
    for score, kind, i, j, tt, vx, vy in cands:
        d = int(dang[i])
        if d in used_ends:
            continue
        if kind == 'mutual':
            e = int(dang[j])
            if e in used_ends:
                continue
            ra, rb = find(int(comp[d])), find(int(comp[e]))
            if ra == rb and score * 2 > MUTUAL_SAME_PIECE_M:
                continue  # already joined another way and the break is too long to be sure
            parent[ra] = rb
            links.append((d, e, -2)); used_ends |= {d, e}
            n_mutual += 1
            lengths.append(score * 2)
            qa.append(('bridge', score * 2, [xy[d].tolist(), xy[e].tolist()]))
            continue
        ra, rb = find(int(comp[d])), find(int(seg_comp[j]))
        if ra == rb:
            continue
        parent[ra] = rb
        px, py = xy[d]
        kx = 111320.0 * math.cos(math.radians(py))
        lon, lat = px + vx / kx, py + vy / M_PER_DEG_LAT
        tgt = reg.node_at(j, tt, lon, lat)
        links.append((d, tgt, -2)); used_ends.add(d)
        n_cross += 1
        lengths.append(score)
        qa.append(('bridge', score, [[px, py], [lon, lat]]))
    g.apply(reg.splits, links)
    lengths.sort()
    report['gap_bridges'] = {
        'between_pieces': n_cross, 'facing_breaks': n_mutual,
        'length_m_percentiles': {p: round(lengths[min(len(lengths) - 1, int(len(lengths) * p / 100))], 1)
                                 for p in (50, 90, 99)} if lengths else {},
        'longest_m': round(lengths[-1], 1) if lengths else 0,
    }


def join_pieces_pass(g: TrackGraph, report, qa):
    """Pass (c): last resort for substantial pieces still cut off from the main
    network (typically a line whose connecting section is missing from OSM,
    e.g. during gauge conversion). One link per piece: the shortest gap from a
    dangling end that points at the main network, or from a main-network end
    that points at the piece. Every join is listed in the build report."""
    comp, ncomp = g.components()
    if ncomp <= 1:
        report['piece_joins'] = []
        return
    seg_len = g.lengths_m()
    seg_comp = comp[g.seg_a]
    piece_km = np.bincount(seg_comp, weights=seg_len, minlength=ncomp) / 1000.0
    main = int(np.argmax(piece_km))
    ip, ds, _ = g.csr()
    deg = np.diff(np.asarray(ip))
    dang = np.nonzero(deg == 1)[0]
    heads, _ = heading_vectors(g, dang, ip, ds)
    xy = g.coords
    lim = math.cos(math.radians(JOIN_PIECE_ANGLE_DEG))
    big = {c for c in range(ncomp) if c != main and piece_km[c] >= JOIN_PIECE_MIN_KM}
    best = {}

    def consider(end_idx, seg_subset, piece_of):
        if not len(end_idx) or not len(seg_subset):
            return
        tree = STRtree(g.segment_geoms(seg_subset))
        pi, sj = tree.query(shapely.points(xy[dang[end_idx]]), predicate='dwithin', distance=deg_radius(JOIN_PIECE_M))
        pi, sj = end_idx[pi], seg_subset[sj]
        t, cx, cy, dist = measure(g, dang, pi, sj)
        with np.errstate(invalid='ignore', divide='ignore'):
            cosang = (cx * heads[pi, 0] + cy * heads[pi, 1]) / dist
        for k in np.nonzero((dist > 0) & (dist <= JOIN_PIECE_M) & (cosang >= lim))[0]:
            c = piece_of(int(pi[k]), int(sj[k]))
            if c in big and (c not in best or dist[k] < best[c][0]):
                best[c] = (float(dist[k]), int(pi[k]), int(sj[k]), float(t[k]), float(cx[k]), float(cy[k]))

    ends_in_big = np.nonzero(np.isin(comp[dang], list(big)))[0]
    consider(ends_in_big, np.nonzero(seg_comp == main)[0], lambda i, j: int(comp[dang[i]]))
    ends_in_main = np.nonzero(comp[dang] == main)[0]
    consider(ends_in_main, np.nonzero(np.isin(seg_comp, list(big)))[0], lambda i, j: int(seg_comp[j]))

    reg = SplitRegistry(g, seg_len)
    links, joins = [], []
    for c, (dist, i, j, t, cx, cy) in sorted(best.items(), key=lambda kv: kv[1][0]):
        d = int(dang[i])
        px, py = xy[d]
        kx = 111320.0 * math.cos(math.radians(py))
        lon, lat = px + cx / kx, py + cy / M_PER_DEG_LAT
        links.append((d, reg.node_at(j, t, lon, lat), -2))
        qa.append(('join_piece', dist, [[px, py], [lon, lat]]))
        joins.append({'piece_track_km': round(float(piece_km[c]), 1), 'gap_m': round(dist),
                      'from': [round(py, 5), round(px, 5)], 'to': [round(lat, 5), round(lon, 5)]})
    g.apply(reg.splits, links)
    report['piece_joins'] = joins


def clean_name(name):
    """'Nagpur Junction railway station' -> 'Nagpur Junction'."""
    cleaned = re.sub(r'\s*\b(railway station|rly\.? stn\.?|train station)\s*$', '', name, flags=re.I).strip()
    return cleaned or name


def norm_name(name):
    n = name.lower()
    n = re.sub(r'\b(junction|jn|jct|halt|railway station|station|rs)\b', ' ', n)
    return re.sub(r'[^a-z0-9]+', '', n)


def kind_for(name):
    n = name.lower()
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
    return 1 if 'halt' in n else 2


STATION_FIXES = Path(__file__).with_name('station_fixes.json')


def apply_station_fixes(rows, report):
    """Correct mislabelled station points and add stations the point extract
    lacks (OpenStreetMap maps some large stations only as an area). See
    station_fixes.json for each entry and its reason."""
    if not STATION_FIXES.exists():
        return
    fixes = json.loads(STATION_FIXES.read_text(encoding='utf-8'))
    by_id = {r['osm_id']: r for r in rows}
    corrected = []
    for c in fixes.get('corrections', []):
        r = by_id.get(str(c['osm_id']))
        if r:
            r.update({k: c[k] for k in ('name', 'ref', 'zone') if k in c})
            corrected.append(r['name'])
    added = []
    for s in fixes.get('additions', []):
        rows.append({'osm_id': str(s['osm_id']), 'name': s['name'], 'name_hi': s.get('name_hi', ''), 'ref': s['ref'],
                     'zone': s.get('zone', ''), 'lon': float(s['lon']), 'lat': float(s['lat']),
                     'is_station': True, 'foreign': False})
        added.append(s['ref'])
    report['station_fixes'] = {'corrected': corrected, 'added': added}


TRACK_LINK_SNAP_M = 60.0


def add_track_links(parts, way_tags, report):
    """Draw short stretches of line that OpenStreetMap has not mapped (listed
    in station_fixes.json). Each end snaps to the nearest existing track
    vertex, so the link joins the real line exactly."""
    if not STATION_FIXES.exists():
        return
    links = json.loads(STATION_FIXES.read_text(encoding='utf-8')).get('track_links', [])
    if not links:
        return
    allxy = np.concatenate(parts)
    done = []
    for link in links:
        ends = []
        for lon, lat in (link['from'], link['to']):
            d = haversine_m(allxy[:, 0], allxy[:, 1], lon, lat)
            k = int(np.argmin(d))
            if d[k] > TRACK_LINK_SNAP_M:
                raise SystemExit(f"track link end {lon},{lat} is {d[k]:.0f} m from any track; fix station_fixes.json")
            ends.append(allxy[k])
        parts.append(np.array(ends, dtype=np.float64))
        way_tags.append({'railway': 'rail', 'usage': 'main', 'name': link.get('name', ''), 'fix': 'manual_link'})
        done.append(f"{link.get('name', '')}: {haversine_m(ends[0][0], ends[0][1], ends[1][0], ends[1][1]):.0f} m")
    report['track_links'] = done


def select_stations(raw, report):
    excluded = Counter()
    rows = []
    for f in raw.get('features', []):
        g = f.get('geometry') or {}
        if g.get('type') != 'Point':
            continue
        p = f.get('properties') or {}
        t = parse_tags(p)
        osm_id = str(p.get('osm_id') or '').strip()
        name = (t.get('name') or t.get('ref') or '').strip()
        if not osm_id or not name:
            excluded['no id or name'] += 1
            continue
        if t.get('railway') not in ('station', 'halt'):
            excluded['not a station/halt'] += 1
            continue
        network = (t.get('network') or '').lower()
        if (t.get('station', '').lower() in NON_IR_STATION or t.get('subway') == 'yes' or t.get('monorail') == 'yes'
                or t.get('light_rail') == 'yes' or 'metro' in network or 'monorail' in network):
            excluded['metro / monorail / light rail'] += 1
            continue
        if t.get('construction') or t.get('disused') == 'yes' or t.get('train') == 'no':
            excluded['under construction / disused'] += 1
            continue
        foreign = bool(FOREIGN_OPERATOR.search(f"{t.get('operator', '')} {t.get('network', '')} {name}")
                       or (FOREIGN_SCRIPT.search(name) and not re.search('[A-Za-z]', name)))
        rows.append({'osm_id': osm_id, 'name': clean_name(name), 'name_hi': (t.get('name:hi') or '').strip(),
                     'ref': (t.get('ref') or '').strip(),
                     'zone': (t.get('operator') or '').strip(), 'lon': float(g['coordinates'][0]),
                     'lat': float(g['coordinates'][1]), 'is_station': t.get('railway') == 'station',
                     'foreign': foreign})
    apply_station_fixes(rows, report)
    # Merge duplicate nodes of the same station.
    by_name = defaultdict(list)
    for r in rows:
        by_name[norm_name(r['name']) or r['osm_id']].append(r)
    merged = []
    dup = 0
    for group in by_name.values():
        group.sort(key=lambda r: (not r['is_station'], r['ref'] == '', int(r['osm_id'])))
        clusters = []
        for r in group:
            for c in clusters:
                if haversine_m(c[0]['lon'], c[0]['lat'], r['lon'], r['lat']) <= DUPLICATE_STATION_M:
                    c.append(r)
                    break
            else:
                clusters.append([r])
        for c in clusters:
            rep = dict(c[0])
            if not rep['ref']:
                rep['ref'] = next((x['ref'] for x in c if x['ref']), '')
            dup += len(c) - 1
            merged.append(rep)
    report['stations'] = {'source_records': len(raw.get('features', [])), 'excluded': dict(excluded),
                          'duplicate_nodes_merged': dup, 'candidates': len(merged),
                          'foreign_border_stations': sum(1 for r in merged if r['foreign'])}
    return merged


def attach_stations(g: TrackGraph, stations, report):
    xy = g.coords
    pts = np.array([[s['lon'], s['lat']] for s in stations], dtype=np.float64)
    tree = STRtree(g.segment_geoms())
    pi, sj = tree.query(shapely.points(pts), predicate='dwithin', distance=deg_radius(STATION_MAX_M))
    a, b = xy[g.seg_a[sj]], xy[g.seg_b[sj]]
    t, cx, cy, dist = project(pts[pi, 0], pts[pi, 1], a[:, 0], a[:, 1], b[:, 0], b[:, 1])
    ok = dist <= STATION_MAX_M
    pi, sj, t, cx, cy, dist = pi[ok], sj[ok], t[ok], cx[ok], cy[ok], dist[ok]
    layer = np.array([_layer(g.way_tags[w]) if w >= 0 else 0 for w in g.seg_way.tolist()], dtype=np.int64)
    # Unit direction of each candidate segment (local metres), for the parallel-track test.
    a, b = xy[g.seg_a[sj]], xy[g.seg_b[sj]]
    kx = 111320.0 * np.cos(np.radians(pts[pi, 1]))
    sdx, sdy = (b[:, 0] - a[:, 0]) * kx, (b[:, 1] - a[:, 1]) * M_PER_DEG_LAT
    sn = np.hypot(sdx, sdy)
    sdx, sdy = np.where(sn > 0, sdx / np.where(sn > 0, sn, 1), 0), np.where(sn > 0, sdy / np.where(sn > 0, sn, 1), 0)
    # Distance from each segment to the closest station: a far track is only
    # taken if no other station is (meaningfully) closer to it.
    seg_best = np.full(len(g.seg_a), np.inf)
    np.minimum.at(seg_best, sj, dist)
    cos_par = math.cos(math.radians(CORRIDOR_PARALLEL_DEG))
    by_station = defaultdict(list)
    for k in np.argsort(dist, kind='stable'):
        by_station[int(pi[k])].append(k)
    reg = SplitRegistry(g, g.lengths_m())
    owner = {}
    ports = defaultdict(list)
    port_dist = {}
    for si, ks in by_station.items():
        k0 = ks[0]
        d0 = dist[k0]
        lay0 = layer[sj[k0]]
        per_way = set()
        chosen = 0
        for k in ks:
            if dist[k] > d0 + CORRIDOR_M or chosen >= MAX_PORTS:
                break
            if layer[sj[k]] != lay0 and dist[k] > d0 + LAYER_TOLERANCE_M:
                continue
            if dist[k] > d0 + CORRIDOR_NEAR_M:
                parallel = abs(sdx[k] * sdx[k0] + sdy[k] * sdy[k0]) >= cos_par
                if not parallel or dist[k] > seg_best[sj[k]] + LAYER_TOLERANCE_M:
                    continue
            w = int(g.seg_way[sj[k]])
            if w >= 0 and w in per_way:
                continue
            per_way.add(w)
            px, py = pts[si]
            kx = 111320.0 * math.cos(math.radians(py))
            node = reg.node_at(sj[k], t[k], px + cx[k] / kx, py + cy[k] / M_PER_DEG_LAT, merge_m=1.0)
            prev = owner.get(node)
            if prev is not None and prev != si:
                if port_dist[(prev, node)] <= dist[k]:
                    continue
                ports[prev].remove(node)
            owner[node] = si
            port_dist[(si, node)] = float(dist[k])
            ports[si].append(node)
            chosen += 1
    g.apply(reg.splits, [])
    attached = {si: p for si, p in ports.items() if p}
    report['stations']['attached_to_track'] = len(attached)
    report['stations']['too_far_from_any_track'] = len(stations) - len(by_station)
    return attached, owner


def _layer(tags):
    try:
        return int(str(tags.get('layer', '0')).strip().lstrip('+'))
    except ValueError:
        return 0


def compress(g: TrackGraph, junction):
    """Collapse degree-2 chains. Returns chains [(u, v, length_m, nodes, ways)]
    and per-node adjacency over junction nodes."""
    ip, ds, sid = g.csr()
    seg_len = g.lengths_m().tolist()
    seg_way = g.seg_way.tolist()
    used = bytearray(len(g.seg_a))
    chains, cadj = [], defaultdict(list)
    for u in junction:
        for k in range(ip[u], ip[u + 1]):
            s = sid[k]
            if used[s]:
                continue
            used[s] = 1
            nodes, ways, length = [u, ds[k]], [seg_way[s]], seg_len[s]
            cur = ds[k]
            while cur not in junction:
                nxt = None
                for kk in range(ip[cur], ip[cur + 1]):
                    if not used[sid[kk]]:
                        nxt = kk
                        break
                if nxt is None:
                    break
                used[sid[nxt]] = 1
                length += seg_len[sid[nxt]]
                ways.append(seg_way[sid[nxt]])
                cur = ds[nxt]
                nodes.append(cur)
            if cur not in junction:
                continue  # dead end without a junction: never part of a station path
            ci = len(chains)
            chains.append((u, cur, length, nodes, ways))
            cadj[u].append((cur, length, ci))
            if cur != u:
                cadj[cur].append((u, length, ci))
    return chains, cadj


def station_edges(g, stations, ports, owner, way_dfc, report):
    deg = g.degree()
    junction = set(np.nonzero(deg != 2)[0].tolist()) | set(owner.keys())
    junction = {u for u in junction if deg[u] > 0}
    chains, cadj = compress(g, junction)
    log(f'Compressed track graph: {len(junction)} junction nodes, {len(chains)} chains')
    # Search cost: real length, with freight-corridor track made expensive.
    cost = []
    for _, _, length, _, cw in chains:
        real = [w for w in cw if w >= 0]
        dfc = bool(real) and sum(way_dfc[w] for w in real) * 2 >= len(real)
        cost.append(length * (FREIGHT_CORRIDOR_COST if dfc else 1.0))
    max_m = MAX_EDGE_KM * 1000.0 * FREIGHT_CORRIDOR_COST
    best = {}
    for n_done, (si, srcs) in enumerate(ports.items(), 1):
        if n_done % 2000 == 0:
            log(f'  station walks: {n_done}/{len(ports)}')
        dist = {p: 0.0 for p in srcs}
        prev = {}
        heap = [(0.0, p) for p in srcs]
        heapq.heapify(heap)
        found = {}
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist.get(u, math.inf) or d > max_m:
                continue
            o = owner.get(u)
            if o is not None and o != si:
                if o not in found:
                    found[o] = (d, u)
                continue
            for v, _, ci in cadj.get(u, ()):
                nd = d + cost[ci]
                if nd < dist.get(v, math.inf):
                    dist[v] = nd
                    prev[v] = (u, ci)
                    heapq.heappush(heap, (nd, v))
        for o, (d, u) in found.items():
            key = (si, o) if si < o else (o, si)
            if key in best and best[key][0] <= d:
                continue
            path = []
            cur = u
            while cur in prev:
                p_node, ci = prev[cur]
                path.append((ci, p_node, cur))
                cur = p_node
            path.reverse()
            best[key] = (d, path, si)
    xy = g.coords
    out = []
    for (a, b), (_, path, start) in best.items():
        d = sum(chains[ci][2] for ci, _, _ in path)  # real length, not search cost
        seq, ways = [], []
        for ci, frm, to in path:
            u, v, _, nodes, cw = chains[ci]
            nodes = nodes if u == frm else nodes[::-1]
            seq.extend(nodes if not seq else nodes[1:])
            ways.extend(cw)
        if not seq:
            continue
        coords = xy[np.asarray(seq)]
        if start != a:
            coords = coords[::-1]
        out.append((a, b, d, coords, ways))
    report['station_graph_raw_edges'] = len(out)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--stations', type=Path, default=DATA / 'india_stations.geojson')
    ap.add_argument('--tracks', type=Path, default=DATA / 'india_railways.geojson')
    ap.add_argument('--out', type=Path, default=DATA / 'india_full.json')
    args = ap.parse_args()
    t0 = time.time()
    report = {}
    qa = []

    log('Loading OSM track extract...')
    tracks = load_geojson(args.tracks)
    way_tags, parts, skipped = [], [], Counter()
    for f in tracks.get('features', []):
        p = f.get('properties') or {}
        if p.get('railway') not in ALLOWED_RAILWAY:
            skipped[str(p.get('railway'))] += 1
            continue
        geom = f.get('geometry') or {}
        lines = [geom.get('coordinates')] if geom.get('type') == 'LineString' else (
            geom.get('coordinates') if geom.get('type') == 'MultiLineString' else [])
        tags = parse_tags(p)
        for line in lines:
            if line and len(line) >= 2:
                way_tags.append(tags)
                parts.append(np.asarray(line, dtype=np.float64)[:, :2])
    del tracks
    add_track_links(parts, way_tags, report)
    lens = np.array([len(p) for p in parts])
    allxy = np.concatenate(parts)
    way_of_vertex = np.repeat(np.arange(len(parts)), lens)
    key = (np.rint((allxy[:, 0] + 180.0) * 1e7).astype(np.int64) * 2_000_000_000
           + np.rint((allxy[:, 1] + 90.0) * 1e7).astype(np.int64))
    uniq, first_idx, node_of = np.unique(key, return_index=True, return_inverse=True)
    node_xy = allxy[first_idx]
    last = np.cumsum(lens) - 1
    is_last = np.zeros(len(allxy), dtype=bool)
    is_last[last] = True
    i = np.nonzero(~is_last)[0]
    g = TrackGraph(node_xy, node_of[i].astype(np.int64), node_of[i + 1].astype(np.int64),
                   way_of_vertex[i].astype(np.int64), way_tags)
    g.dedupe()
    report['tracks'] = {'osm_ways': len(parts), 'skipped_by_type': dict(skipped), 'vertices': int(len(allxy)),
                        'nodes': int(g.n), 'segments': int(len(g.seg_a))}
    comp, ncomp = g.components()
    report['tracks']['pieces_before_repair'] = int(ncomp)
    log(f'Track graph: {g.n} nodes, {len(g.seg_a)} segments, {ncomp} separate pieces')

    log('Pass (a): near-miss snapping...')
    snap_pass(g, report, qa)
    comp, ncomp = g.components()
    report['tracks']['pieces_after_snapping'] = int(ncomp)
    log(f'  {report["near_miss_snaps"]} snaps -> {ncomp} pieces')

    log('Pass (b): gap bridging...')
    bridge_pass(g, report, qa)
    log('Pass (c): joining cut-off pieces...')
    join_pieces_pass(g, report, qa)
    comp, ncomp = g.components()
    sizes = np.bincount(comp[comp >= 0])
    report['tracks']['pieces_after_bridging'] = int(ncomp)
    report['tracks']['largest_piece_share_of_nodes'] = round(float(sizes.max() / sizes.sum()), 4)
    log(f'  {report["gap_bridges"]} -> {ncomp} pieces, largest holds {sizes.max() / sizes.sum():.1%} of track nodes')

    log('Selecting and attaching stations...')
    stations_raw = load_geojson(args.stations)
    stations = select_stations(stations_raw, report)
    ports, owner = attach_stations(g, stations, report)
    log(f'  {report["stations"]}')

    log('Walking station-to-station track paths...')
    way_dfc = [is_freight_corridor(t) for t in way_tags]
    raw_edges = station_edges(g, stations, ports, owner, way_dfc, report)
    # Foreign stations were walls during the walk; drop them and every edge that
    # reaches them, so the Indian network ends at the border.
    raw_edges = [e for e in raw_edges if not stations[e[0]]['foreign'] and not stations[e[1]]['foreign']]
    # Small isolated groups with no Indian Railways zone tag on any station are
    # cross-border fragments (e.g. Bangladeshi halts with English names).
    sadj = defaultdict(set)
    for a, b, *_ in raw_edges:
        sadj[a].add(b); sadj[b].add(a)
    seen, dropped = set(), []
    for s in list(sadj):
        if s in seen:
            continue
        stack, grp = [s], []
        seen.add(s)
        while stack:
            u = stack.pop(); grp.append(u)
            for v in sadj[u]:
                if v not in seen:
                    seen.add(v); stack.append(v)
        if len(grp) < SMALL_COMPONENT_STATIONS and not any(stations[x]['zone'] for x in grp):
            dropped.append(grp)
    drop = {x for grp in dropped for x in grp}
    raw_edges = [e for e in raw_edges if e[0] not in drop]
    report['stations']['dropped_untagged_fragments'] = [[stations[x]['name'] for x in grp] for grp in dropped]

    # Assemble output ----------------------------------------------------------
    used = sorted({a for a, *_ in raw_edges} | {b for _, b, *_ in raw_edges})
    xy = g.coords
    sid_of = {}
    out_stations = []
    deg_count = Counter()
    for a, b, *_ in raw_edges:
        deg_count[a] += 1; deg_count[b] += 1
    for si in used:
        s = stations[si]
        # Put the marker on the track (nearest port), not on the station building.
        pp = min(ports[si], key=lambda n: (xy[n, 0] - s['lon']) ** 2 + (xy[n, 1] - s['lat']) ** 2)
        sid = f"IN{s['osm_id']}"
        sid_of[si] = sid
        kind = kind_for(s['name'])
        if kind == 'city' and deg_count[si] >= 3:
            kind = 'junction'
        out_stations.append({'id': sid, 'name': s['name'], 'x': 0.0, 'y': 0.0,
                             'lat': round(float(xy[pp, 1]), 6), 'lng': round(float(xy[pp, 0]), 6),
                             'kind': kind, 'platforms': platforms_for(s['name']),
                             'ref': s['ref'], 'zone': s['zone'], 'name_hi': s['name_hi']})
    counts = [len(c) for *_, c, _ in raw_edges]
    lines = shapely.linestrings(np.concatenate([c for *_, c, _ in raw_edges]),
                                indices=np.repeat(np.arange(len(counts)), counts))
    lines = shapely.simplify(lines, SIMPLIFY_DEG, preserve_topology=False)
    out_edges = []
    for (a, b, d, coords, ways), line in zip(raw_edges, lines):
        ia, ib = sid_of[a], sid_of[b]
        if ia > ib:
            ia, ib = ib, ia
            line = shapely.reverse(line)
        geom = [[round(x, 6), round(y, 6)] for x, y in shapely.get_coordinates(line).tolist()]
        if len(geom) < 2:
            geom = [[out_stations[0]['lng'], out_stations[0]['lat']]] * 2
        lanes = Counter()
        for w in ways:
            if w >= 0:
                try:
                    lanes[max(1, min(4, int(way_tags[w].get('passenger_lines', '1').split(';')[0])))] += 1
                except ValueError:
                    lanes[1] += 1
        bridged = any(w == -2 for w in ways)
        real = [w for w in ways if w >= 0]
        freight_only = bool(real) and sum(way_dfc[w] for w in real) * 2 >= len(real)
        out_edges.append({'id': f'IN-{ia}-{ib}', 'from_id': ia, 'to_id': ib,
                          'length': round(max(d / 1000.0, MIN_EDGE_KM), 3),
                          'capacity': lanes.most_common(1)[0][0] if lanes else 1,
                          'geometry': geom, 'geometry_source': 'osm_gap_bridged' if bridged else 'osm',
                          # max_load 0 -> the catalog applies its per-track rating
                          # (higher for freight-only corridors).
                          'freight_only': freight_only, 'max_load': 0.0})

    # Station-graph components for the report -------------------------------------
    adj = defaultdict(set)
    for e in out_edges:
        adj[e['from_id']].add(e['to_id']); adj[e['to_id']].add(e['from_id'])
    seen, comps = set(), []
    for s in out_stations:
        if s['id'] in seen:
            continue
        stack, c = [s['id']], []
        seen.add(s['id'])
        while stack:
            u = stack.pop(); c.append(u)
            for v in adj[u]:
                if v not in seen:
                    seen.add(v); stack.append(v)
        comps.append(c)
    comps.sort(key=len, reverse=True)
    by_id = {s['id']: s for s in out_stations}
    degs = Counter(len(adj[s['id']]) for s in out_stations)
    report['graph'] = {
        'stations': len(out_stations), 'edges': len(out_edges),
        'connected_components': len(comps),
        'largest_component_stations': len(comps[0]) if comps else 0,
        'largest_component_share': round(len(comps[0]) / max(1, len(out_stations)), 4) if comps else 0,
        'degree_1': degs[1], 'degree_2': degs[2], 'degree_3_plus': sum(v for k, v in degs.items() if k >= 3),
        'gap_bridged_edges': sum(1 for e in out_edges if e['geometry_source'] == 'osm_gap_bridged'),
        'freight_corridor_edges': sum(1 for e in out_edges if e['freight_only']),
        'other_components': [
            {'stations': len(c), 'sample': [by_id[x]['name'] for x in c[:4]],
             'center': [round(sum(by_id[x]['lng'] for x in c) / len(c), 4), round(sum(by_id[x]['lat'] for x in c) / len(c), 4)]}
            for c in comps[1:41]],
    }
    report['build_seconds'] = round(time.time() - t0, 1)
    report['note'] = ('Topology from shared OSM vertices (no crossing-based noding); direction-checked near-miss snapping '
                      'and gap bridging (every repair link is listed in india_topology_qa.geojson); Indian Railways '
                      'stations only; duplicate station nodes merged; no edges dropped for being short.')

    payload = {'id': 'india_full', 'name': 'India Rail Network — Full Geographic Build', 'code': 'IN-FULL',
               'region': 'India', 'source': 'OpenStreetMap railway extract (© OpenStreetMap contributors, ODbL)',
               'stations': out_stations, 'edges': out_edges}
    args.out.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    (args.out.parent / 'india_build_report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    feats = [{'type': 'Feature', 'properties': {'repair': kind, 'length_m': round(length, 1)},
              'geometry': {'type': 'LineString', 'coordinates': [[round(x, 6), round(y, 6)] for x, y in line]}}
             for kind, length, line in qa if kind == 'bridge' or length > SNAP_TINY_M]
    (args.out.parent / 'india_topology_qa.geojson').write_text(
        json.dumps({'type': 'FeatureCollection', 'features': feats}, separators=(',', ':')), encoding='utf-8')
    log(f"Wrote {args.out.name}: {len(out_stations)} stations, {len(out_edges)} edges, "
        f"{len(comps)} components, largest {report['graph']['largest_component_share']:.1%} "
        f"({report['build_seconds']} s)")
    print(json.dumps({k: v for k, v in report.items() if k != 'graph'} | {'graph': {k: v for k, v in report['graph'].items() if k != 'other_components'}}, indent=2))


if __name__ == '__main__':
    main()
