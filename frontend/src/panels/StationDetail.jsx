import Nameboard from "../components/Nameboard";
import { fmtClock, fmtKm, stationName, stopsAhead, zoneName } from "../lib/network";

export default function StationDetail({ station, topo, live, pick, planFrom, planTo }) {
  const neighbours = [...(topo.neighbours.get(station.id) || [])].sort((a, b) => a.edge.length - b.edge.length);
  const trains = live?.trains || [];
  const blocked = new Set((live?.disasters || []).filter((d) => d.active).map((d) => d.edge_id));
  const atPlatform = (live?.platform_occupancy?.[station.id] || [])
    .map((id) => trains.find((t) => t.id === id))
    .filter(Boolean);
  // Arrivals board: trains calling here with their timetabled and expected
  // times, soonest first, then trains that will pass through without stopping.
  const arrivals = trains
    .filter((t) => t.status !== "completed" && !atPlatform.includes(t))
    .map((t) => {
      const stop = stopsAhead(t).find((s) => s.id === station.id);
      if (stop) return { t, ...stop };
      const at = (t.route || []).indexOf(station.id, (t.route_idx || 0) + 1);
      return at > 0 ? { t, passes: at - (t.route_idx || 0) } : null;
    })
    .filter(Boolean)
    .sort((a, b) => (a.expected ?? Infinity) - (b.expected ?? Infinity) || (a.passes ?? 0) - (b.passes ?? 0))
    .slice(0, 8);

  return (
    <div className="detail">
      <Nameboard station={station} />
      <dl className="facts">
        {station.ref && (<><dt>Station code</dt><dd>{station.ref}</dd></>)}
        {station.zone && (
          <>
            <dt>Zone</dt>
            <dd>
              {topo.zoneByCode?.has(station.zone) ? (
                <button type="button" className="link-btn" onClick={() => pick({ type: "zone", id: station.zone })}>
                  {zoneName(station.zone)}
                </button>
              ) : zoneName(station.zone)}
            </dd>
          </>
        )}
        {station.region && topo.regionByCode?.has(station.region) && (
          <>
            <dt>Region</dt>
            <dd>
              <button type="button" className="link-btn" onClick={() => pick({ type: "region", id: station.region })}>
                {topo.regionByCode.get(station.region).title}
              </button>
            </dd>
          </>
        )}
        <dt>Platforms modelled</dt><dd>{station.platforms}</dd>
        <dt>Lines out</dt><dd>{neighbours.length}</dd>
      </dl>

      <h3>Next stations</h3>
      <ul className="link-list">
        {neighbours.map(({ station: sid, edge }) => (
          <li key={edge.id}>
            <button type="button" className="link-btn" onClick={() => pick({ type: "station", id: sid })}>{stationName(topo, sid)}</button>
            <span className="muted">{fmtKm(edge.length)}{edge.freight_only ? ", freight corridor" : ""}</span>
            {blocked.has(edge.id) && <span className="tag tag-danger">Blocked</span>}
            <button type="button" className="link-btn link-quiet" onClick={() => pick({ type: "edge", id: edge.id })}>Section</button>
          </li>
        ))}
      </ul>

      <h3>Trains at this station</h3>
      {atPlatform.length === 0 ? <p className="muted">None right now.</p> : (
        <ul className="link-list">
          {atPlatform.map((t) => (
            <li key={t.id}>
              <button type="button" className="link-btn" onClick={() => pick({ type: "train", id: t.id })}>
                <i className={`dot dot-${t.type}`} aria-hidden="true" />{t.service_id || t.id}
              </button>
            </li>
          ))}
        </ul>
      )}

      {arrivals.length > 0 && (
        <>
          <h3>Arrivals</h3>
          <ul className="link-list arrivals">
            {arrivals.map((a) => (
              <li key={a.t.id}>
                <button type="button" className="link-btn" onClick={() => pick({ type: "train", id: a.t.id })}>
                  <i className={`dot dot-${a.t.type}`} aria-hidden="true" />{a.t.service_id || a.t.id}
                </button>
                {a.passes ? (
                  <span className="muted">passes through</span>
                ) : (
                  <span>
                    <span className="muted">due {fmtClock(a.due)}</span>
                    {a.late >= 1 && <span className="is-caution"> exp. {fmtClock(a.expected)}</span>}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </>
      )}

      <div className="actions">
        <button type="button" className="btn" onClick={planFrom}>Book freight from here</button>
        <button type="button" className="btn" onClick={planTo}>Book freight to here</button>
      </div>
    </div>
  );
}
