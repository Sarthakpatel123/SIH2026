import { useEffect, useMemo, useRef, useState } from "react";
import { MapContainer, TileLayer, useMap, useMapEvents } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { Search, X, Radio } from "lucide-react";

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
      map.fitBounds(pts, { padding: [50, 50] });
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
          if (pts.length) map.fitBounds(pts, { padding: [50, 50] });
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
  const bySource = new Map();
  const findExisting = (s) => {
    if (s.id) {
      const byId = stations.find((x) => x.sourceIds.has(s.id));
      if (byId) return byId;
    }
    const lat = Number(s.lat), lng = Number(s.lng);
    if (!Number.isFinite(lat) || !Number.isFinite(lng) || (!lat && !lng)) return null;
    return stations.find((x) =>
      Math.abs(x.lat - lat) <= 0.0012 && Math.abs(x.lng - lng) <= 0.0012
    ) || null;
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
      }
      c.sourceIds.add(s.id);
      c.zoneIds.add(zone.server_id);
      c.zoneNames.add(zone.server_name);
      // Prefer a non-empty operational name and the largest platform count.
      if (!c.name && s.name) c.name = s.name;
      c.platforms = Math.max(c.platforms || 0, s.platforms || 0);
      local.set(s.id, c.id);
    });
    bySource.set(zone.server_id, local);
  });

  const edges = [];
  const edgeKeys = new Map();
  zones.forEach((zone) => {
    const local = bySource.get(zone.server_id);
    if (!local) return;
    zone.edges.forEach((e) => {
      const a = local.get(e.from_id), b = local.get(e.to_id);
      if (!a || !b || a === b) return;
      const key = a < b ? `${a}|${b}` : `${b}|${a}`;
      // Only merge duplicate zone edges when they represent the same physical
      // station pair. Parallel physical tracks can remain separate when their
      // endpoint pair is intentionally repeated by the source data.
      let existing = edgeKeys.get(key);
      if (!existing) {
        existing = {
          ...e, id: `CAN-E-${edges.length + 1}`,
          from_id: a, to_id: b,
          zoneIds: new Set([zone.server_id]),
          zoneNames: new Set([zone.server_name]),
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

function NationalLayer({ zones, onDrill }) {
  const project = useLiveProjector();
  const map = useMap();
  const zoom = map.getZoom();
  const network = useMemo(() => canonicalizeNationalNetwork(zones), [zones]);

  // Only render stations that are actually connected to at least one
  // canonical physical rail edge. Source zone feeds can contain station
  // records for assets whose corresponding track geometry is absent from the
  // map dataset; drawing those as live rail nodes creates the apparent
  // "floating/orphan station" problem. Keep the records in zone metadata,
  // but do not visualize them as railway infrastructure.
  const connectedStationIds = useMemo(() => {
    const ids = new Set();
    network.edges.forEach((e) => {
      ids.add(e.from_id);
      ids.add(e.to_id);
    });
    return ids;
  }, [network.edges]);
  const visibleStations = useMemo(
    () => network.stations.filter((s) => connectedStationIds.has(s.id)),
    [network.stations, connectedStationIds]
  );

  const stationById = {};
  visibleStations.forEach((s) => { stationById[s.id] = { ...s, ...project(s.lat, s.lng) }; });

  const edgeGeom = {};
  network.edges.forEach((e) => {
    const a = stationById[e.from_id], b = stationById[e.to_id];
    if (!a || !b) return;
    edgeGeom[e.id] = e.geometry?.length > 1
      ? e.geometry.map(([lng, lat]) => project(lat, lng))
      : [{ x: a.x, y: a.y }, { x: b.x, y: b.y }];
  });

  // Trains remain zone-owned simulation objects. They are projected against
  // canonical station coordinates, so a shared station is still one visual node.
  const trains = [];
  zones.forEach((zone) => {
    const local = network.bySource.get(zone.server_id);
    if (!local) return;
    const localStation = new Map(zone.stations.map((s) => [s.id, s]));
    const localEdges = new Map();
    zone.edges.forEach((e) => localEdges.set(`${e.from_id}|${e.to_id}`, e));
    zone.edges.forEach((e) => localEdges.set(`${e.to_id}|${e.from_id}`, e));
    zone.trains.filter((t) => t.started && t.status !== 'available').forEach((t) => {
      const frm = t.route[t.route_idx], to = t.route[t.route_idx + 1];
      const aLocal = localStation.get(frm);
      if (!aLocal || !Number.isFinite(Number(aLocal.lat))) return;
      const a = stationById[local.get(frm)];
      if (!a) return;
      if (!to || ['arrived','available'].includes(t.status)) {
        trains.push({ t, zone, p: { x: a.x, y: a.y } }); return;
      }
      const bId = local.get(to), b = stationById[bId];
      if (!b) return;
      const e = localEdges.get(`${frm}|${to}`);
      let p = { x: a.x + (b.x - a.x) * t.progress, y: a.y + (b.y - a.y) * t.progress };
      if (e?.geometry?.length > 1) {
        const pts = e.geometry.map(([lng, lat]) => project(lat, lng));
        p = pointAtProgress(pts, t.progress);
      }
      trains.push({ t, zone, p });
    });
  });

  const showStationLabels = zoom >= 8;
  return (
    <g className="india-national-layer" style={{ pointerEvents: 'auto' }}>
      {network.edges.map((e) => {
        const points = edgeGeom[e.id]; if (!points) return null;
        const primaryZone = zones.find((z) => e.zoneIds.has(z.server_id));
        return <polyline key={e.id} points={pointsToStr(points)} fill="none"
          stroke={e.blocked ? '#ef6b68' : '#718695'}
          strokeWidth={zoom >= 8 ? 2.1 : 1.35}
          strokeDasharray={e.blocked ? '8 4' : '0'} opacity={e.blocked ? .95 : .72}
          onClick={() => primaryZone && onDrill(primaryZone.server_id)} />;
      })}
      {zoom >= 6 && visibleStations.map((s) => {
        const p = stationById[s.id]; if (!p) return null;
        const primaryZone = zones.find((z) => s.zoneIds.has(z.server_id));
        return <g key={s.id} onClick={() => primaryZone && onDrill(primaryZone.server_id)} style={{cursor:'pointer'}}>
          <circle cx={p.x} cy={p.y} r={zoom >= 9 ? 3.5 : 2} fill="#0c1822" stroke="#9eb3c0" strokeWidth="1.25" />
          {showStationLabels && <text x={p.x} y={p.y - 8} textAnchor="middle" className="station-name india-station-name">{s.name}</text>}
        </g>;
      })}
      {trains.map(({ t, p, zone }) => <circle key={`${zone.server_id}-${t.id}`} cx={p.x} cy={p.y}
        r={zoom >= 8 ? 4 : 2.5} fill={t.type === 'freight' ? '#e9b85b' : t.type === 'emergency' ? '#a58bf0' : '#57c98b'}
        stroke="#05090d" strokeWidth="1" />)}
    </g>
  );
}

function IndiaOverlay({ zones, onDrill }) {
  return <svg className="geo-overlay-svg" width="100%" height="100%">
    <rect width="100%" height="100%" fill="transparent" />
    <NationalLayer zones={zones} onDrill={onDrill} />
  </svg>;
}

function SearchControl({ zones, onDrill }) {
  const map = useMap();
  const [query, setQuery] = useState("");

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    const out = [];
    const seenStations = new Set();
    zones.forEach((zone) => {
      if (zone.server_name.toLowerCase().includes(q) || (zone.server_region || "").toLowerCase().includes(q)) {
        out.push({ kind: "zone", label: zone.server_name, sub: zone.server_region, zone });
      }
      zone.stations.forEach((s) => {
        if (!s.name.toLowerCase().includes(q)) return;
        const key = s.id || `${Number(s.lat).toFixed(4)}|${Number(s.lng).toFixed(4)}`;
        if (seenStations.has(key)) return;
        seenStations.add(key);
        out.push({ kind: "station", label: s.name, sub: zone.server_name, zone, station: s });
      });
    });
    return out.slice(0, 8);
  }, [query, zones]);

  const pick = (r) => {
    setQuery("");
    if (r.kind === "station" && (r.station.lat || r.station.lng)) {
      map.flyTo([r.station.lat, r.station.lng], 13, { duration: 0.8 });
    }
    onDrill(r.zone.server_id);
  };

  return (
    <div className="india-search-control">
      <div className="india-search-box">
        <Search size={14} />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search a station or zone (e.g. Kurla, Chennai, Delhi Ring)"
        />
        {query && <button onClick={() => setQuery("")} aria-label="Clear search"><X size={13} /></button>}
      </div>
      {results.length > 0 && (
        <div className="india-search-results">
          {results.map((r, i) => (
            <button key={i} className="india-search-result" onClick={() => pick(r)}>
              <span className={`india-search-kind ${r.kind}`}>{r.kind === "zone" ? "ZONE" : "STN"}</span>
              <span className="india-search-label">{r.label}</span>
              <span className="india-search-sub">{r.sub}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function IndiaMap({ zones, connected, onDrillIntoZone, onOpenArcade }) {
  const hasZones = zones && zones.length > 0;
  return (
    <div className="card network-card india-map-card">
      <div className="panel-head network-head">
        <div>
          <div className="section-kicker">NATIONAL NETWORK OVERVIEW</div>
          <h3>India — Live Rail Network</h3>
        </div>
        <div className="legend-inline">
          <span><i className={`lamp ${connected ? "green" : "red"}`}></i> {connected ? "LIVE FEED" : "CONNECTING"}</span>
          <span>{zones.length} ZONE{zones.length === 1 ? "" : "S"} ONLINE</span>
          <button className="arcade-link" onClick={onOpenArcade}><Radio size={12} /> DEMO SECTORS</button>
        </div>
      </div>
      <div className="map-hint">National traffic view · incidents and train states are highlighted; select a corridor to open its live control panel.</div>
      <div className="map-stage geo-map-wrap india-map-wrap">
        {!hasZones ? (
          <div className="india-map-loading">Loading national network…</div>
        ) : (
          <MapContainer center={[22.9, 78.9]} zoom={5} scrollWheelZoom={true} className="geo-leaflet-container">
            <TileLayer
              attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>'
              url="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
              subdomains="abcd"
              maxZoom={20}
            />
            <FitToAllZones zones={zones} />
            <IndiaZoomControls zones={zones} />
            <IndiaOverlay zones={zones} onDrill={onDrillIntoZone} />
            <SearchControl zones={zones} onDrill={onDrillIntoZone} />
          </MapContainer>
        )}
      </div>
      <div className="network-footer">
        <span>OPERATIONAL SECTORS: {zones.length || 0}</span>
        <span>SELECT A CORRIDOR TO OPEN CONTROL</span>
      </div>
    </div>
  );
}
