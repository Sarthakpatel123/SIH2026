import { createContext, useContext, useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { DEFAULT_MAP_STYLE } from "../maplibre";

const MapContext = createContext(null);

function enhanceMap(map) {
  // Small Leaflet-compatible projection shim so the existing operational
  // overlays can migrate without rewriting their geometry logic.
  if (!map.latLngToContainerPoint) {
    map.latLngToContainerPoint = ([lat, lng]) => map.project([lng, lat]);
  }
  if (!map.getSize) {
    map.getSize = () => {
      const r = map.getContainer().getBoundingClientRect();
      return { x: r.width, y: r.height };
    };
  }
  return map;
}

export function MapContainer({ center = [20.5, 78.9], zoom = 5, className = "", children }) {
  const hostRef = useRef(null);
  const mapRef = useRef(null);
  const [map, setMap] = useState(null);

  useEffect(() => {
    if (!hostRef.current || mapRef.current) return;
    const style = import.meta.env.VITE_MAP_STYLE_URL || DEFAULT_MAP_STYLE;
    const instance = new maplibregl.Map({
      container: hostRef.current,
      style,
      center: [center[1], center[0]],
      zoom,
      attributionControl: true,
      cooperativeGestures: false,
    });
    // No native NavigationControl here -- IndiaMap/NetworkView render their
    // own zoom/fit buttons (map-zoom-controls), so adding MapLibre's control
    // too would put two redundant +/- widgets on screen.
    instance.on("load", () => {
      const enhanced = enhanceMap(instance);
      mapRef.current = enhanced;
      setMap(enhanced);
    });
    // Surface style/tile failures instead of leaving a silently blank/black
    // canvas with no indication anything went wrong.
    instance.on("error", (e) => {
      console.error("MapLibre error:", e?.error || e);
    });
    // The public OpenFreeMap style references sprite icons (e.g. "circle-11")
    // that can fail to load on a flaky/blocked network. Left unhandled, that
    // leaves gaps in the sprite atlas that MapLibre's own internal hit-testing
    // trips over on the next click/tap, crashing deep in the vendor bundle
    // with "Cannot read properties of undefined (reading 'find')". Registering
    // a harmless 1x1 transparent placeholder for any missing image keeps the
    // atlas complete so that code path never sees a gap -- this is exactly
    // the escape hatch MapLibre documents for this situation.
    instance.on("styleimagemissing", (e) => {
      if (!instance.hasImage(e.id)) {
        instance.addImage(e.id, { width: 1, height: 1, data: new Uint8Array(4) }, { sdf: false });
      }
    });
    const resize = () => instance.resize();
    window.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("resize", resize);
      // Cancel any in-flight flyTo/easeTo animation before tearing down the
      // WebGL context. Removing a map mid-animation is what can leave a
      // freshly-created map elsewhere on the page stuck with a black canvas
      // that never fires "load".
      try { instance.stop(); } catch {}
      instance.remove();
      mapRef.current = null;
      setMap(null);
    };
  }, []);

  return (
    <div className={className} style={{ position: "relative", width: "100%", height: "100%", overflow: "hidden" }}>
      <div ref={hostRef} className="maplibre-host" style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }} />
      {map ? (
        <MapContext.Provider value={map}>
          <div className="maplibre-react-overlay" style={{ position: "absolute", inset: 0, width: "100%", height: "100%", zIndex: 450, pointerEvents: "none" }}>
            {children}
          </div>
        </MapContext.Provider>
      ) : null}
    </div>
  );
}

export function TileLayer() { return null; }

export function useMap() {
  const map = useContext(MapContext);
  if (!map) throw new Error("useMap must be used inside MapContainer");
  return map;
}

export function useMapEvents(handlers = {}) {
  const map = useMap();
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  useEffect(() => {
    const events = Object.keys(handlersRef.current);
    const listeners = events.map((event) => {
      const listener = (evt) => handlersRef.current[event]?.(evt);
      map.on(event, listener);
      return [event, listener];
    });
    return () => listeners.forEach(([event, listener]) => map.off(event, listener));
  }, [map]);
  return map;
}
