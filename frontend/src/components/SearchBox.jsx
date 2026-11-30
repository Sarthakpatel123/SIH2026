import { useMemo, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import { searchRegions, searchStations, searchTrains, searchZones } from "../lib/search";
import { zoneName, trainTypeLabel } from "../lib/network";

export default function SearchBox({ topo, trains, onPick }) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const inputRef = useRef(null);

  const results = useMemo(() => {
    const rs = searchRegions(topo, query).map((r) => ({ kind: "region", id: r.code, r }));
    const zs = searchZones(topo, query).map((z) => ({ kind: "zone", id: z.code, z }));
    const ts = searchTrains(trains, query).map((t) => ({ kind: "train", id: t.id, t }));
    const ss = searchStations(topo, query, 8 - rs.length - zs.length - ts.length).map((s) => ({ kind: "station", id: s.id, s }));
    return [...rs, ...zs, ...ts, ...ss];
  }, [topo, trains, query]);

  const pick = (r) => {
    onPick({ type: r.kind, id: r.id });
    setQuery("");
    setOpen(false);
    inputRef.current?.blur();
  };

  const onKeyDown = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(results.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(0, i - 1)); }
    else if (e.key === "Enter" && results[active]) { e.preventDefault(); pick(results[active]); }
    else if (e.key === "Escape") { setQuery(""); setOpen(false); }
  };

  const showList = open && query.trim().length >= 2;

  return (
    <div className="search" role="search">
      <label className="search-field">
        <Search size={16} aria-hidden="true" />
        <span className="sr-only">Find a station, train or zone</span>
        <input
          ref={inputRef}
          value={query}
          placeholder="Find a station, code, train or zone"
          onChange={(e) => { setQuery(e.target.value); setOpen(true); setActive(0); }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={onKeyDown}
          role="combobox"
          aria-expanded={showList}
          aria-controls="search-results"
          aria-autocomplete="list"
          disabled={!topo}
        />
        {query && (
          <button type="button" className="search-clear" onClick={() => setQuery("")} aria-label="Clear search">
            <X size={14} />
          </button>
        )}
      </label>
      {showList && (
        <ul id="search-results" className="search-results" role="listbox">
          {results.length === 0 && <li className="search-empty">No station, train or zone matches “{query.trim()}”.</li>}
          {results.map((r, i) => (
            <li
              key={`${r.kind}-${r.id}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? "is-active" : ""}
              onMouseDown={(e) => { e.preventDefault(); pick(r); }}
              onMouseEnter={() => setActive(i)}
            >
              {r.kind === "region" ? (
                <>
                  <span className="result-main">{r.r.title} region</span>
                  <span className="result-meta">Simulation region, {r.r.zones.join(" and ")}</span>
                </>
              ) : r.kind === "zone" ? (
                <>
                  <span className="result-main"><span className="result-zone">{r.z.code}</span>{r.z.name}</span>
                  <span className="result-meta">Railway zone, {r.z.hq}</span>
                </>
              ) : r.kind === "station" ? (
                <>
                  <span className="result-main">{r.s.name}</span>
                  <span className="result-meta">{[r.s.ref, zoneName(r.s.zone)].filter(Boolean).join(", ")}</span>
                </>
              ) : (
                <>
                  <span className="result-main"><i className={`dot dot-${r.t.type}`} aria-hidden="true" />{r.t.service_id || r.t.id}</span>
                  <span className="result-meta">{trainTypeLabel(r.t.type)} train</span>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
