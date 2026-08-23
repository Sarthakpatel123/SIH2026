export default function PunctualityGauge({ value = null, sampleSize = 0 }) {
  const valid = value != null;
  const v = valid ? Math.max(0, Math.min(100, Number(value))) : 0;
  const circumference = 2 * Math.PI * 42;
  const dash = circumference * (v / 100);
  return (
    <div className="gauge-card card">
      <div className="section-kicker">PUBLIC PERFORMANCE</div>
      <div className="gauge-wrap">
        <svg viewBox="0 0 110 110" className="gauge-svg">
          <circle cx="55" cy="55" r="42" className="gauge-track" />
          <circle cx="55" cy="55" r="42" className="gauge-value" strokeDasharray={`${dash} ${circumference}`} />
        </svg>
        <div className="gauge-center">
          <strong>{valid ? `${v.toFixed(0)}%` : "N/A"}</strong>
          <span>{valid ? "ON TIME" : "NO DATA"}</span>
        </div>
      </div>
      <div className="gauge-note">{valid ? `Arrivals against timetable · ${sampleSize} completed` : "No completed scheduled arrivals yet"}</div>
    </div>
  );
}
