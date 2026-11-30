import { fmtDuration, stationName, trainStatusText } from "../lib/network";

const ORDER = { emergency: 0, passenger: 1, freight: 2 };

export function trainWhere(t, topo) {
  const a = t.route?.[t.route_idx];
  const b = t.route?.[t.route_idx + 1];
  if (t.status === "running" && b) return `${stationName(topo, a)} to ${stationName(topo, b)}`;
  return `At ${stationName(topo, a)}`;
}

/** One train in a list: number, delay, status and where it is (or `where`, when given). */
export function TrainRow({ t, topo, pick, where }) {
  return (
    <li>
      <button type="button" onClick={() => pick({ type: "train", id: t.id })}>
        <span className="fleet-id"><i className={`dot dot-${t.type}`} aria-hidden="true" />{t.service_id || t.id}</span>
        {t.delay > 0.5 && <span className="fleet-delay">{fmtDuration(t.delay)} late</span>}
        <span className={`fleet-status status-${t.status}`}>{t.started ? trainStatusText(t) : "Not yet departed"}</span>
        <span className="fleet-where">{where ?? (topo ? trainWhere(t, topo) : "")}</span>
      </button>
    </li>
  );
}

export default function Fleet({ topo, live, pick }) {
  const trains = (live?.trains || [])
    .filter((t) => t.status !== "completed")
    .sort((a, b) => (ORDER[a.type] ?? 3) - (ORDER[b.type] ?? 3) || String(a.service_id).localeCompare(String(b.service_id)));

  if (!trains.length) return <p className="muted">No trains on this network yet.</p>;

  return (
    <ul className="fleet">
      {trains.map((t) => <TrainRow key={t.id} t={t} topo={topo} pick={pick} />)}
    </ul>
  );
}
