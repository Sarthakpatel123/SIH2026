import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { CLOSURE_WAIT_MIN, DURATIONS, fmtDuration, fmtKm, stationName } from "../lib/network";

/** Stretches of line where a storm, a landslide or a cable theft can close
 *  several sections at once, in a row or here and there. Each section closes
 *  in both directions and stays closed until reopened. */
export default function DisruptionAreas({ areas, topo, live, act, focusOn }) {
  const [open, setOpen] = useState(null);
  // duration: expected minutes, or "" when nobody knows how long it will take.
  const [form, setForm] = useState({ action: "flood", count: 3, pattern: "continuous", duration: "" });
  // The open area is drawn on the map; take it off when this list goes away.
  const openRef = useRef(null);
  openRef.current = open;
  useEffect(() => () => {
    if (openRef.current) focusOn({ type: "disruption", id: null });
  }, [focusOn]);
  if (!areas.length) return null;
  const closedIn = (a) => (live?.disasters || [])
    .filter((d) => d.active && !d.shadow_of && a.edges.includes(d.edge_id)).length;
  const set = (key) => (e) => {
    const v = e.target.value;
    setForm((f) => ({ ...f, [key]: key === "count" ? Number(v) : v }));
  };
  const minutes = form.duration === "" ? null : Number(form.duration);

  return (
    <section className="block">
      <h3>Disruption areas</h3>
      <p className="muted">
        Stretches of line where several sections can be closed at once, in a row or here and there, each in both
        directions. They stay closed until you reopen them.{" "}
        {minutes === null
          ? "With no known reopening time, trains heading for them take another route at once, and a train already "
            + `at one waits up to ${CLOSURE_WAIT_MIN} min, then turns back or goes round.`
          : "Trains wait for them where that is quicker than another route."}
      </p>
      <ul className="area-list">
        {areas.map((a) => {
          const isOpen = open === a.id;
          const n = closedIn(a);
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
                  {a.edges.length} sections, {fmtKm(a.km)}{n ? `; ${n} closed` : ""}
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
                        <option value="">Not known</option>
                        {DURATIONS.map((m) => <option key={m} value={m}>{fmtDuration(m)}</option>)}
                      </select>
                    </label>
                  </div>
                  <div className="actions">
                    <button
                      type="button"
                      className="btn btn-danger-solid"
                      onClick={() => act(
                        () => api.disruptArea(a.id, form.pattern, count, form.action, minutes),
                        (r) => (r?.ok === false
                          ? r.error || "Nothing was closed."
                          : `${r.edges.length} section${r.edges.length > 1 ? "s" : ""} closed in ${a.name}.`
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
