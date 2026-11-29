import { useEffect, useMemo, useRef, useState } from "react";
import { MapContainer, useMap, useMapEvents } from "./MapLibreCompat";
import { latLngPointsToBounds } from "../maplibre";
import { Search, X, Server } from "lucide-react";

// ---------------------------------------------------------------------------
// Small geometry helpers (deliberately duplicated from NetworkView rather than
// shared -- these operate on raw [lat,lng]-derived pixel points same as
// there, but this view's data shape (multiple zones combined) is different
// enough that sharing state would couple two things that should stay
// independent).
// ---------------------------------------------------------------------------
function segLen(p, q) { return Math.hypot(q.x - p.x, q.y - p.y); }
function pathLength(points) { let t = 0; for (let i = 1; i < points.length; i++) t += segLen(points[i - 1], points[i]); return t; }
function pointAtProgress(points, progress) {
  if (!points.length) return { x: 0, y: 0 };
  if (points.length === 1) return points[0];
  const total = pathLength(points);
  if (total <= 0) return points[0];
  const target = Math.max(0, Math.min(1, progress)) * total;
  let acc = 0;
  for (let i = 1; i < points.length; i++) {
    const l = segLen(points[i - 1], points[i]);
    if (acc + l >= target || i === points.length - 1) {
      const sp = l > 0 ? (target - acc) / l : 0;
      return { x: points[i - 1].x + (points[i].x - points[i - 1].x) * sp, y: points[i - 1].y + (points[i].y - points[i - 1].y) * sp };
    }
    acc += l;
  }
  return points[points.length - 1];
}
function pointsToStr(points) { return points.map((p) => `${p.x},${p.y}`).join(" "); }

function useLiveProjector() {
  const map = useMap();
  const [, bump] = useState(0);
  useMapEvents({ move() { bump((x) => x + 1); }, zoom() { bump((x) => x + 1); }, resize() { bump((x) => x + 1); } });
  return (lat, lng) => { const p = map.latLngToContainerPoint([lat, lng]); return { x: p.x, y: p.y }; };
}

function FitToAllZones({ zones }) {
  const map = useMap();
  const fitted = useRef(false);
  useEffect(() => {
    if (fitted.current || !zones.length) return;
    // Fit to the canonical physical network, not every raw station record.
    // This prevents disconnected source-only station records from pulling the
    // national viewport away from the actual railway network.
    const network = canonicalizeNationalNetwork(zones);
    const connected = new Set();
    network.edges.forEach((e) => { connected.add(e.from_id); connected.add(e.to_id); });
    const pts = network.stations
      .filter((s) => connected.has(s.id))
      .map((s) => [s.lat, s.lng]);
    if (pts.length) {
      { const bounds = latLngPointsToBounds(pts); if (bounds) map.fitBounds(bounds, { padding: [50, 50] }); }
      fitted.current = true;
    }
  }, [zones, map]);
  return null;
}

function IndiaZoomControls({ zones }) {
  const map = useMap();
  const [, bump] = useState(0);
  useMapEvents({ zoomend() { bump((x) => x + 1); } });
  return (
    <div className="map-zoom-controls geo-zoom-controls">
      <button onClick={() => map.zoomIn()} aria-label="Zoom in">+</button>
      <span className="map-zoom-level">Z{map.getZoom()}</span>
      <button onClick={() => map.zoomOut()} aria-label="Zoom out">−</button>
      <button
        className="map-zoom-fit"
        onClick={() => {
          const network = canonicalizeNationalNetwork(zones);
          const connected = new Set();
          network.edges.forEach((e) => { connected.add(e.from_id); connected.add(e.to_id); });
          const pts = network.stations.filter((s) => connected.has(s.id)).map((s) => [s.lat, s.lng]);
          if (pts.length) { const bounds = latLngPointsToBounds(pts); if (bounds) map.fitBounds(bounds, { padding: [50, 50] }); }
        }}
      >
        Fit
      </button>
    </div>
  );
}

// One zone's stations/tracks/trains, projected live onto the shared map.
// Build one physical national map from the zone feeds.
// A station is canonicalized by shared id first, then by near-identical
// coordinates. Zone membership becomes metadata instead of another visual copy.
function canonicalizeNationalNetwork(zones) {
  const stations = [];
  const byId = new Map();
  const grid = new Map();
  const CELL = 0.0012;

  const gridKey = (lat, lng) => `${Math.floor(lat / CELL)}:${Math.floor(lng / CELL)}`;
  const findExisting = (s) => {
    const rawId = s.id;
    if (rawId && byId.has(rawId)) return byId.get(rawId);
    const lat = Number(s.lat), lng = Number(s.lng);
    if (!Number.isFinite(lat) || !Number.isFinite(lng) || (!lat && !lng)) return null;
    const gy = Math.floor(lat / CELL), gx = Math.floor(lng / CELL);
    for (let dy = -1; dy <= 1; dy++) {
      for (let dx = -1; dx <= 1; dx++) {
        const bucket = grid.get(`${gy + dy}:${gx + dx}`);
        if (!bucket) continue;
        for (const candidate of bucket) {
          if (Math.abs(candidate.lat - lat) <= CELL && Math.abs(candidate.lng - lng) <= CELL) return candidate;
        }
      }
    }
    return null;
  };

  zones.forEach((zone) => {
    const local = new Map();
    zone.stations.forEach((s) => {
      if (!Number.isFinite(Number(s.lat)) || !Number.isFinite(Number(s.lng))) return;
      let c = findExisting(s);
      if (!c) {
        c = {
          id: `CAN-${stations.length + 1}`,
          sourceIds: new Set(),
          name: s.name,
          lat: Number(s.lat), lng: Number(s.lng),
          kind: s.kind, platforms: s.platforms,
          zoneIds: new Set(), zoneNames: new Set(),
        };
        stations.push(c);
        const key = gridKey(c.lat, c.lng);
        if (!grid.has(key)) grid.set(key, []);
        grid.get(key).push(c);
      }
      c.sourceIds.add(s.id);
      if (s.id) byId.set(s.id, c);
      c.zoneIds.add(zone.server_id);
      c.zoneNames.add(zone.server_name);
      if (!c.name && s.name) c.name = s.name;
      c.platforms = Math.max(c.platforms || 0, s.platforms || 0);
      local.set(s.id, c.id);
    });
    byId.set(`__local__${zone.server_id}`, local);
  });

  const bySource = new Map();
  zones.forEach((zone) => bySource.set(zone.server_id, byId.get(`__local__${zone.server_id}`)));

  const edges = [];
  const edgeKeys = new Map();
  zones.forEach((zone) => {
    const local = bySource.get(zone.server_id);
    if (!local) return;
    zone.edges.forEach((e) => {
      const a = local.get(e.from_id), b = local.get(e.to_id);
      if (!a || !b || a === b) return;
      const key = a < b ? `${a}|${b}` : `${b}|${a}`;
      let existing = edgeKeys.get(key);
      if (!existing) {
        existing = {
          ...e, id: `CAN-E-${edges.length + 1}`, from_id: a, to_id: b,
          zoneIds: new Set([zone.server_id]), zoneNames: new Set([zone.server_name]),
          sourceEdgeIds: new Set([e.id]),
        };
        edgeKeys.set(key, existing);
        edges.push(existing);
      } else {
        existing.zoneIds.add(zone.server_id);
        existing.zoneNames.add(zone.server_name);
        existing.sourceEdgeIds.add(e.id);
        existing.blocked = Boolean(existing.blocked || e.blocked);
        if ((!existing.geometry || existing.geometry.length < 2) && e.geometry?.length > 1) existing.geometry = e.geometry;
      }
    });
  });

  return { stations, edges, bySource };
}

function NationalCanvasLayer({ zones, onDrill }) {
  const map = useMap();
  const canvasRef = useRef(null);
  const topologyKey = useMemo(
    () => zones.map((z) => `${z.server_id}:${z.stations.length}:${z.edges.length}`).join('|'),
    [zones]
  );
  const network = useMemo(() => canonicalizeNationalNetwork(zones), [topologyKey]);
  const stationById = useMemo(() => new Map(network.stations.map((s) => [s.id, s])), [network]);
  const zonesRef = useRef(zones);
  zonesRef.current = zones;
  const raf = useRef(0);

  const draw = () => {
    const liveZones = zonesRef.current;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const size = map.getSize();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(1, Math.floor(size.x));
    const h = Math.max(1, Math.floor(size.y));
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      canvas.style.width = `${w}px`;
      canvas.style.height = `${h}px`;
    }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const zoom = map.getZoom();
    const bounds = map.getBounds();
    const margin = zoom < 7 ? 2 : 0.35;
    const south = bounds.getSouth() - margin, north = bounds.getNorth() + margin;
    const west = bounds.getWest() - margin, east = bounds.getEast() + margin;
    const stationPx = new Map();

    const inView = (lat, lng) => lat >= south && lat <= north && lng >= west && lng <= east;
    const project = (lat, lng) => {
      const p = map.latLngToContainerPoint([lat, lng]);
      return [p.x, p.y];
    };

    // Rail infrastructure: draw as a restrained background layer.  Canvas is
    // intentionally used here instead of thousands of SVG DOM nodes.
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    for (const e of network.edges) {
      const geo = e.geometry?.length > 1 ? e.geometry : null;
      const a = stationById.get(e.from_id);
      const b = stationById.get(e.to_id);
      if (!a || !b) continue;
      if (!inView(a.lat, a.lng) && !inView(b.lat, b.lng)) continue;
      ctx.beginPath();
      if (geo) {
        let started = false;
        for (const [lng, lat] of geo) {
          if (!inView(lat, lng)) continue;
          const [x, y] = project(lat, lng);
          if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
        }
        if (!started) continue;
      } else {
        const [x1, y1] = project(a.lat, a.lng), [x2, y2] = project(b.lat, b.lng);
        ctx.moveTo(x1, y1); ctx.lineTo(x2, y2);
      }
      ctx.strokeStyle = e.blocked ? '#ef6b68' : '#667986';
      ctx.globalAlpha = e.blocked ? 0.9 : (zoom <= 6 ? 0.46 : 0.65);
      ctx.lineWidth = e.blocked ? 2.2 : (zoom >= 8 ? 1.8 : 1.15);
      if (e.blocked) ctx.setLineDash([7, 5]); else ctx.setLineDash([]);
      ctx.stroke();
    }
    ctx.setLineDash([]);
    ctx.globalAlpha = 1;

    const degree = new Map();
    for (const e of network.edges) {
      degree.set(e.from_id, (degree.get(e.from_id) || 0) + 1);
      degree.set(e.to_id, (degree.get(e.to_id) || 0) + 1);
    }

    // Density-aware station rendering.  At national scale the map is a
    // traffic overview, not a station inventory: showing hundreds of equally
    // weighted circles destroys the geography.  Rank candidates by topology
    // importance and apply a screen-space collision guard.  More stations are
    // progressively revealed as the operator zooms in.
    const stationCandidates = [];
    for (const s of network.stations) {
      if (!inView(s.lat, s.lng)) continue;
      const d = degree.get(s.id) || 0;
      const important = s.kind === 'hub' || d >= 3;
      if (zoom <= 5 && !(s.kind === 'hub' || d >= 5)) continue;
      if (zoom === 6 && !(s.kind === 'hub' || d >= 4)) continue;
      if (zoom === 7 && !important) continue;
      const [x, y] = project(s.lat, s.lng);
      stationCandidates.push({ s, d, important, x, y });
    }
    stationCandidates.sort((a, b) =>
      (Number(b.s.kind === 'hub') - Number(a.s.kind === 'hub')) ||
      (b.d - a.d) || ((a.s.name || '').localeCompare(b.s.name || ''))
    );
    const maxNodes = zoom <= 5 ? 55 : zoom === 6 ? 110 : zoom === 7 ? 240 : Infinity;
    const minGap = zoom <= 5 ? 28 : zoom === 6 ? 20 : zoom === 7 ? 13 : 5;
    const accepted = [];
    for (const c of stationCandidates) {
      if (accepted.length >= maxNodes) break;
      if (accepted.some((p) => Math.hypot(p.x - c.x, p.y - c.y) < minGap)) continue;
      accepted.push(c);
      stationPx.set(c.s.id, [c.x, c.y]);
      const r = zoom <= 5 ? 2.7 : c.s.kind === 'hub' ? 4 : (zoom >= 9 ? 3 : 2.2);
      ctx.beginPath(); ctx.arc(c.x, c.y, r, 0, Math.PI * 2);
      ctx.fillStyle = '#0b141c'; ctx.fill();
      ctx.strokeStyle = c.important ? '#a9c7d6' : '#7893a2';
      ctx.lineWidth = c.important ? 1.25 : 0.9;
      ctx.stroke();
    }

    // Labels are deliberately sparse even when zoomed in: hubs and junctions
    // first, with a pixel-distance guard to prevent collisions.
    if (zoom >= 8) {
      ctx.font = '600 10px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'bottom';
      const labels = [];
      const labelCandidates = accepted
        .filter((c) => c.important || zoom >= 10)
        .sort((a, b) => b.d - a.d);
      for (const c of labelCandidates) {
        const p = [c.x, c.y];
        if (labels.some(([x, y]) => Math.hypot(x - p[0], y - p[1]) < 58)) continue;
        labels.push(p);
        ctx.fillStyle = '#d5e1e8';
        ctx.fillText(c.s.name || '', p[0], p[1] - 7);
        if (labels.length >= (zoom >= 10 ? 70 : 35)) break;
      }
    }

    // Live trains use their actual edge geometry; no artificial screen-space
    // displacement is introduced.  Only the small live set is painted.
    for (const zone of liveZones) {
      const local = network.bySource.get(zone.server_id);
      if (!local) continue;
      const stations = new Map(zone.stations.map((s) => [s.id, s]));
      const edges = new Map();
      zone.edges.forEach((e) => { edges.set(`${e.from_id}|${e.to_id}`, e); edges.set(`${e.to_id}|${e.from_id}`, e); });
      for (const t of zone.trains || []) {
        if (!t.started || t.status === 'available') continue;
        const fromId = t.route?.[t.route_idx], toId = t.route?.[t.route_idx + 1];
        const a = stations.get(fromId);
        if (!a) continue;
        let p;
        if (!toId) p = project(Number(a.lat), Number(a.lng));
        else {
          const b = stations.get(toId);
          if (!b) continue;
          const e = edges.get(`${fromId}|${toId}`);
          if (e?.geometry?.length > 1) {
            const pts = e.geometry;
            const target = Math.max(0, Math.min(1, Number(t.progress) || 0));
            let total = 0;
            for (let i = 1; i < pts.length; i++) total += Math.hypot(pts[i][0] - pts[i-1][0], pts[i][1] - pts[i-1][1]);
            let acc = 0; let q = pts[0];
            const wanted = total * target;
            for (let i = 1; i < pts.length; i++) {
              const len = Math.hypot(pts[i][0] - pts[i-1][0], pts[i][1] - pts[i-1][1]);
              if (acc + len >= wanted) {
                const f = len ? (wanted - acc) / len : 0;
                q = [pts[i-1][0] + (pts[i][0] - pts[i-1][0]) * f, pts[i-1][1] + (pts[i][1] - pts[i-1][1]) * f];
                break;
              }
              acc += len;
            }
            p = project(q[1], q[0]);
          } else {
            const f = Math.max(0, Math.min(1, Number(t.progress) || 0));
            p = project(Number(a.lat) + (Number(b.lat) - Number(a.lat)) * f, Number(a.lng) + (Number(b.lng) - Number(a.lng)) * f);
          }
        }
        if (p[0] < -8 || p[0] > w + 8 || p[1] < -8 || p[1] > h + 8) continue;
        ctx.beginPath(); ctx.arc(p[0], p[1], zoom >= 8 ? 4.2 : (zoom <= 5 ? 2 : 2.6), 0, Math.PI * 2);
        ctx.fillStyle = t.type === 'freight' ? '#e9b85b' : t.type === 'emergency' ? '#a58bf0' : '#57c98b';
        ctx.fill(); ctx.strokeStyle = '#05090d'; ctx.lineWidth = 1.1; ctx.stroke();
      }
    }
  };

  useEffect(() => {
    let disposed = false;
    let lastDraw = 0;
    const schedule = () => {
      if (disposed) return;
      cancelAnimationFrame(raf.current);
      raf.current = requestAnimationFrame((ts) => {
        // During rapid wheel zooming, cap redraws to roughly 30 fps. This
        // prevents a large national canvas from monopolising the compositor.
        if (ts - lastDraw < 32) {
          raf.current = requestAnimationFrame(() => schedule());
          return;
        }
        lastDraw = ts;
        try { draw(); } catch (err) { console.warn('Map redraw recovered:', err); }
      });
    };
    schedule();
    const events = ['move', 'zoom', 'resize', 'moveend', 'zoomend'];
    events.forEach((ev) => map.on(ev, schedule));

    const canvas = canvasRef.current;
    const onContextLost = (e) => {
      e.preventDefault();
      cancelAnimationFrame(raf.current);
    };
    const onContextRestored = () => schedule();
    canvas?.addEventListener('webglcontextlost', onContextLost);
    canvas?.addEventListener('webglcontextrestored', onContextRestored);
    return () => {
      disposed = true;
      events.forEach((ev) => map.off(ev, schedule));
      cancelAnimationFrame(raf.current);
      canvas?.removeEventListener('webglcontextlost', onContextLost);
      canvas?.removeEventListener('webglcontextrestored', onContextRestored);
    };
  }, [map, network]);

  useEffect(() => {
    const onClick = (evt) => {
      const click = evt?.lngLat ? [evt.lngLat.lat, evt.lngLat.lng] : evt?.latlng;
      if (!click) return;
      const p = map.latLngToContainerPoint(click);
      let best = null, bestDist = 12;
      for (const z of zonesRef.current) {
        for (const st of z.stations) {
          if (!Number.isFinite(Number(st.lat)) || !Number.isFinite(Number(st.lng))) continue;
          const q = map.latLngToContainerPoint([st.lat, st.lng]);
          const d = Math.hypot(q.x - p.x, q.y - p.y);
          if (d < bestDist) { best = z; bestDist = d; }
        }
      }
      if (best) onDrill(best.server_id);
    };
    map.on('click', onClick);
    return () => map.off('click', onClick);
  }, [map, onDrill]);

  return <canvas ref={canvasRef} className="geo-overlay-canvas" aria-label="Live India rail network map" />;
}

function IndiaOverlay({ zones, onDrill }) {
  return <NationalCanvasLayer zones={zones} onDrill={onDrill} />;
}

function SearchControl({ zones, onDrill }) {
  const map = useMap();
  const [query, setQuery] = useState("");

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    const out = [];
    const seenStations = new Set();
    zones.forEach((network) => {
      network.stations.forEach((s) => {
        if (!s.name.toLowerCase().includes(q)) return;
        const key = s.id || `${Number(s.lat).toFixed(4)}|${Number(s.lng).toFixed(4)}`;
        if (seenStations.has(key)) return;
        seenStations.add(key);
        out.push({ kind: "station", label: s.name, sub: "INDIA MAIN NETWORK", zone: network, station: s });
      });
    });
    return out.slice(0, 8);
  }, [query, zones]);

  const pick = (r) => {
    setQuery("");
    // Don't flyTo on this (national landing) map before drilling in -- the
    // dashboard view we're about to switch to flies to these exact
    // coordinates itself via mapFocus. Starting an 800ms animation here and
    // then almost immediately unmounting this map (drilling in resolves in
    // well under 800ms) tears down this map's WebGL context mid-animation,
    // which can leave the incoming dashboard map's context stuck and the
    // screen solid black. Just hand off the coordinates and let the
    // dashboard map do the one-and-only flyTo.
    onDrill(r.zone.server_id, { lat: Number(r.station.lat), lng: Number(r.station.lng) });
  };

  return (
    <div className="india-search-control" onMouseDown={(e) => e.stopPropagation()} onClick={(e) => e.stopPropagation()}>
      <div className="india-search-box">
        <Search size={14} />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search a station (e.g. Lucknow, Chennai, Delhi)"
        />
        {query && <button onClick={() => setQuery("")} aria-label="Clear search"><X size={13} /></button>}
      </div>
      {results.length > 0 && (
        <div className="india-search-results">
          {results.map((r, i) => (
            <button key={i} className="india-search-result" onClick={() => pick(r)}>
              <span className={`india-search-kind ${r.kind}`}>STN</span>
              <span className="india-search-label">{r.label}</span>
              <span className="india-search-sub">{r.sub}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function IndiaMap({ zones, connected, onDrillIntoZone, onOpenServerSelector }) {
  const hasZones = zones && zones.length > 0;
  return (
    <div className="card network-card india-map-card">
      <div className="panel-head network-head">
        <div>
          <div className="section-kicker">NATIONAL NETWORK OVERVIEW</div>
          <h3>India — Live Rail Network</h3>
        </div>
        <div className="india-map-header-actions">
          <div className="legend-inline">
            <span><i className={`lamp ${connected ? "green" : "red"}`}></i> {connected ? "LIVE FEED" : "CONNECTING"}</span>
            <span>MAIN NETWORK ONLINE</span>
          </div>
          <button
            className="map-server-selector"
            onClick={onOpenServerSelector}
            title="Select India Main Network or one of the two demo servers"
          >
            <Server size={14} />
            <span>SERVER SELECTOR</span>
            <b>3</b>
          </button>
        </div>
      </div>
      <div className="map-hint">National traffic view · incidents and train states are highlighted; select a corridor to open its live control panel.</div>
      <div className="map-stage geo-map-wrap india-map-wrap">
        {!hasZones ? (
          <div className="india-map-loading">Loading national network…</div>
        ) : (
          <MapContainer
            center={[22.9, 78.9]}
            zoom={5}
            className="geo-map-container"
          >
            <FitToAllZones zones={zones} />
            <IndiaZoomControls zones={zones} />
            <IndiaOverlay zones={zones} onDrill={onDrillIntoZone} />
            <SearchControl zones={zones} onDrill={onDrillIntoZone} />
          </MapContainer>
        )}
      </div>
      <div className="network-footer">
        <span>UNIFIED MAIN NETWORK</span>
        <span>SELECT A STATION TO OPEN CONTROL</span>
      </div>
    </div>
  );
}
