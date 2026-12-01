import { useMemo, useState } from "react";
import { api } from "../api";
import { TrainRow } from "./Fleet";
import ReliefNote from "../components/ReliefNote";
import {
  closedMessage, edgeName, fmtClock, fmtDuration, fmtKm, fmtNum, stationName, zoneName, incidentLabel,
} from "../lib/network";
import { areaTrains, busiestSection, edgeTouchesArea } from "../lib/zones";

const KIND = { hub: "Major station", junction: "Junction", city: "Station", yard: "Yard", depot: "Depot" };
const FLOOD_MIN = 42;

function StationList({ label, stations, live, pick }) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const shown = q ? stations.filter((s) => s.name.toLowerCase().includes(q) || (s.ref || "").toLowerCase() === q) : stations;
  const occupancy = live?.platform_occupancy || {};

  return (
    <>
      <label className="list-filter">
        <span className="sr-only">Filter stations</span>
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={`Filter ${fmtNum(stations.length)} stations by name or code`} />
      </label>
      {shown.length === 0 ? <p className="muted">No station in {label} matches “{query.trim()}”.</p> : (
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

function ZoneLinks({ codes, pick }) {
  return (
    <dd className="zone-links">
      {codes.map((code) => (
        <button key={code} type="button" className="link-btn" title={zoneName(code)}
          onClick={() => pick({ type: "zone", id: code })}>{code}</button>
      ))}
    </dd>
  );
}

/** Where a running demo stands: its incident still to come, under way, or over. */
function DemoStatus({ demo, live }) {
  const pending = (live?.scheduled || []).length > 0;
  const active = (live?.disasters || []).some((d) => d.active && d.edge_id === demo.edge_id);
  const mins = Math.max(0, Math.round(demo.incident_at - (live?.sim_time || 0)));
  let text;
  if (pending) text = `At ${fmtClock(demo.incident_at)}, in ${mins} min: ${demo.incident}.`;
  else if (active) text = `Since ${fmtClock(demo.incident_at)}: ${demo.incident}.`;
  else text = `The incident is over; trains are recovering. ${demo.incident} at ${fmtClock(demo.incident_at)}.`;
  return <p className={`demo-status ${active ? "is-danger" : pending ? "is-caution" : ""}`} aria-live="polite">{text}</p>;
}

/** The page for a railway zone ({ type: "zone" }) or a simulation region ({ type: "region" }). */
export default function AreaDetail({ type, area, topo, live, pick, focusOn, act }) {
  const [view, setView] = useState("trains");
  const ref = useMemo(() => ({ type, id: area.code }), [type, area.code]);
  const isRegion = type === "region";
  const label = isRegion ? area.name : area.code;
  const { now, due } = useMemo(() => areaTrains(live, topo, ref), [live, topo, ref]);
  const incidents = (live?.disasters || []).filter((d) => {
    const e = d.active && topo.edgeById.get(d.edge_id);
    return e && edgeTouchesArea(topo, e, ref);
  });
  const blocked = new Set(incidents.map((d) => d.edge_id));
  const busiest = useMemo(
    () => busiestSection([...now, ...due.map((d) => d.t)], topo, ref, blocked),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [now, due, topo, ref, incidents.length],
  );
  const stations = (isRegion ? topo.stationsByRegion : topo.stationsByZone).get(area.code) || [];
  const waiting = now.filter((t) => t.status === "waiting").length;
  const held = now.filter((t) => t.status === "held" || t.manual_hold).length;
  const delay = now.reduce((sum, t) => sum + (t.delay || 0), 0);
  const freight = now.filter((t) => t.type === "freight").length;
  const busiestName = busiest ? edgeName(topo, busiest.edge) : "";
  const stats = live?.area_stats?.[`${type}:${area.code}`];
  const demo = topo.demos?.[`${type}:${area.code}`];
  const liveDemo = live?.demo?.area?.type === type && live?.demo?.area?.id === area.code ? live.demo : null;
  const [starting, setStarting] = useState(false);
  const startDemo = async () => {
    setStarting(true);
    const r = await act(() => api.startDemo(type, area.code), `Demo started: ${demo.title}.`);
    setStarting(false);
    if (r) focusOn(ref);
  };

  return (
    <div className="detail zone-page">
      <header className="zone-head">
        <p className="zone-board">{isRegion ? area.name : area.code}</p>
        <h2 className="zone-title">{isRegion ? `${area.title} region` : area.name}</h2>
        {isRegion && <p className="zone-about">{area.about}</p>}
        <dl className="facts">
          {isRegion ? (
            <>
              <dt>Hub</dt>
              <dd>
                <button type="button" className="link-btn" onClick={() => pick({ type: "station", id: area.hub })}>{area.hq}</button>
              </dd>
              <dt>Zones</dt>
              <ZoneLinks codes={area.zones} pick={pick} />
            </>
          ) : (
            <><dt>Headquarters</dt><dd>{area.hq}</dd></>
          )}
          {area.divisions?.length > 0 && (<><dt>Divisions</dt><dd>{area.divisions.join(", ")}</dd></>)}
          {area.operator && area.operator !== "Indian Railways" && (<><dt>Run by</dt><dd>{area.operator}</dd></>)}
          <dt>Network</dt><dd>{fmtNum(area.stations)} stations, {fmtKm(area.track_km)} of track</dd>
          {area.dfc_km > 0 && (<><dt>Freight corridor</dt><dd>{fmtKm(area.dfc_km)}</dd></>)}
          {!isRegion && area.neighbours?.length > 0 && (
            <><dt>Borders</dt><ZoneLinks codes={area.neighbours.map((n) => n.code)} pick={pick} /></>
          )}
        </dl>
        {isRegion && area.lines?.length > 0 && (
          <>
            <h3>Lines</h3>
            <ul className="line-list">
              {area.lines.map((ln) => (
                <li key={ln.name}>
                  <span>{ln.name}</span>
                  <span className="muted">{fmtKm(ln.km)}, {ln.stops} stations</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </header>

      {demo && (
        <section className="block demo-block">
          <h3>Demo: {demo.title}</h3>
          <p className="muted">{demo.text}</p>
          {liveDemo && <DemoStatus demo={liveDemo} live={live} />}
          <div className="actions">
            <button type="button" className="btn btn-primary" onClick={startDemo} disabled={starting}>
              {starting ? "Setting up the demo…" : liveDemo ? "Restart demo" : "Start demo"}
            </button>
          </div>
          {!liveDemo && <p className="muted zone-note">Starting it resets the simulation and runs it to a busy moment first.</p>}
        </section>
      )}

      <section className="block zone-now">
        <h3>In the {isRegion ? "region" : "zone"} now</h3>
        <div className="figures">
          <div className="figure"><b>{now.length}</b><span>trains</span></div>
          <div className={`figure ${waiting ? "is-caution" : ""}`}><b>{waiting}</b><span>waiting</span></div>
          <div className={`figure ${held ? "is-danger" : ""}`}><b>{held}</b><span>held</span></div>
          <div className={`figure ${incidents.length ? "is-danger" : ""}`}><b>{incidents.length}</b><span>incidents</span></div>
        </div>
        <p className="kpi-line">
          Delay here <b>{fmtDuration(delay)}</b>
          <span className="kpi-sep" aria-hidden="true" />
          Freight <b>{freight}</b> of {now.length}
        </p>
        {stats && (
          <p className="kpi-line">
            Last hour <b>{fmtNum(stats.arrivals)}</b> arrivals at stops,{" "}
            <b>{stats.arrivals ? Math.round((stats.on_time * 100) / stats.arrivals) : 100}%</b> on time
            {stats.saved_min > 0 && (
              <>
                <span className="kpi-sep" aria-hidden="true" />
                Rerouting saved <b>{fmtDuration(stats.saved_min)}</b>
              </>
            )}
          </p>
        )}
        {live && !live.running && <p className="hint">The simulation is paused. Press Run to start the timetable.</p>}
        {!area.timetable && (
          <p className="muted zone-note">
            Only the national long-distance trains run here so far.{" "}
            {topo.zoneByCode.has("NCR") && (
              <button type="button" className="link-btn" onClick={() => pick({ type: "zone", id: "NCR" })}>
                North Central Railway
              </button>
            )}{" "}
            and the Jammu, Mumbai and Lucknow regions have full timetables.
          </p>
        )}

        {incidents.length > 0 && (
          <ul className="incident-list">
            {incidents.map((d) => {
              const edge = topo.edgeById.get(d.edge_id);
              return (
                <li key={d.edge_id}>
                  <span className="incident-kind">{incidentLabel(d)}</span>
                  <button type="button" className="link-btn" onClick={() => pick({ type: "edge", id: d.edge_id })}>
                    {edgeName(topo, edge)}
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

        <div className="actions">
          <button type="button" className="btn btn-quiet" onClick={() => focusOn(ref)}>Show {isRegion ? "region" : "zone"} on map</button>
          {busiest && (
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => {
                act(() => api.trackControl(busiest.edge.id, "flood", FLOOD_MIN),
                  closedMessage(topo, `Flooded ${busiestName} for ${FLOOD_MIN} minutes.`));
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

      <div className="tabs subtabs" role="tablist" aria-label={`${label} lists`}>
        <button type="button" role="tab" className="tab" aria-selected={view === "trains"} onClick={() => setView("trains")}>
          Trains <span className="tab-count">{now.length + due.length}</span>
        </button>
        <button type="button" role="tab" className="tab" aria-selected={view === "stations"} onClick={() => setView("stations")}>
          Stations <span className="tab-count">{fmtNum(stations.length)}</span>
        </button>
      </div>

      {view === "trains" ? (
        <div role="tabpanel">
          <h3>Inside {label}</h3>
          {now.length === 0 ? <p className="muted">No train is inside {label} right now.</p> : (
            <ul className="fleet">{now.map((t) => <TrainRow key={t.id} t={t} topo={topo} pick={pick} />)}</ul>
          )}
          {due.length > 0 && (
            <>
              <h3>Heading into {label}</h3>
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
          <StationList label={label} stations={stations} live={live} pick={pick} />
        </div>
      )}
    </div>
  );
}
