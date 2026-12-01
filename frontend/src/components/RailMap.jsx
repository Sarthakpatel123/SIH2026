import { useEffect, useRef } from "react";
import maplibregl from "maplibre-gl";
import { buildMapStyle } from "../lib/mapStyle";
import { PALETTE } from "../lib/palette";
import {
  trainCoords, routeEdges, routeShape, routePoints, boundsOfEdges, edgeMidpoint, edgeName, trainTypeLabel, incidentLabel,
} from "../lib/network";
import { isInArea } from "../lib/zones";

// "zone=NCR" / "region=mumbai" -> { type, id }; "" -> null.
function parseArea(key) {
  if (!key) return null;
  const [type, id] = key.split("=");
  return { type, id };
}

const FONT_MEDIUM = ["Noto Sans Medium"];
const FONT_REGULAR = ["Noto Sans Regular"];
const EMPTY = { type: "FeatureCollection", features: [] };
const CLICKABLE = ["trains", "stations-4", "stations-3", "stations-2", "stations-1", "rail-hit"];
const TWEEN_MS = 520;

const prefersReducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

// Station-nameboard plate (yellow, black inset rule), stretchable so MapLibre
// can wrap it around label text with icon-text-fit.
function plateImage() {
  const r = 2, w = 40, h = 24;
  const canvas = document.createElement("canvas");
  canvas.width = w * r;
  canvas.height = h * r;
  const g = canvas.getContext("2d");
  g.scale(r, r);
  g.fillStyle = "#F7C600";
  g.fillRect(0, 0, w, h);
  g.strokeStyle = "#000000";
  g.lineWidth = 1.1;
  g.strokeRect(2, 2, w - 4, h - 4);
  return {
    image: g.getImageData(0, 0, w * r, h * r),
    options: { pixelRatio: r, stretchX: [[8 * r, 32 * r]], stretchY: [[8 * r, 16 * r]], content: [6 * r, 4 * r, 34 * r, 20 * r] },
  };
}

// Chevron pointing along a line, for the direction a failed line leads:
// white on a red outline, so it reads on top of the red dashes.
function chevronImage(color, halo) {
  const r = 2, w = 12, h = 12;
  const canvas = document.createElement("canvas");
  canvas.width = w * r;
  canvas.height = h * r;
  const g = canvas.getContext("2d");
  g.scale(r, r);
  g.lineCap = "round";
  g.lineJoin = "round";
  const path = () => { g.beginPath(); g.moveTo(4, 2.5); g.lineTo(8, 6); g.lineTo(4, 9.5); };
  g.strokeStyle = halo;
  g.lineWidth = 4.6;
  path();
  g.stroke();
  g.strokeStyle = color;
  g.lineWidth = 2;
  path();
  g.stroke();
  return { image: g.getImageData(0, 0, w * r, h * r), options: { pixelRatio: r } };
}

// Sections with one line out of use. Each geometry is turned to run towards
// the station the failed line leads to; with left-hand running that line is
// then always on the left, so one offset and one chevron direction fit all.
function onelineData(topo, live) {
  const features = [];
  for (const el of live?.edges_live || []) {
    if (!el.closed_toward || el.blocked) continue;
    const i = topo.edgeIndex.get(el.id);
    const edge = topo.edgeById.get(el.id);
    if (i === undefined || !edge) continue;
    const line = topo.lines[i];
    features.push({
      type: "Feature",
      properties: { id: el.id },
      geometry: { type: "LineString", coordinates: el.closed_toward === edge.from_id ? [...line].reverse() : line },
    });
  }
  return { type: "FeatureCollection", features };
}

// The sections of a disruption area, drawn as a band under the rails.
function areaData(topo, areaId) {
  const a = areaId && topo?.areaById?.get(areaId);
  if (!a) return EMPTY;
  return {
    type: "FeatureCollection",
    features: a.edges.filter((id) => topo.edgeIndex.has(id)).map((id) => ({
      type: "Feature",
      properties: { id },
      geometry: { type: "LineString", coordinates: topo.lines[topo.edgeIndex.get(id)] },
    })),
  };
}

function tracksData(topo) {
  return {
    type: "FeatureCollection",
    features: topo.edges.map((e, i) => ({
      type: "Feature",
      id: i,
      properties: {
        id: e.id, fo: e.freight_only ? 1 : 0, br: e.geometry_source === "osm_gap_bridged" ? 1 : 0,
        z: topo.edgeZone[i] || "", g: topo.edgeRegion[i] || "",
      },
      geometry: { type: "LineString", coordinates: topo.lines[i] },
    })),
  };
}

function stationsData(topo) {
  return {
    type: "FeatureCollection",
    features: topo.stations.map((s, i) => ({
      type: "Feature",
      id: i,
      properties: { id: s.id, name: s.name, rank: topo.rank.get(s.id) || 1, z: s.zone || "", g: s.region || "" },
      geometry: { type: "Point", coordinates: topo.coords.get(s.id) },
    })),
  };
}

function width(base) {
  return ["interpolate", ["exponential", 1.6], ["zoom"], 4, base * 0.6, 8, base * 1.2, 12, base * 2.4, 16, base * 4];
}

function installLayers(map, theme) {
  if (map.getSource("tracks")) return;
  const p = PALETTE[theme] || PALETTE.light;
  if (!map.hasImage("plate")) {
    const { image, options } = plateImage();
    map.addImage("plate", image, options);
  }
  if (!map.hasImage("chevron")) {
    const { image, options } = chevronImage("#FFFFFF", p.blocked);
    map.addImage("chevron", image, options);
  }
  map.addSource("tracks", {
    type: "geojson",
    data: EMPTY,
    tolerance: 0.25,
    attribution: 'Rail network © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  });
  map.addSource("stations", { type: "geojson", data: EMPTY });
  map.addSource("trains", { type: "geojson", data: EMPTY });
  // The selected train's whole working: the track it runs over and its stops.
  map.addSource("route", { type: "geojson", data: EMPTY });
  map.addSource("route-stops", { type: "geojson", data: EMPTY });
  // Sections with one line out of use, and the disruption area being looked at.
  map.addSource("oneline", { type: "geojson", data: EMPTY });
  map.addSource("area", { type: "geojson", data: EMPTY });

  const round = { "line-cap": "round", "line-join": "round" };
  const stateOpacity = (key, on) => ["case", ["boolean", ["feature-state", key], false], on, 0];
  map.addLayer({ id: "rail-area", type: "line", source: "area", layout: round,
    paint: { "line-color": p.highlight, "line-width": width(9), "line-opacity": 0.5 } });
  map.addLayer({ id: "rail-highlight", type: "line", source: "tracks", layout: round,
    paint: { "line-color": p.highlight, "line-width": width(7), "line-opacity": stateOpacity("selected", 0.95) } });
  map.addLayer({ id: "rail", type: "line", source: "tracks", filter: ["==", ["get", "fo"], 0], layout: round,
    paint: { "line-color": p.rail, "line-width": width(1) } });
  map.addLayer({ id: "rail-freight", type: "line", source: "tracks", filter: ["==", ["get", "fo"], 1],
    paint: { "line-color": p.railFreight, "line-width": width(1.15), "line-dasharray": [2.2, 1.4] } });
  map.addLayer({ id: "rail-repaired", type: "line", source: "tracks", filter: ["==", ["get", "br"], 1],
    layout: { ...round, visibility: "none" }, paint: { "line-color": p.repaired, "line-width": width(2.6) } });
  map.addLayer({ id: "rail-occupied", type: "line", source: "tracks", layout: round,
    paint: { "line-color": p.railOccupied, "line-width": width(2), "line-opacity": stateOpacity("occupied", 1) } });
  // Selected train's route: what it has run is dashed and faint, what is
  // ahead is bold over a ground-coloured casing so it stands out from the rails.
  map.addLayer({ id: "route-done", type: "line", source: "route", filter: ["==", ["get", "part"], "done"], layout: round,
    paint: { "line-color": p.route, "line-width": width(2.4), "line-opacity": 0.55, "line-dasharray": [1.2, 1.6] } });
  map.addLayer({ id: "route-casing", type: "line", source: "route", filter: ["==", ["get", "part"], "ahead"], layout: round,
    paint: { "line-color": p.ground, "line-width": width(6), "line-opacity": 0.9 } });
  map.addLayer({ id: "route-ahead", type: "line", source: "route", filter: ["==", ["get", "part"], "ahead"], layout: round,
    paint: { "line-color": p.route, "line-width": width(3.4) } });
  map.addLayer({ id: "rail-restricted", type: "line", source: "tracks",
    paint: { "line-color": p.waiting, "line-width": width(3), "line-dasharray": [0.5, 0.8], "line-opacity": stateOpacity("restricted", 1) } });
  map.addLayer({ id: "rail-blocked", type: "line", source: "tracks",
    paint: { "line-color": p.blocked, "line-width": width(3.4), "line-dasharray": [1.1, 0.7], "line-opacity": stateOpacity("blocked", 1) } });
  // One line of a double line out of use: dashed red beside the track on the
  // failed line's side, with chevrons pointing the way that line leads.
  const side = ["interpolate", ["exponential", 1.6], ["zoom"], 4, -2.6, 8, -3.6, 12, -6.5, 16, -11];
  map.addLayer({ id: "rail-oneline", type: "line", source: "oneline",
    paint: { "line-color": p.blocked, "line-width": width(2.4), "line-dasharray": [1.1, 0.7], "line-offset": side } });
  map.addLayer({ id: "rail-oneline-dir", type: "symbol", source: "oneline", minzoom: 7.5,
    layout: {
      "symbol-placement": "line", "symbol-spacing": 64, "icon-image": "chevron", "icon-rotation-alignment": "map",
      "icon-allow-overlap": true, "icon-ignore-placement": true,
      "icon-size": ["interpolate", ["linear"], ["zoom"], 7.5, 0.8, 12, 1, 16, 1.4],
      "icon-offset": [0, -7.5],
    } });
  map.addLayer({ id: "rail-hit", type: "line", source: "tracks", paint: { "line-color": "#000", "line-width": 14, "line-opacity": 0 } });

  const radius = (low, high) => ["interpolate", ["linear"], ["zoom"], 4, low, 10, (low + high) / 2, 16, high];
  for (const [rank, minzoom] of [[1, 9], [2, 7.5], [3, 6], [4, 0]]) {
    const major = rank >= 3;
    map.addLayer({
      id: `stations-${rank}`, type: "circle", source: "stations", minzoom, filter: ["==", ["get", "rank"], rank],
      paint: {
        "circle-radius": rank === 4 ? radius(2.8, 7.5) : major ? radius(2.4, 6.5) : radius(1.8, 5),
        "circle-color": major ? p.majorFill : p.stationFill,
        "circle-stroke-color": major ? p.majorStroke : p.stationStroke,
        "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 4, 0.9, 12, 1.6],
      },
    });
  }
  map.addLayer({ id: "station-selected", type: "circle", source: "stations", filter: ["==", ["get", "id"], "__none__"],
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 8, 14, 15], "circle-color": "rgba(0,0,0,0)",
      "circle-stroke-color": p.highlight, "circle-stroke-width": 3.5 } });

  const plate = (size) => ({
    "text-field": ["get", "name"], "text-font": FONT_MEDIUM, "text-size": size, "text-transform": "uppercase",
    "text-letter-spacing": 0.03, "text-anchor": "left", "text-offset": [0.95, 0], "text-max-width": 14,
    "icon-image": "plate", "icon-text-fit": "both", "icon-text-fit-padding": [2, 5, 1, 5],
    "text-padding": 6, "symbol-sort-key": ["-", 10, ["get", "rank"]],
  });
  const plain = (size) => ({
    "text-field": ["get", "name"], "text-font": FONT_REGULAR, "text-size": size, "text-anchor": "left",
    "text-offset": [0.8, 0], "text-max-width": 10, "text-padding": 3,
  });
  // MapLibre places symbols from the top layer down, so the most important
  // labels go on top: principal stations win any collision.
  const halo = { "text-color": p.label, "text-halo-color": p.labelHalo, "text-halo-width": 1.5 };
  map.addLayer({ id: "labels-1", type: "symbol", source: "stations", minzoom: 11, filter: ["==", ["get", "rank"], 1],
    layout: plain(11), paint: halo });
  map.addLayer({ id: "labels-2", type: "symbol", source: "stations", minzoom: 9, filter: ["==", ["get", "rank"], 2],
    layout: plain(11.5), paint: halo });
  map.addLayer({ id: "labels-3", type: "symbol", source: "stations", minzoom: 7.3, filter: ["==", ["get", "rank"], 3],
    layout: plate(10.5), paint: { "text-color": "#000000" } });
  map.addLayer({ id: "labels-4", type: "symbol", source: "stations", minzoom: 4.4, filter: ["==", ["get", "rank"], 4],
    layout: plate(["interpolate", ["linear"], ["zoom"], 4.4, 9.5, 10, 12.5]), paint: { "text-color": "#000000" } });

  // Stops on the selected train's route; its two ends are larger and solid.
  const ends = (end, stop) => ["case", ["get", "end"], end, stop];
  map.addLayer({
    id: "route-stops", type: "circle", source: "route-stops",
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, ends(5, 2.8), 10, ends(8, 5), 15, ends(10, 7)],
      "circle-color": ends(p.route, p.stationFill),
      "circle-stroke-color": ends(p.stationFill, p.route),
      "circle-stroke-width": ends(2, 2),
      "circle-opacity": ["case", ["get", "passed"], 0.55, 1],
      "circle-stroke-opacity": ["case", ["get", "passed"], 0.55, 1],
    },
  });
  const stopLabel = (size) => ({ "text-field": ["get", "name"], "text-font": FONT_MEDIUM, "text-size": size,
    "text-anchor": "left", "text-offset": [0.9, 0], "text-max-width": 12, "text-padding": 3 });
  map.addLayer({ id: "route-stop-labels", type: "symbol", source: "route-stops", minzoom: 6.5,
    filter: ["!", ["get", "end"]], layout: stopLabel(11.5), paint: halo });
  map.addLayer({ id: "route-end-labels", type: "symbol", source: "route-stops", filter: ["get", "end"],
    layout: { ...stopLabel(13), "text-allow-overlap": true }, paint: { ...halo, "text-halo-width": 2 } });

  map.addLayer({
    id: "trains", type: "circle", source: "trains",
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, ["case", ["get", "sel"], 6.5, 3.6], 10,
        ["case", ["get", "sel"], 9.5, 6], 15, ["case", ["get", "sel"], 13, 9]],
      "circle-color": ["match", ["get", "type"], "freight", p.freight, "emergency", p.emergency, p.passenger],
      "circle-stroke-color": ["match", ["get", "status"], "waiting", p.waiting, "held", p.blocked, p.trainStroke],
      "circle-stroke-width": ["match", ["get", "status"], ["waiting", "held"], 2.6, 1.6],
    },
  });
  const trainLabel = { "text-field": ["get", "label"], "text-font": FONT_MEDIUM, "text-size": 11.5, "text-anchor": "top",
    "text-offset": [0, 0.9], "text-padding": 2 };
  map.addLayer({ id: "train-labels", type: "symbol", source: "trains", minzoom: 8.5, filter: ["!", ["get", "sel"]],
    layout: trainLabel, paint: halo });
  map.addLayer({ id: "train-label-selected", type: "symbol", source: "trains", filter: ["get", "sel"],
    layout: { ...trainLabel, "text-size": 13, "text-allow-overlap": true }, paint: { ...halo, "text-halo-width": 2 } });
}

/** Map data for a selected train's whole working: [track lines, stops]. */
function routeData(train, topo) {
  if (!train || !(train.route || []).length) return [EMPTY, EMPTY];
  const shape = routeShape(train, topo);
  const lines = {
    type: "FeatureCollection",
    features: ["done", "ahead"].filter((part) => shape[part].length).map((part) => ({
      type: "Feature",
      properties: { part },
      geometry: { type: "MultiLineString", coordinates: shape[part] },
    })),
  };
  const stops = {
    type: "FeatureCollection",
    features: routePoints(train, topo).filter((p) => p.stop && topo.coords.get(p.id)).map((p) => ({
      type: "Feature",
      properties: { name: topo.stationById.get(p.id)?.name || p.id, end: p.end, passed: p.passed },
      geometry: { type: "Point", coordinates: topo.coords.get(p.id) },
    })),
  };
  return [lines, stops];
}

function shortLabel(t) {
  const sid = t.service_id || t.id;
  const m = /^(\d{5})\b/.exec(sid);
  return m ? m[1] : sid;
}

export default function RailMap({ topo, live, selection, onSelect, theme, showRepairs, focus, area }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const ready = useRef(false);
  const props = useRef({});
  props.current = { topo, live, selection, onSelect, theme, showRepairs, area: parseArea(area) };
  const st = useRef({
    edgeStates: new Map(), routeEdges: new Set(), selectedEdge: null, incidents: new Map(), onelineKey: null, areaId: null,
    from: new Map(), to: new Map(), info: new Map(), shown: new Map(), t0: 0, raf: 0, fittedFor: null, theme,
  });

  // ---- sync helpers (read the latest props through the ref) -------------------
  const syncTopology = () => {
    const map = mapRef.current;
    const { topo: t } = props.current;
    if (!map || !ready.current || !t) return;
    map.getSource("tracks").setData(tracksData(t));
    map.getSource("stations").setData(stationsData(t));
    st.current.edgeStates = new Map();
    st.current.routeEdges = new Set();
    st.current.selectedEdge = null;
    // Another network has other areas: drop a band that belongs to the last one.
    if (st.current.areaId && !t.areaById?.has(st.current.areaId)) st.current.areaId = null;
    map.getSource("area")?.setData(areaData(t, st.current.areaId));
    if (st.current.fittedFor !== t.serverId && t.bounds) {
      map.fitBounds(t.bounds, { padding: 48, duration: 0 });
      st.current.fittedFor = t.serverId;
    }
  };

  const syncEdges = () => {
    const map = mapRef.current;
    const { topo: t, live: l } = props.current;
    if (!map || !ready.current || !t) return;
    const next = new Map();
    for (const el of l?.edges_live || []) {
      const i = t.edgeIndex.get(el.id);
      if (i !== undefined) next.set(i, { blocked: !!el.blocked, restricted: !el.blocked && el.caution > 0, occupied: (el.occupied_by || []).length > 0 });
    }
    for (const i of st.current.edgeStates.keys()) {
      if (!next.has(i)) map.setFeatureState({ source: "tracks", id: i }, { blocked: false, restricted: false, occupied: false });
    }
    for (const [i, s] of next) map.setFeatureState({ source: "tracks", id: i }, s);
    st.current.edgeStates = next;

    // Failed single lines, redrawn only when the set changes.
    const onelineKey = (l?.edges_live || []).filter((el) => el.closed_toward && !el.blocked)
      .map((el) => `${el.id}>${el.closed_toward}`).join("|");
    if (onelineKey !== st.current.onelineKey) {
      map.getSource("oneline")?.setData(onelineData(t, l));
      st.current.onelineKey = onelineKey;
    }

    // Incident markers at the middle of each closed or restricted section;
    // where a section has more than one, the most serious shows.
    const weight = (d) => (d.incident_type === "speed_restriction" ? 0 : d.toward ? 1 : 2);
    const active = new Map();
    for (const d of l?.disasters || []) {
      const edge = t.edgeById.get(d.edge_id);
      if (!d.active || !edge) continue;
      const had = active.get(edge.id);
      if (!had || weight(d) > weight(had.d)) active.set(edge.id, { edge, d });
    }
    for (const [id, marker] of st.current.incidents) {
      if (!active.has(id)) { marker.remove(); st.current.incidents.delete(id); }
    }
    for (const [id, { edge, d }] of active) {
      let marker = st.current.incidents.get(id);
      if (!marker) {
        const mid = edgeMidpoint(edge, t);
        if (!mid) continue;
        const el = document.createElement("div");
        el.className = "incident-marker";
        marker = new maplibregl.Marker({ element: el }).setLngLat(mid).addTo(map);
        st.current.incidents.set(id, marker);
      }
      // MapLibre keeps its own classes on the element, so toggle ours.
      const el = marker.getElement();
      el.classList.toggle("is-caution", d.incident_type === "speed_restriction");
      el.classList.toggle("is-oneline", d.incident_type !== "speed_restriction" && !!d.toward);
      const title = `${incidentLabel(d, t)}: ${edgeName(t, edge)}`;
      if (el.title !== title) el.title = title;
    }
  };

  // The disruption area being looked at, as a band under its sections.
  const drawArea = () => {
    const map = mapRef.current;
    if (!map || !ready.current) return;
    map.getSource("area")?.setData(areaData(props.current.topo, st.current.areaId));
  };

  const syncSelection = () => {
    const map = mapRef.current;
    const { topo: t, live: l, selection: sel } = props.current;
    if (!map || !ready.current || !t) return;
    if (st.current.selectedEdge !== null) {
      map.setFeatureState({ source: "tracks", id: st.current.selectedEdge }, { selected: false });
      st.current.selectedEdge = null;
    }
    if (sel?.type === "edge") {
      const i = t.edgeIndex.get(sel.id);
      if (i !== undefined) {
        map.setFeatureState({ source: "tracks", id: i }, { selected: true });
        st.current.selectedEdge = i;
      }
    }
    map.setFilter("station-selected", ["==", ["get", "id"], sel?.type === "station" ? sel.id : "__none__"]);
    const train = sel?.type === "train" ? (l?.trains || []).find((x) => x.id === sel.id) : null;
    const [lines, stops] = routeData(train, t);
    map.getSource("route")?.setData(lines);
    map.getSource("route-stops")?.setData(stops);
  };

  const drawTrains = (now) => {
    const map = mapRef.current;
    const s = st.current;
    const k = prefersReducedMotion() ? 1 : Math.min(1, (now - s.t0) / TWEEN_MS);
    const selId = props.current.selection?.type === "train" ? props.current.selection.id : null;
    const features = [];
    const shown = new Map();
    for (const [id, to] of s.to) {
      const from = s.from.get(id) || to;
      const pos = [from[0] + (to[0] - from[0]) * k, from[1] + (to[1] - from[1]) * k];
      shown.set(id, pos);
      const info = s.info.get(id);
      features.push({
        type: "Feature",
        properties: { id, type: info.type, status: info.status, label: info.label, sel: id === selId, in: info.inArea },
        geometry: { type: "Point", coordinates: pos },
      });
    }
    s.shown = shown;
    map?.getSource("trains")?.setData({ type: "FeatureCollection", features });
    s.raf = k < 1 ? requestAnimationFrame(drawTrains) : 0;
  };

  const syncTrains = () => {
    const { topo: t, live: l, area: ar } = props.current;
    if (!mapRef.current || !ready.current || !t) return;
    const s = st.current;
    const from = new Map();
    const to = new Map();
    const info = new Map();
    for (const tr of l?.trains || []) {
      if (!tr.started || tr.status === "available") continue;
      const pos = trainCoords(tr, t);
      if (!pos) continue;
      const prev = s.shown.get(tr.id);
      // Snap instead of gliding across the map after a reroute or reset.
      const near = prev && Math.abs(prev[0] - pos[0]) + Math.abs(prev[1] - pos[1]) < 0.6;
      from.set(tr.id, near ? prev : pos);
      to.set(tr.id, pos);
      info.set(tr.id, { type: tr.type, status: tr.status, label: shortLabel(tr), inArea: !ar || isInArea(tr, t, ar) });
    }
    s.from = from;
    s.to = to;
    s.info = info;
    s.t0 = performance.now();
    if (!s.raf) s.raf = requestAnimationFrame(drawTrains);
  };

  const applyRepairs = () => {
    const map = mapRef.current;
    if (map && ready.current && map.getLayer("rail-repaired")) {
      map.setLayoutProperty("rail-repaired", "visibility", props.current.showRepairs ? "visible" : "none");
    }
  };

  // With a zone or region open, everything outside it fades back: its lines,
  // stations, labels and trains. Blocked, occupied and routed sections keep
  // full strength.
  const applyArea = () => {
    const map = mapRef.current;
    if (!map || !ready.current || !map.getLayer("trains")) return;
    const a = props.current.area;
    const key = a?.type === "region" ? "g" : "z";
    const inside = (on, off) => (a ? ["case", ["==", ["get", key], a.id], on, off] : on);
    const trainInside = (on, off) => (a ? ["case", ["get", "in"], on, off] : on);
    for (const id of ["rail", "rail-freight"]) map.setPaintProperty(id, "line-opacity", inside(1, 0.2));
    for (const r of [1, 2, 3, 4]) {
      map.setPaintProperty(`stations-${r}`, "circle-opacity", inside(1, 0.22));
      map.setPaintProperty(`stations-${r}`, "circle-stroke-opacity", inside(1, 0.22));
      const byRank = ["==", ["get", "rank"], r];
      map.setFilter(`labels-${r}`, a ? ["all", byRank, ["==", ["get", key], a.id]] : byRank);
    }
    map.setPaintProperty("trains", "circle-opacity", trainInside(1, 0.3));
    map.setPaintProperty("trains", "circle-stroke-opacity", trainInside(1, 0.3));
    map.setPaintProperty("train-labels", "text-opacity", trainInside(1, 0));
  };

  const applyFocus = (f) => {
    const map = mapRef.current;
    const { topo: t, live: l } = props.current;
    if (!map || !f || !t) return;
    st.current.userMoved = true;
    const duration = prefersReducedMotion() ? 0 : 900;
    // Any other focus clears a disruption area's band; { id: null } just clears it.
    const areaId = f.type === "disruption" && f.id && t.areaById?.has(f.id) ? f.id : null;
    if (areaId !== st.current.areaId) {
      st.current.areaId = areaId;
      drawArea();
    }
    if (f.type === "disruption") {
      const a = areaId && t.areaById.get(areaId);
      const b = a && boundsOfEdges(a.edges.map((id) => t.edgeById.get(id)).filter(Boolean), t);
      if (b) map.fitBounds(b, { padding: 90, maxZoom: 12, duration });
    } else if (f.type === "station") {
      const c = t.coords.get(f.id);
      if (c) map.flyTo({ center: c, zoom: Math.max(map.getZoom(), 10.5), duration });
    } else if (f.type === "edge") {
      const e = t.edgeById.get(f.id);
      const b = e && boundsOfEdges([e], t);
      if (b) map.fitBounds(b, { padding: 140, maxZoom: 12.5, duration });
    } else if (f.type === "train") {
      // Frame the whole working, start to finish, clear of the search box.
      const tr = (l?.trains || []).find((x) => x.id === f.id);
      const b = tr && boundsOfEdges(routeEdges(tr, t), t);
      if (b) map.fitBounds(b, { padding: { top: 96, bottom: 56, left: 56, right: 56 }, maxZoom: 11, duration });
      else if (tr && trainCoords(tr, t)) map.flyTo({ center: trainCoords(tr, t), zoom: Math.max(map.getZoom(), 9), duration });
    } else if (f.type === "zone" || f.type === "region") {
      const a = t.area(f);
      if (a?.bounds) map.fitBounds(a.bounds, { padding: 56, duration });
    } else if (f.type === "network" && t.bounds) {
      map.fitBounds(t.bounds, { padding: 48, duration });
    }
  };

  const restore = () => {
    syncTopology();
    st.current.onelineKey = null; // the style was rebuilt, so redraw the failed lines
    syncEdges();
    drawArea();
    syncSelection();
    syncTrains();
    applyRepairs();
    applyArea();
    if (st.current.pendingFocus && props.current.topo) {
      applyFocus(st.current.pendingFocus);
      st.current.pendingFocus = null;
    }
  };

  // ---- create the map once ------------------------------------------------------
  useEffect(() => {
    let disposed = false;
    let map;
    let hoverFrame = 0;
    const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: "map-tip", offset: 10 });

    const featureAt = (point) => {
      const layers = CLICKABLE.filter((id) => map.getLayer(id));
      const box = [[point.x - 5, point.y - 5], [point.x + 5, point.y + 5]];
      const feats = map.queryRenderedFeatures(box, { layers });
      return feats.find((f) => f.layer.id === "trains")
        || feats.find((f) => f.layer.id.startsWith("stations-"))
        || feats.find((f) => f.layer.id === "rail-hit")
        || null;
    };

    const describe = (f) => {
      const { topo: t, live: l } = props.current;
      if (!t) return "";
      if (f.layer.id === "trains") {
        const tr = (l?.trains || []).find((x) => x.id === f.properties.id);
        return tr ? `${tr.service_id || tr.id} (${trainTypeLabel(tr.type).toLowerCase()})` : f.properties.id;
      }
      if (f.layer.id.startsWith("stations-")) {
        const s = t.stationById.get(f.properties.id);
        return s ? (s.ref ? `${s.name} (${s.ref})` : s.name) : "";
      }
      return edgeName(t, t.edgeById.get(f.properties.id));
    };

    buildMapStyle(props.current.theme).then((style) => {
      if (disposed) return;
      map = new maplibregl.Map({
        container: containerRef.current,
        style,
        center: [80.5, 22.6],
        zoom: 4.2,
        minZoom: 2.5,
        maxZoom: 16.5,
        dragRotate: false,
        pitchWithRotate: false,
        touchPitch: false,
        attributionControl: { compact: true },
      });
      map.touchZoomRotate.disableRotation();
      map.keyboard.disableRotation();
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
      map.addControl(new maplibregl.ScaleControl({ unit: "metric", maxWidth: 110 }), "bottom-right");
      mapRef.current = map;

      map.on("style.load", () => {
        installLayers(map, st.current.theme);
        ready.current = true;
        restore();
      });

      map.on("click", (e) => {
        const f = featureAt(e.point);
        const select = props.current.onSelect;
        if (!f) return select(null);
        if (f.layer.id === "trains") {
          // Clicking a train shows its whole route.
          select({ type: "train", id: f.properties.id });
          return applyFocus({ type: "train", id: f.properties.id });
        }
        if (f.layer.id.startsWith("stations-")) return select({ type: "station", id: f.properties.id });
        return select({ type: "edge", id: f.properties.id });
      });

      map.on("mousemove", (e) => {
        if (hoverFrame) return;
        hoverFrame = requestAnimationFrame(() => {
          hoverFrame = 0;
          if (!ready.current) return;
          const f = featureAt(e.point);
          map.getCanvas().style.cursor = f ? "pointer" : "";
          const text = f ? describe(f) : "";
          if (text) popup.setLngLat(e.lngLat).setText(text).addTo(map);
          else popup.remove();
        });
      });
      map.on("mouseout", () => popup.remove());
      const markMoved = (e) => { if (e.originalEvent) st.current.userMoved = true; };
      map.on("dragstart", markMoved);
      map.on("zoomstart", markMoved);
    });

    // Keep the whole network framed when the window changes size, until the
    // operator moves the map themselves.
    const ro = new ResizeObserver(() => {
      const m = mapRef.current;
      if (!m) return;
      m.resize();
      const t = props.current.topo;
      if (!st.current.userMoved && t?.bounds && ready.current) m.fitBounds(t.bounds, { padding: 48, duration: 0 });
    });
    ro.observe(containerRef.current);
    return () => {
      disposed = true;
      ro.disconnect();
      cancelAnimationFrame(st.current.raf);
      cancelAnimationFrame(hoverFrame);
      for (const m of st.current.incidents.values()) m.remove();
      st.current.incidents.clear();
      popup.remove();
      mapRef.current?.remove();
      mapRef.current = null;
      ready.current = false;
    };
  }, []);

  // ---- react to prop changes ----------------------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    if (!map || st.current.theme === theme) return;
    st.current.theme = theme;
    ready.current = false;
    for (const m of st.current.incidents.values()) m.remove();
    st.current.incidents.clear();
    // diff:false forces a full reload so style.load fires and our layers are reinstalled.
    buildMapStyle(theme).then((style) => map.setStyle(style, { diff: false }));
  }, [theme]);

  useEffect(() => {
    syncTopology(); syncEdges(); syncSelection(); syncTrains();
    if (st.current.pendingFocus && ready.current && topo) {
      applyFocus(st.current.pendingFocus);
      st.current.pendingFocus = null;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [topo]);
  useEffect(() => { syncEdges(); syncTrains(); if (props.current.selection?.type === "train") syncSelection(); }, [live]);
  useEffect(() => { syncSelection(); syncTrains(); }, [selection]);
  useEffect(() => { applyRepairs(); }, [showRepairs]);
  useEffect(() => { applyArea(); syncTrains(); }, [area]);

  useEffect(() => {
    if (!focus) return;
    // A page opened from a link asks for focus before the map has loaded;
    // keep it until the map is ready (see the style.load handler).
    if (!mapRef.current || !ready.current || !props.current.topo) {
      st.current.pendingFocus = focus;
      return;
    }
    applyFocus(focus);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus]);

  return (
    <div
      ref={containerRef}
      className={`rail-map ${topo && !topo.isGeo ? "is-schematic" : ""}`}
      role="application"
      aria-label="Rail network map"
    />
  );
}
