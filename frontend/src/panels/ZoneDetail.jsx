import { useMemo, useState } from "react";
import { api } from "../api";
import { TrainRow } from "./Fleet";
import { edgeName, fmtClock, fmtDuration, fmtKm, fmtNum, stationName, zoneName } from "../lib/network";
import { busiestSection, edgeTouchesZone, zoneTrains } from "../lib/zones";

const KIND = { hub: "Major station", junction: "Junction", city: "Station", yard: "Yard", depot: "Depot" };
const FLOOD_MIN = 42;

function StationList({ zone, topo, live, pick }) {
  const [query, setQuery] = useState("");
  const all = topo.stationsByZone.get(zone.code) || [];
  const q = query.trim().toLowerCase();
  const shown = q ? all.filter((s) => s.name.toLowerCase().includes(q) || (s.ref || "").toLowerCase() === q) : all;
  const occupancy = live?.platform_occupancy || {};

  return (
    <>
      <label className="list-filter">
        <span className="sr-only">Filter stations</span>
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={`Filter ${fmtNum(all.length)} stations by name or code`} />
      </label>
      {shown.length === 0 ? <p className="muted">No station in {zone.code} matches “{query.trim()}”.</p> : (
        <ul className="station-list">
          {shown.map((s) => {
            const n = (occupancy[s.id] || []).length;
            return (
              <li key={s.id}>
                <button type="button" onClick={() => pick({ type: "station", id: s.id })}>
                  <span className="st-name">{s.name}</span>
                  <span className="st-code">{s.ref}</span>
                  <span className="st-meta">
                    {KIND[s.kind] || "Station"}{n > 0 ? `, ${n} train${n > 1 ? "s" : ""} at the platforms` : ""}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

export default function ZoneDetail({ zone, topo, live, pick, focusOn, act }) {
  const [view, setView] = useState("trains");
  const { now, due } = useMemo(() => zoneTrains(live, topo, zone.code), [live, topo, zone.code]);
  const incidents = (live?.disasters || []).filter((d) => {
    const e = d.active && topo.edgeById.get(d.edge_id);
    return e && edgeTouchesZone(topo, e, zone.code);
  });
  const blocked = new Set(incidents.map((d) => d.edge_id));
  const busiest = useMemo(
    () => busiestSection([...now, ...due.map((d) => d.t)], topo, zone.code, blocked),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [now, due, topo, zone.code, incidents.length],
  );
  const waiting = now.filter((t) => t.status === "waiting").length;
  const held = now.filter((t) => t.status === "held" || t.manual_hold).length;
  const delay = now.reduce((sum, t) => sum + (t.delay || 0), 0);
  const freight = now.filter((t) => t.type === "freight").length;
  const stationCount = topo.stationsByZone.get(zone.code)?.length || 0;
  const busiestName = busiest ? edgeName(topo, busiest.edge) : "";

  return (
    <div className="detail zone-page">
      <header className="zone-head">
        <p className="zone-board">{zone.code}</p>
        <h2 className="zone-title">{zone.name}</h2>
        <dl className="facts">
          <dt>Headquarters</dt><dd>{zone.hq}</dd>
          {zone.divisions?.length > 0 && (<><dt>Divisions</dt><dd>{zone.divisions.join(", ")}</dd></>)}
          {zone.operator && zone.operator !== "Indian Railways" && (<><dt>Run by</dt><dd>{zone.operator}</dd></>)}
          <dt>Network</dt><dd>{fmtNum(zone.stations)} stations, {fmtKm(zone.track_km)} of track</dd>
          {zone.dfc_km > 0 && (<><dt>Freight corridor</dt><dd>{fmtKm(zone.dfc_km)}</dd></>)}
          {zone.neighbours?.length > 0 && (
            <>
              <dt>Borders</dt>
              <dd className="zone-links">
                {zone.neighbours.map((n) => (
                  <button key={n.code} type="button" className="link-btn" title={zoneName(n.code)}
                    onClick={() => pick({ type: "zone", id: n.code })}>{n.code}</button>
                ))}
              </dd>
            </>
          )}
        </dl>
      </header>

      <section className="block zone-now">
        <h3>In the zone now</h3>
        <div className="figures">
          <div className="figure"><b>{now.length}</b><span>trains</span></div>
          <div className={`figure ${waiting ? "is-caution" : ""}`}><b>{waiting}</b><span>waiting</span></div>
          <div className={`figure ${held ? "is-danger" : ""}`}><b>{held}</b><span>held</span></div>
          <div className={`figure ${incidents.length ? "is-danger" : ""}`}><b>{incidents.length}</b><span>blocked</span></div>
        </div>
        <p className="kpi-line">
          Delay in the zone <b>{fmtDuration(delay)}</b>
          <span className="kpi-sep" aria-hidden="true" />
          Freight <b>{freight}</b> of {now.length}
        </p>
        {live && !live.running && <p className="hint">The simulation is paused. Press Run to start the timetable.</p>}
        {!zone.timetable && (
          <p className="muted zone-note">
            Only the national long-distance trains run here so far.{" "}
            {topo.zoneByCode.has("NCR") && (
              <button type="button" className="link-btn" onClick={() => pick({ type: "zone", id: "NCR" })}>
                North Central Railway
              </button>
            )}{" "}
            has a full timetable.
          </p>
        )}

        {incidents.length > 0 && (
          <ul className="incident-list">
            {incidents.map((d) => {
              const edge = topo.edgeById.get(d.edge_id);
              return (
                <li key={d.edge_id}>
                  <span className="incident-kind">{d.incident_type === "flood" ? "Flood" : "Track failure"}</span>
                  <button type="button" className="link-btn" onClick={() => pick({ type: "edge", id: d.edge_id })}>
                    {edgeName(topo, edge)}
                  </button>
                  <span className="muted">reopens at {fmtClock(d.clear_at)}</span>
                  <button type="button" className="btn btn-small" onClick={() => act(() => api.trackControl(d.edge_id, "clear"), "Section reopened.")}>
                    Reopen
                  </button>
                </li>
              );
            })}
          </ul>
        )}

        <div className="actions">
          <button type="button" className="btn btn-quiet" onClick={() => focusOn({ type: "zone", id: zone.code })}>Show zone on map</button>
          {busiest && (
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => {
                act(() => api.trackControl(busiest.edge.id, "flood", FLOOD_MIN), `Flooded ${busiestName} for ${FLOOD_MIN} minutes.`);
                focusOn({ type: "edge", id: busiest.edge.id });
              }}
            >
              Flood the busiest section
            </button>
          )}
        </div>
        {busiest && (
          <p className="muted zone-note">
            The busiest section is {busiestName}: {busiest.trains} train{busiest.trains > 1 ? "s" : ""} still have to run over it.
          </p>
        )}
      </section>

      <div className="tabs subtabs" role="tablist" aria-label={`${zone.code} lists`}>
        <button type="button" role="tab" className="tab" aria-selected={view === "trains"} onClick={() => setView("trains")}>
          Trains <span className="tab-count">{now.length + due.length}</span>
        </button>
        <button type="button" role="tab" className="tab" aria-selected={view === "stations"} onClick={() => setView("stations")}>
          Stations <span className="tab-count">{fmtNum(stationCount)}</span>
        </button>
      </div>

      {view === "trains" ? (
        <div role="tabpanel">
          <h3>In the zone</h3>
          {now.length === 0 ? <p className="muted">No train is inside {zone.code} right now.</p> : (
            <ul className="fleet">{now.map((t) => <TrainRow key={t.id} t={t} topo={topo} pick={pick} />)}</ul>
          )}
          {due.length > 0 && (
            <>
              <h3>Heading into the zone</h3>
              <ul className="fleet">
                {due.map(({ t, stops, entry }) => (
                  <TrainRow key={t.id} t={t} topo={topo} pick={pick}
                    where={`Enters at ${stationName(topo, entry)}, ${stops} stop${stops > 1 ? "s" : ""} away`} />
                ))}
              </ul>
            </>
          )}
        </div>
      ) : (
        <div role="tabpanel">
          <StationList zone={zone} topo={topo} live={live} pick={pick} />
        </div>
      )}
    </div>
  );
}
