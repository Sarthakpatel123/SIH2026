import { useMemo, useState } from "react";
import { searchStations } from "../lib/search";

/** Text field that resolves to one station id. Type a name or code, then
 *  pick with the mouse or with the arrow keys and Enter, as in the search box. */
export default function StationPicker({ topo, label, value, onChange, id }) {
  const station = value ? topo?.stationById.get(value) : null;
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const results = useMemo(() => searchStations(topo, query, 6), [topo, query]);
  const showList = open && query.trim().length >= 2;

  const choose = (s) => {
    onChange(s.id);
    setOpen(false);
    setQuery("");
  };

  const onKeyDown = (e) => {
    if (!showList) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(results.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(0, i - 1)); }
    else if (e.key === "Enter" && results[active]) { e.preventDefault(); choose(results[active]); }
    else if (e.key === "Escape") { setOpen(false); setQuery(""); }
  };

  return (
    <div className="field picker">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        value={open ? query : station ? `${station.name}${station.ref ? ` (${station.ref})` : ""}` : query}
        placeholder="Type a station name or code"
        onFocus={() => { setOpen(true); setQuery(""); setActive(0); }}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onChange={(e) => { setQuery(e.target.value); setOpen(true); setActive(0); }}
        onKeyDown={onKeyDown}
        role="combobox"
        aria-expanded={showList}
        aria-controls={`${id}-results`}
        aria-autocomplete="list"
        autoComplete="off"
      />
      {showList && (
        <ul id={`${id}-results`} className="picker-results" role="listbox">
          {results.length === 0 && <li className="search-empty">No match.</li>}
          {results.map((s, i) => (
            <li key={s.id} role="option" aria-selected={i === active}
              className={i === active ? "is-active" : ""}
              onMouseEnter={() => setActive(i)}
              onMouseDown={(e) => { e.preventDefault(); choose(s); }}>
              <span className="result-main">{s.name}</span>
              {s.ref && <span className="result-meta">{s.ref}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
