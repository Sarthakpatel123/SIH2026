import { fmtNum } from "../lib/network";
import { trainsPerZone } from "../lib/zones";

export default function Zones({ topo, live, pick }) {
  if (!topo?.zones?.length) {
    return <p className="muted">This demo network has no railway zones. Zones come with the India network.</p>;
  }
  const counts = trainsPerZone(live, topo);
  // Zones with their own timetable first: they are the ones built for simulation.
  const zones = [...topo.zones].sort((a, b) => Number(b.timetable) - Number(a.timetable) || a.name.localeCompare(b.name));

  return (
    <div className="zones">
      <h2 className="panel-title">Railway zones</h2>
      <p className="muted">Open a zone to see its stations and every train running in it.</p>
      <ul className="zone-list">
        {zones.map((z) => {
          const n = counts.get(z.code) || 0;
          return (
            <li key={z.code}>
              <button type="button" onClick={() => pick({ type: "zone", id: z.code })}>
                <span className="zone-code">{z.code}</span>
                <span className="zone-name">{z.name}</span>
                <span className="zone-live">{n} train{n === 1 ? "" : "s"}</span>
                <span className="zone-meta">{z.hq}, {fmtNum(z.stations)} stations</span>
                {z.timetable && <span className="tag tag-plain">Full timetable</span>}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
