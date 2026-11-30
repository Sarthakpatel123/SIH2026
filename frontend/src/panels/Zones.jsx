import { fmtNum } from "../lib/network";
import { trainsPerArea } from "../lib/zones";

function trainsLabel(n) {
  return `${n} train${n === 1 ? "" : "s"}`;
}

export default function Zones({ topo, live, pick }) {
  if (!topo?.zones?.length) {
    return <p className="muted">This demo network has no railway zones. Zones come with the India network.</p>;
  }
  const inZone = trainsPerArea(live, topo, "zone");
  const inRegion = trainsPerArea(live, topo, "region");
  // Zones with their own timetable first: they are the ones built for simulation.
  const zones = [...topo.zones].sort((a, b) => Number(b.timetable) - Number(a.timetable) || a.name.localeCompare(b.name));

  return (
    <div className="zones">
      {topo.regions?.length > 0 && (
        <section className="block">
          <h2 className="panel-title">Simulation regions</h2>
          <p className="muted">The networks around Jammu, Mumbai and Lucknow, each with its own full timetable.</p>
          <ul className="zone-list">
            {topo.regions.map((r) => (
              <li key={r.code}>
                <button type="button" onClick={() => pick({ type: "region", id: r.code })}>
                  <span className="zone-code">{r.name}</span>
                  <span className="zone-name">{r.title}</span>
                  <span className="zone-live">{trainsLabel(inRegion.get(r.code) || 0)}</span>
                  <span className="zone-meta">{r.zones.join(" and ")}, {fmtNum(r.stations)} stations, {r.lines.length} lines</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="block">
        <h2 className="panel-title">Railway zones</h2>
        <p className="muted">Open a zone to see its stations and every train running in it.</p>
        <ul className="zone-list">
          {zones.map((z) => (
            <li key={z.code}>
              <button type="button" onClick={() => pick({ type: "zone", id: z.code })}>
                <span className="zone-code">{z.code}</span>
                <span className="zone-name">{z.name}</span>
                <span className="zone-live">{trainsLabel(inZone.get(z.code) || 0)}</span>
                <span className="zone-meta">{z.hq}, {fmtNum(z.stations)} stations</span>
                {z.timetable && <span className="tag tag-plain">Full timetable</span>}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
