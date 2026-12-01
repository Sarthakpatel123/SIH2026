import { useState } from "react";
import { api } from "../api";
import StationPicker from "../components/StationPicker";
import { trainWhere } from "./Fleet";
import {
  edgeName, fmtClock, fmtDuration, fmtKm, fmtNum, onSection, stationName, stopsAhead, trainStatusText, trainTypeLabel,
  zoneName,
} from "../lib/network";
import { zonesAhead } from "../lib/zones";

function serviceTitle(sid) {
  const m = /^(\d{5})\s+(.+)$/.exec(sid || "");
  if (!m) return sid;
  return `${m[1]} ${m[2].toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase())}`;
}

export default function TrainDetail({ train, topo, act, pick, focusOn }) {
  const [destination, setDestination] = useState("");
  const route = train.route || [];
  const idx = train.route_idx || 0;
  const held = train.manual_hold || train.status === "held";

  // Distance to every station still ahead, then the timetabled stops among them.
  const kmTo = new Map();
  let km = 0;
  for (let k = idx; k < route.length - 1; k++) {
    const e = topo.edgeBetween(route[k], route[k + 1]);
    km += e ? e.length * (k === idx && onSection(train) ? 1 - train.progress : 1) : 0;
    if (!kmTo.has(route[k + 1])) kmTo.set(route[k + 1], km);
  }
  const stops = stopsAhead(train).filter((s) => s.id !== route[0] || !train.started);
  const upcoming = stops.slice(0, 6).map((s) => ({ ...s, km: kmTo.get(s.id) ?? 0 }));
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

      {upcoming.length > 0 && (
        <>
          <h3>Next stops</h3>
          <ol className="stops">
            {upcoming.map((s) => (
              <li key={s.id}>
                <button type="button" className="link-btn" onClick={() => pick({ type: "station", id: s.id })}>{stationName(topo, s.id)}</button>
                <span className="stop-times">
                  <span className="muted">{fmtClock(s.due)}</span>
                  {s.late >= 1 && <span className="is-caution"> exp. {fmtClock(s.expected)}</span>}
                </span>
                <span className="muted">{fmtKm(s.km)}</span>
              </li>
            ))}
          </ol>
        </>
      )}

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
