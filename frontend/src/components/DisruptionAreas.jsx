import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { fmtDuration, fmtKm, stationName } from "../lib/network";

const DURATIONS = [30, 60, 120, 240];

/** Stretches of line where a storm, a landslide or a cable theft can put
 *  several sections out of use at once: in a row or here and there, all
 *  lines or one line of double lines. They stay closed until reopened. */
export default function DisruptionAreas({ areas, topo, live, act, focusOn }) {
  const [open, setOpen] = useState(null);
  const [form, setForm] = useState({ action: "flood", count: 3, pattern: "continuous", lines: "both", duration: 60 });
  // The open area is drawn on the map; take it off when this list goes away.
  const openRef = useRef(null);
  openRef.current = open;
  useEffect(() => () => {
    if (openRef.current) focusOn({ type: "disruption", id: null });
  }, [focusOn]);
  if (!areas.length) return null;
  const closedIn = (a) => (live?.disasters || []).filter((d) => d.active && a.edges.includes(d.edge_id)).length;
  const set = (key) => (e) => {
    const v = e.target.value;
    setForm((f) => ({ ...f, [key]: key === "count" || key === "duration" ? Number(v) : v }));
  };

  return (
    <section className="block">
      <h3>Disruption areas</h3>
      <p className="muted">
        Stretches of line where several sections can be put out of use at once, in a row or here and there. Each
        stays closed until you reopen it.
      </p>
      <ul className="area-list">
        {areas.map((a) => {
          const isOpen = open === a.id;
          const n = closedIn(a);
          const first = a.stations[0];
          const last = a.stations[a.stations.length - 1];
          const count = Math.min(form.count, a.edges.length);
          return (
            <li key={a.id} className={isOpen ? "is-open" : ""}>
              <button
                type="button"
                className="area-head"
                aria-expanded={isOpen}
                onClick={() => {
                  setOpen(isOpen ? null : a.id);
                  focusOn({ type: "disruption", id: isOpen ? null : a.id });
                }}
              >
                <span className="area-name">{a.name}</span>
                <span className={n ? "is-danger" : "muted"}>
                  {a.edges.length} sections, {fmtKm(a.km)}{n ? `; ${n} out of use` : ""}
                </span>
              </button>
              {isOpen && (
                <div className="area-form">
                  <div className="area-fields">
                    <label>
                      <span>What</span>
                      <select value={form.action} onChange={set("action")}>
                        <option value="flood">Flood</option>
                        <option value="track_failure">Track failure</option>
                      </select>
                    </label>
                    <label>
                      <span>Sections</span>
                      <select value={count} onChange={set("count")}>
                        {Array.from({ length: Math.max(1, Math.min(6, a.edges.length) - 1) },
                          (_, i) => i + Math.min(2, a.edges.length)).map((k) => (
                          <option key={k} value={k}>{k}</option>
                        ))}
                      </select>
                    </label>
                    <label>
                      <span>Where</span>
                      <select value={form.pattern} onChange={set("pattern")}>
                        <option value="continuous">In a row</option>
                        <option value="scattered">Here and there</option>
                      </select>
                    </label>
                    <label>
                      <span>Expected to last</span>
                      <select value={form.duration} onChange={set("duration")}>
                        {DURATIONS.map((m) => <option key={m} value={m}>{fmtDuration(m)}</option>)}
                      </select>
                    </label>
                    {a.double && (
                      <label className="is-wide">
                        <span>Lines</span>
                        <select value={form.lines} onChange={set("lines")}>
                          <option value="both">All lines</option>
                          <option value="forward">Only the line towards {stationName(topo, last)}</option>
                          <option value="backward">Only the line towards {stationName(topo, first)}</option>
                        </select>
                      </label>
                    )}
                  </div>
                  <div className="actions">
                    <button
                      type="button"
                      className="btn btn-danger-solid"
                      onClick={() => act(
                        () => api.disruptArea(a.id, form.pattern, count, form.action, form.duration,
                          a.double ? form.lines : "both"),
                        (r) => (r?.ok === false
                          ? r.error || "Nothing was closed."
                          : `${r.edges.length} section${r.edges.length > 1 ? "s" : ""} out of use in ${a.name}.`
                            + (r.relief_train ? ` Relief train ${r.relief_train} is on its way from ${stationName(topo, r.relief_from)}.` : "")),
                      )}
                    >
                      {form.action === "flood" ? "Flood" : "Fail"} {count} section{count > 1 ? "s" : ""}
                    </button>
                    {n > 0 && (
                      <button type="button" className="btn btn-clear"
                        onClick={() => act(() => api.clearArea(a.id), `Reopened everything in ${a.name}.`)}>
                        Reopen all {n}
                      </button>
                    )}
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
