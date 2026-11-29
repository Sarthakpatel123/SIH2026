import { ChevronLeft } from "lucide-react";
import Overview from "../panels/Overview";
import Fleet from "../panels/Fleet";
import Plan from "../panels/Plan";
import StationDetail from "../panels/StationDetail";
import TrainDetail from "../panels/TrainDetail";
import TrackDetail from "../panels/TrackDetail";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "trains", label: "Trains" },
  { id: "plan", label: "Plan" },
];

export default function Inspector(props) {
  const { topo, meta, live, selection, select, pick, focusOn, tab, setTab, act, draft, setDraft } = props;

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
    }
  }

  return (
    <aside className="inspector" aria-label="Details and controls">
      {detail ? (
        <>
          <div className="inspector-head">
            <button type="button" className="back-btn" onClick={() => select(null)}>
              <ChevronLeft size={16} aria-hidden="true" /> {TABS.find((t) => t.id === tab)?.label || "Overview"}
            </button>
          </div>
          <div className="inspector-body">{detail}</div>
        </>
      ) : (
        <>
          <div className="tabs" role="tablist" aria-label="Control panels">
            {TABS.map((t) => (
              <button key={t.id} type="button" role="tab" id={`tab-${t.id}`} aria-selected={tab === t.id}
                aria-controls="inspector-panel" className="tab" onClick={() => setTab(t.id)}>
                {t.label}
                {t.id === "trains" && live?.trains ? <span className="tab-count">{live.trains.filter((x) => x.status !== "completed").length}</span> : null}
              </button>
            ))}
          </div>
          <div className="inspector-body" role="tabpanel" id="inspector-panel" aria-labelledby={`tab-${tab}`}>
            {tab === "overview" && <Overview topo={topo} meta={meta} live={live} pick={pick} act={act} />}
            {tab === "trains" && <Fleet topo={topo} live={live} pick={pick} />}
            {tab === "plan" && <Plan topo={topo} meta={meta} act={act} pick={pick} draft={draft} setDraft={setDraft} />}
          </div>
        </>
      )}
    </aside>
  );
}
