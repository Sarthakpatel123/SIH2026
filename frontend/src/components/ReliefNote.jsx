import { reliefFor, reliefStatus } from "../lib/network";

/** Under a closed section in an incident list: the relief train sent to it and where it is. */
export default function ReliefNote({ incident, trains, topo, pick }) {
  if (!incident || incident.incident_type === "speed_restriction") return null;
  const t = reliefFor(trains, incident.edge_id);
  if (!t) return null;
  return (
    <span className="incident-relief">
      Relief train{" "}
      <button type="button" className="link-btn" onClick={() => pick({ type: "train", id: t.id })}>
        {t.service_id || t.id}
      </button>{" "}
      {reliefStatus(t, topo)}
    </span>
  );
}
