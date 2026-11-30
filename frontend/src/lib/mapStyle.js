// MapLibre base style. The rail network itself is added as GeoJSON layers by
// RailMap; this only provides the ground, the label glyphs and -- when the
// operator has placed a PMTiles extract in data/basemap/ (see
// docs/BASEMAP_SELFHOST.md) -- a self-hosted Protomaps basemap underneath.
import maplibregl from "maplibre-gl";
import { Protocol } from "pmtiles";
import { layers as basemapLayers, namedFlavor } from "@protomaps/basemaps";
import { PALETTE } from "./palette";

export const GLYPHS_URL = "/basemap-assets/fonts/{fontstack}/{range}.pbf";
const PMTILES_URL = import.meta.env.VITE_BASEMAP_PMTILES_URL || "/basemap-data/india.pmtiles";
const STYLE_URL = import.meta.env.VITE_MAP_STYLE_URL || "";

let protocolRegistered = false;
let basemapProbe = null;

// The extract is optional. Probe for it once instead of letting MapLibre
// request a missing archive (dev servers answer unknown paths with
// index.html, so a text/html response also means "not there").
function basemapAvailable() {
  if (!basemapProbe) {
    basemapProbe = fetch(PMTILES_URL, { method: "HEAD" })
      .then((r) => r.ok && !(r.headers.get("content-type") || "").includes("text/html"))
      .catch(() => false);
  }
  return basemapProbe;
}

export async function buildMapStyle(theme) {
  if (STYLE_URL) return STYLE_URL;
  const p = PALETTE[theme] || PALETTE.light;
  const style = {
    version: 8,
    glyphs: GLYPHS_URL,
    sources: {},
    layers: [{ id: "ground", type: "background", paint: { "background-color": p.ground } }],
  };
  if (await basemapAvailable()) {
    if (!protocolRegistered) {
      maplibregl.addProtocol("pmtiles", new Protocol().tile);
      protocolRegistered = true;
    }
    style.sprite = `${window.location.origin}/basemap-assets/sprites/v4/${theme === "dark" ? "dark" : "light"}`;
    style.sources.protomaps = {
      type: "vector",
      url: `pmtiles://${PMTILES_URL}`,
      attribution: '<a href="https://github.com/protomaps/basemaps">Protomaps</a> © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    };
    style.layers = basemapLayers("protomaps", namedFlavor(theme === "dark" ? "dark" : "light"), { lang: "en" });
  }
  return style;
}
