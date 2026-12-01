import { Fragment, useState } from "react";
import { api } from "../api";
import StationPicker from "../components/StationPicker";
import { trainWhere } from "./Fleet";
import {
  edgeName, fmtClock, fmtDuration, fmtKm, fmtNum, onSection, priorityText, routePoints, stationName, stopsAhead,
  trainStatusText, trainTypeLabel, zoneName,
} from "../lib/network";
import { zonesAhead } from "../lib/zones";

function serviceTitle(sid) {
  const m = /^(\d{5})\s+(.+)$/.exec(sid || "");
  if (!m) return sid;
  return `${m[1]} ${m[2].toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase())}`;
}

/** The whole working, stop by stop: stops already passed are faded, a marker
 *  shows where the train is now, and the next stop stands out. "Show all
 *  stations" adds the stations it runs through without stopping. */
function RouteList({ train, topo, pick }) {
  const [all, setAll] = useState(false);
  const points = routePoints(train, topo);
  if (points.length < 2) return null;
  const route = train.route;
  const idx = train.route_idx || 0;
  const shown = all ? points : points.filter((p) => p.stop);
  const between = onSection(train) ? shown.findIndex((p) => p.idx > idx) : -1;
  const next = points.find((p) => p.stop && !p.passed && !p.here);
  const stopCount = points.filter((p) => p.stop && !p.end).length;
  const first = points[0];
  const last = points[points.length - 1];

  return (
    <>
      <h3>Route</h3>
      <p className="muted">
        {stationName(topo, first.id)} to {stationName(topo, last.id)}: {fmtKm(last.km)},{" "}
        {stopCount} {stopCount === 1 ? "stop" : "stops"} on the way
      </p>
      <ol className="route-list">
        {shown.map((p, i) => (
          <Fragment key={p.idx}>
            {i === between && (
              <li className="rl-now">
                Now between {stationName(topo, route[idx])} and {stationName(topo, route[idx + 1])}
                {train.kmh > 0 ? `, ${Math.round(train.kmh)} km/h` : ", stopped"}
              </li>
            )}
            <li className={["rl", p.passed && "is-passed", p.here && "is-here", !p.stop && "is-pass", p.end && "is-end",
              p === next && "is-next"].filter(Boolean).join(" ")}>
              <button type="button" className="link-btn" onClick={() => pick({ type: "station", id: p.id })}>
                {stationName(topo, p.id)}
              </button>
              <span className="rl-time">
                {p.here && <span className="rl-tag">{train.started ? "Now here" : "Departs"}</span>}
                {p.due != null && fmtClock(p.due)}
                {!p.passed && p.due != null && p.late >= 1 && <span className="is-caution"> exp. {fmtClock(p.expected)}</span>}
              </span>
              <span className="rl-km">{fmtKm(p.km)}</span>
            </li>
          </Fragment>
        ))}
      </ol>
      {(all || points.length > shown.length) && (
        <button type="button" className="btn btn-quiet btn-small rl-toggle" onClick={() => setAll((v) => !v)}>
          {all ? "Show stops only" : `Show all ${points.length} stations`}
        </button>
      )}
    </>
  );
}

export default function TrainDetail({ train, topo, act, pick, focusOn }) {
  const [destination, setDestination] = useState("");
  const route = train.route || [];
  const idx = train.route_idx || 0;
  const held = train.manual_hold || train.status === "held";

  // Distance still to run, then the timetabled stops ahead.
  let km = 0;
  for (let k = idx; k < route.length - 1; k++) {
    const e = topo.edgeBetween(route[k], route[k + 1]);
    km += e ? e.length * (k === idx && onSection(train) ? 1 - train.progress : 1) : 0;
  }
  const stops = stopsAhead(train).filter((s) => s.id !== route[0] || !train.started);
  const tone = held ? "is-danger" : train.status === "waiting" ? "is-caution" : "";
  const zones = topo.zones?.length ? zonesAhead(train, topo).filter((z) => topo.zoneByCode.has(z)) : [];
  const mission = train.type === "emergency" && train.mission_edge ? topo.edgeById.get(train.mission_edge) : null;

  return (
    <div className="detail">
      <header className="train-head">
        <p className="train-type"><i className={`dot dot-${train.type}`} aria-hidden="true" />{train.cls || `${trainTypeLabel(train.type)} train`}</p>
        <h2 className="train-title">{serviceTitle(train.service_id || train.id)}</h2>
        <p className="train-od">{stationName(topo, route[0])} to {stationName(topo, route[route.length - 1])}</p>
      </header>

      <dl className="facts">
        <dt>Status</dt><dd className={tone}>{train.started ? trainStatusText(train) : `Departs ${fmtClock(train.dep_at)}`}</dd>
        {mission && (
          <>
            <dt>Sent to</dt>
            <dd>
              <button type="button" className="link-btn" onClick={() => pick({ type: "edge", id: mission.id })}>
                {edgeName(topo, mission)}
              </button>
            </dd>
          </>
        )}
        <dt>Position</dt><dd>{trainWhere(train, topo)}</dd>
        {train.started && (<><dt>Speed</dt><dd>{train.kmh > 0 ? `${Math.round(train.kmh)} km/h` : "Standing"}{train.vmax ? `, top speed ${train.vmax} km/h` : ""}</dd></>)}
        <dt>Delay</dt><dd>{train.delay > 0.5 ? fmtDuration(train.delay) : "On time"}</dd>
        {priorityText(train) && (<><dt>Priority</dt><dd>{priorityText(train)}</dd></>)}
        <dt>Still to run</dt><dd>{fmtKm(km)}, {stops.length} {stops.length === 1 ? "stop" : "stops"}{train.stops_all ? "" : `, passing ${Math.max(0, route.length - 1 - idx - stops.length)} stations`}</dd>
        {train.type === "freight" && train.cargo && (<><dt>Load</dt><dd>{fmtNum(train.quantity)} t of {train.cargo.toLowerCase()}</dd></>)}
        {train.rerouted && (<><dt>Route</dt><dd>Diverted around a blocked or congested section</dd></>)}
        {zones.length > 0 && (
          <>
            <dt>Zones ahead</dt>
            <dd className="zone-links">
              {zones.map((z, i) => (
                <button key={`${z}-${i}`} type="button" className="link-btn" title={zoneName(z)}
                  onClick={() => pick({ type: "zone", id: z })}>{z}</button>
              ))}
            </dd>
          </>
        )}
        {train.unit_id && train.unit_id !== train.service_id && (<><dt>Unit</dt><dd>{train.unit_id}</dd></>)}
      </dl>

      <div className="actions">
        <button
          type="button"
          className={`btn ${held ? "btn-clear" : ""}`}
          onClick={() => act(
            () => api.holdTrain(train.id, !held),
            held
              ? `Released ${train.service_id}.`
              : `${train.service_id} will be held at ${stationName(topo, route[onSection(train) ? idx + 1 : idx])}.`,
          )}
        >
          {held ? "Release train" : "Hold train"}
        </button>
        <button type="button" className="btn btn-quiet" onClick={() => focusOn({ type: "train", id: train.id })}>
          Show route on map
        </button>
      </div>

      <RouteList train={train} topo={topo} pick={pick} />

      <h3>Send somewhere else</h3>
      <StationPicker id="reroute-to" topo={topo} label="New destination" value={destination} onChange={setDestination} />
      <div className="actions">
        <button
          type="button"
          className="btn"
          disabled={!destination}
          onClick={() => act(() => api.changeRoute(train.id, destination), `${train.service_id} now runs to ${stationName(topo, destination)}.`)}
        >
          Reroute train
        </button>
      </div>
    </div>
  );
}
