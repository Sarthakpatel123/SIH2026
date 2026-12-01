import { api } from "../api";
import ReliefNote from "../components/ReliefNote";
import { closedMessage, edgeName, fmtClock, fmtDuration, fmtNum, incidentLabel } from "../lib/network";

const LEVEL = { critical: "danger", emergency: "relief", warning: "caution", reroute: "route", precedence: "route", arrive: "clear" };

export default function Overview({ topo, meta, live, pick, act }) {
  const c = live?.counts || {};
  const routing = live?.routing || {};
  const incidents = (live?.disasters || []).filter((d) => d.active);
  const events = [...(live?.events || [])].reverse();
  const demoEdge = topo?.edgeById.get(meta?.default_disaster_edge);
  const demoBlocked = demoEdge && incidents.some((d) => d.edge_id === demoEdge.id);
  const title = meta?.server_id === "india_full" ? "Indian Railways network" : meta?.server_name;

  return (
    <div className="overview">
      <section className="block">
        <h2 className="panel-title">{title}</h2>
        {topo && (
          <p className="muted">
            {fmtNum(topo.stations.length)} stations and {fmtNum(topo.edges.length)} track sections
            {topo.isGeo ? ", one connected network built from OpenStreetMap." : " in a synthetic demo layout."}
          </p>
        )}
        <div className="figures">
          <div className="figure"><b>{c.running || 0}</b><span>running</span></div>
          <div className={`figure ${c.waiting ? "is-caution" : ""}`}><b>{c.waiting || 0}</b><span>waiting</span></div>
          <div className={`figure ${c.held ? "is-danger" : ""}`}><b>{c.held || 0}</b><span>held</span></div>
          <div className="figure"><b>{(c.arrived || 0) + (c.dwelling || 0)}</b><span>at stations</span></div>
        </div>
        <p className="kpi-line">
          Total delay <b>{fmtDuration(live?.total_delay)}</b>
          <span className="kpi-sep" aria-hidden="true" />
          On-time arrivals <b>{live?.on_time_pct == null ? "none yet" : `${live.on_time_pct}%`}</b>
        </p>
        {live && !live.running && (
          <p className="hint">The simulation is paused. Press Run to start the timetable.</p>
        )}
      </section>

      <section className="block">
        <h3>Incidents</h3>
        {incidents.length === 0 ? (
          <p className="muted">No sections are blocked. Select a section on the map to flood it or fail it.</p>
        ) : (
          <ul className="incident-list">
            {incidents.map((d) => {
              const edge = topo?.edgeById.get(d.edge_id);
              return (
                <li key={d.edge_id}>
                  <span className="incident-kind">{incidentLabel(d)}</span>
                  <button type="button" className="link-btn" onClick={() => pick({ type: "edge", id: d.edge_id })}>
                    {edge ? edgeName(topo, edge) : d.edge_id}
                  </button>
                  <span className="muted">{d.incident_type === "speed_restriction" ? "until" : "reopens at"} {fmtClock(d.clear_at)}</span>
                  <button type="button" className="btn btn-small" onClick={() => act(() => api.trackControl(d.edge_id, "clear"), d.incident_type === "speed_restriction" ? "Speed limit lifted." : "Section reopened.")}>
                    {d.incident_type === "speed_restriction" ? "Lift" : "Reopen"}
                  </button>
                  <ReliefNote incident={d} trains={live?.trains} topo={topo} pick={pick} />
                </li>
              );
            })}
          </ul>
        )}
        {demoEdge && !demoBlocked && (
          <button
            type="button"
            className="btn btn-danger"
            onClick={() => act(() => api.trackControl(demoEdge.id, meta.default_disaster_type === "track_failure" ? "track_failure" : "flood", 42),
              closedMessage(topo, `Flooded ${edgeName(topo, demoEdge)} for 42 minutes.`))}
          >
            Flood {edgeName(topo, demoEdge)} for 42 min
          </button>
        )}
        {routing.affected_trains?.length > 0 && (
          <p className="muted">{routing.affected_trains.length} train{routing.affected_trains.length > 1 ? "s are" : " is"} on a blocked section.</p>
        )}
      </section>

      <section className="block">
        <h3>Routing</h3>
        <p>
          Auto-routing is <b>{live?.optimization_on ? "on" : "off"}</b>.{" "}
          {fmtNum(routing.successful_reroutes)} successful reroute{routing.successful_reroutes === 1 ? "" : "s"}
          {routing.failed_reroutes ? `, ${fmtNum(routing.failed_reroutes)} failed` : ""}.
          {routing.precedence > 0 && (
            <> {fmtNum(routing.precedence)} time{routing.precedence === 1 ? "" : "s"} a train gave way to a higher-priority one.</>
          )}
        </p>
        {routing.long_waits?.length > 0 && (
          <ul className="plain-list">
            {routing.long_waits.map((w) => (
              <li key={w.train_id}>
                <button type="button" className="link-btn" onClick={() => pick({ type: "train", id: w.train_id })}>{w.service_id}</button>{" "}
                has waited {fmtDuration(w.wait_min)}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="block">
        <h3>Control log</h3>
        {events.length === 0 ? (
          <p className="muted">Nothing has happened yet.</p>
        ) : (
          <ol className="log">
            {events.map((e, i) => (
              <li key={`${e.t}-${i}`} data-level={LEVEL[e.level] || "info"}>
                <time>{fmtClock(e.t)}</time>
                <span>{e.text}</span>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}
