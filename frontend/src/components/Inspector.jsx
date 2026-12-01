import { ChevronLeft } from "lucide-react";
import Overview from "../panels/Overview";
import Fleet from "../panels/Fleet";
import Zones from "../panels/Zones";
import Plan from "../panels/Plan";
import StationDetail from "../panels/StationDetail";
import TrainDetail from "../panels/TrainDetail";
import TrackDetail from "../panels/TrackDetail";
import AreaDetail from "../panels/AreaDetail";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "trains", label: "Trains" },
  { id: "zones", label: "Zones" },
  { id: "plan", label: "Plan" },
];

export default function Inspector(props) {
  const { topo, meta, live, selection, select, pick, focusOn, tab, setTab, act, draft, setDraft, trail, goBack } = props;
  // Demo networks have no zones, so no Zones tab.
  const tabs = TABS.filter((t) => t.id !== "zones" || topo?.zones?.length);
  const current = tabs.some((t) => t.id === tab) ? tab : "overview";

  let detail = null;
  if (selection && topo) {
    if (selection.type === "station") {
      const station = topo.stationById.get(selection.id);
      if (station) {
        detail = (
          <StationDetail
            key={station.id} station={station} topo={topo} live={live} pick={pick}
            planFrom={() => { setDraft((d) => ({ ...d, origin: station.id })); select(null); setTab("plan"); }}
            planTo={() => { setDraft((d) => ({ ...d, destination: station.id })); select(null); setTab("plan"); }}
          />
        );
      }
    } else if (selection.type === "train") {
      const train = (live?.trains || []).find((t) => t.id === selection.id);
      detail = train
        ? <TrainDetail key={train.id} train={train} topo={topo} act={act} pick={pick} focusOn={focusOn} />
        : <p className="muted">This train has finished its working and left the network.</p>;
    } else if (selection.type === "edge") {
      const edge = topo.edgeById.get(selection.id);
      if (edge) detail = <TrackDetail key={edge.id} edge={edge} topo={topo} live={live} act={act} pick={pick} />;
    } else if (selection.type === "zone" || selection.type === "region") {
      const area = topo.area(selection);
      detail = area
        ? <AreaDetail key={`${selection.type}-${area.code}`} type={selection.type} area={area} topo={topo} live={live}
            pick={pick} focusOn={focusOn} act={act} />
        : <p className="muted">There is no {selection.type} called {selection.id} on this network.</p>;
    }
  }

  const prev = trail?.[trail.length - 1];
  const backLabel = prev?.type === "zone" ? prev.id
    : prev?.type === "region" ? topo?.area(prev)?.name || "Region"
      : selection?.type === "zone" || selection?.type === "region" ? "Zones"
        : tabs.find((t) => t.id === current)?.label || "Overview";

  return (
    <aside className="inspector" aria-label="Details and controls">
      {detail ? (
        <>
          <div className="inspector-head">
            <button type="button" className="back-btn" onClick={goBack}>
              <ChevronLeft size={16} aria-hidden="true" /> {backLabel}
            </button>
          </div>
          <div className="inspector-body">{detail}</div>
        </>
      ) : (
        <>
          <div className="tabs" role="tablist" aria-label="Control panels">
            {tabs.map((t) => (
              <button key={t.id} type="button" role="tab" id={`tab-${t.id}`} aria-selected={current === t.id}
                aria-controls="inspector-panel" className="tab" onClick={() => setTab(t.id)}>
                {t.label}
                {t.id === "trains" && live?.trains ? <span className="tab-count">{live.trains.filter((x) => x.status !== "completed").length}</span> : null}
              </button>
            ))}
          </div>
          <div className="inspector-body" role="tabpanel" id="inspector-panel" aria-labelledby={`tab-${current}`}>
            {current === "overview" && <Overview topo={topo} meta={meta} live={live} pick={pick} act={act} focusOn={focusOn} />}
            {current === "trains" && <Fleet topo={topo} live={live} pick={pick} />}
            {current === "zones" && <Zones topo={topo} live={live} pick={pick} />}
            {current === "plan" && <Plan topo={topo} meta={meta} act={act} pick={pick} draft={draft} setDraft={setDraft} />}
          </div>
        </>
      )}
    </aside>
  );
}
