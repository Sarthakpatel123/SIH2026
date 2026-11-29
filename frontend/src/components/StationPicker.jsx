import { useMemo, useState } from "react";
import { searchStations } from "../lib/search";

/** Text field that resolves to one station id. */
export default function StationPicker({ topo, label, value, onChange, id }) {
  const station = value ? topo?.stationById.get(value) : null;
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const results = useMemo(() => searchStations(topo, query, 6), [topo, query]);

  return (
    <div className="field picker">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        value={open ? query : station ? `${station.name}${station.ref ? ` (${station.ref})` : ""}` : query}
        placeholder="Type a station name or code"
        onFocus={() => { setOpen(true); setQuery(""); }}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
        autoComplete="off"
      />
      {open && query.trim().length >= 2 && (
        <ul className="picker-results" role="listbox">
          {results.length === 0 && <li className="search-empty">No match.</li>}
          {results.map((s) => (
            <li key={s.id} role="option" aria-selected={s.id === value}
              onMouseDown={(e) => { e.preventDefault(); onChange(s.id); setOpen(false); setQuery(""); }}>
              <span className="result-main">{s.name}</span>
              {s.ref && <span className="result-meta">{s.ref}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
