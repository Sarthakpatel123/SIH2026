// Central MapLibre helpers used by the railway-control UI.
// The UI works in Leaflet-style [lat, lng] coordinates, while MapLibre
// consumes [lng, lat]. Keep that conversion in one place.
import maplibregl from "maplibre-gl";
import { Protocol } from "pmtiles";
import { layers as basemapLayers, namedFlavor } from "@protomaps/basemaps";

// ---------------------------------------------------------------------------
// Self-hosted basemap (Phase 1 GIS migration, step 2 -- see
// POSTGIS_TILE_PIPELINE.md). Previously this pointed at the public
// https://tiles.openfreemap.org/styles/dark endpoint, which is fine for a
// demo but not something a pilot's map should have a hard runtime
// dependency on -- it's a third party's free tier, outside this app's
// control, with no SLA. This now builds the equivalent dark basemap style
// entirely from same-origin assets:
//
//   - vector tiles: a PMTiles archive read directly out of nginx via HTTP
//     range requests (registered below as the "pmtiles://" protocol) --
//     no separate tile-serving container needed for a single regional
//     extract, nginx's normal static-file serving already supports Range.
//   - fonts + sprites: vendored from protomaps/basemaps-assets into
//     frontend/public/basemap-assets/ (checked into this repo, ships in
//     the built image, no runtime fetch to any third party).
//   - style layers: generated at runtime by @protomaps/basemaps against
//     the "dark" flavor -- the same MapLibre style spec building block
//     OpenFreeMap's own dark style is built from (both trace back to
//     openmaptiles/dark-matter-gl-style), just assembled locally instead
//     of fetched from tiles.openfreemap.org/styles/dark.
//
// The one piece that can't be done from here: the actual PMTiles data
// file. It's a multi-hundred-MB regional extract of world OSM data, and
// producing it needs a real internet connection this environment doesn't
// have. See BASEMAP_SELFHOST.md for the one-time command to generate it
// (`pmtiles extract` against a Protomaps daily build) -- everything else
// below is already wired up to use it once it's dropped in place.
maplibregl.addProtocol("pmtiles", new Protocol().tile);

// Where nginx serves the regional PMTiles extract from (see
// frontend/nginx.conf's /basemap-data/ location + the docker-compose
// bind mount at ./data/basemap). Override via VITE_BASEMAP_PMTILES_URL
// if you're serving it from somewhere else (e.g. a CDN-fronted bucket).
const BASEMAP_PMTILES_URL =
  import.meta.env.VITE_BASEMAP_PMTILES_URL || "/basemap-data/india.pmtiles";

// Fonts + sprites vendored locally -- see frontend/public/basemap-assets/.
const BASEMAP_GLYPHS_URL = "/basemap-assets/fonts/{fontstack}/{range}.pbf";
const BASEMAP_SPRITE_URL = "/basemap-assets/sprites/v4/dark";

function buildSelfHostedDarkStyle() {
  return {
    version: 8,
    sources: {
      protomaps: {
        type: "vector",
        url: `pmtiles://${BASEMAP_PMTILES_URL}`,
        attribution:
          '<a href="https://github.com/protomaps/basemaps">Protomaps</a> \u00A9 <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      },
    },
    glyphs: BASEMAP_GLYPHS_URL,
    sprite: BASEMAP_SPRITE_URL,
    layers: basemapLayers("protomaps", namedFlavor("dark"), { lang: "en" }),
  };
}

// Built once per module load (the style object itself is static; MapLibre
// re-fetches tiles/glyphs/sprite as needed). VITE_MAP_STYLE_URL still wins
// if set -- e.g. for quickly comparing against the old OpenFreeMap style,
// or pointing at some other hosted style -- see frontend/.env.example.
export const DEFAULT_MAP_STYLE = buildSelfHostedDarkStyle();

export function latLngToLngLat(lat, lng) {
  return [Number(lng), Number(lat)];
}

export function latLngPointsToBounds(points) {
  const valid = (points || [])
    .map((p) => [Number(p?.[0]), Number(p?.[1])])
    .filter(([lat, lng]) => Number.isFinite(lat) && Number.isFinite(lng));
  if (!valid.length) return null;
  let south = Infinity, west = Infinity, north = -Infinity, east = -Infinity;
  for (const [lat, lng] of valid) {
    south = Math.min(south, lat); north = Math.max(north, lat);
    west = Math.min(west, lng); east = Math.max(east, lng);
  }
  return [[west, south], [east, north]];
}
