import { api } from "../api";
import ReliefNote from "./ReliefNote";
import { edgeName, incidentLabel, incidentTiming } from "../lib/network";

/** Incidents in force: what each is (and which line), where, since when and
 *  when it is expected to end, with the button that ends it. Nothing ends by
 *  itself; the controller reopens, restores or lifts it. */
export default function IncidentList({ incidents, topo, live, pick, act }) {
  if (!incidents.length) return null;
  return (
    <ul className="incident-list">
      {incidents.map((d) => {
        const edge = topo?.edgeById.get(d.edge_id);
        const restriction = d.incident_type === "speed_restriction";
        return (
          <li key={d.edge_id}>
            <span className="incident-kind">{incidentLabel(d, topo)}</span>
            <button type="button" className="link-btn" onClick={() => pick({ type: "edge", id: d.edge_id })}>
              {edge ? edgeName(topo, edge) : d.edge_id}
            </button>
            <span className="muted">{incidentTiming(d, live?.sim_time)}</span>
            <button
              type="button"
              className="btn btn-small"
              onClick={() => act(() => api.trackControl(d.edge_id, "clear"),
                restriction ? "Speed limit lifted." : d.toward ? "Line restored." : "Section reopened.")}
            >
              {restriction ? "Lift" : d.toward ? "Restore" : "Reopen"}
            </button>
            <ReliefNote incident={d} trains={live?.trains} topo={topo} pick={pick} />
          </li>
        );
      })}
    </ul>
  );
}
