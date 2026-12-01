import { useState } from "react";

export default function Legend({ topo, showRepairs, onToggleRepairs }) {
  // Open on roomy screens; on phones the key would cover most of the map.
  const [open, setOpen] = useState(() => window.innerWidth > 1100);
  const repaired = topo ? topo.edges.filter((e) => e.geometry_source === "osm_gap_bridged").length : 0;
  const freight = topo ? topo.edges.some((e) => e.freight_only) : false;
  return (
    <aside className={`legend ${open ? "" : "is-closed"}`} aria-label="Map key">
      <button type="button" className="legend-toggle" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        Map key
      </button>
      {open && (
        <div className="legend-body">
          <ul>
            <li><i className="key-dot" style={{ background: "var(--blue)" }} />Passenger train</li>
            <li><i className="key-dot" style={{ background: "var(--freight)" }} />Freight train</li>
            <li><i className="key-dot" style={{ background: "var(--danger)" }} />Relief train</li>
            <li><i className="key-ring" style={{ borderColor: "var(--caution)" }} />Waiting at a signal</li>
            <li><i className="key-plate" />Principal station</li>
            <li><i className="key-line key-blocked" />Section closed, all lines</li>
            <li><i className="key-line key-oneline" />One line out of use, on its side</li>
            <li><i className="key-line key-restricted" />Speed limit</li>
            {freight && <li><i className="key-line key-freight" />Dedicated freight corridor</li>}
          </ul>
          {repaired > 0 && (
            <label className="legend-check">
              <input type="checkbox" checked={showRepairs} onChange={(e) => onToggleRepairs(e.target.checked)} />
              <span>Show {repaired.toLocaleString("en-IN")} sections that cross a repaired gap in the map data</span>
            </label>
          )}
        </div>
      )}
    </aside>
  );
}
