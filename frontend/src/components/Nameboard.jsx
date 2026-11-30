/** Indian Railways platform nameboard: Hindi above English, black on yellow. */
export default function Nameboard({ station }) {
  return (
    <div className="nameboard">
      {station.name_hi && <p className="nb-hi" lang="hi">{station.name_hi}</p>}
      <h2 className="nb-en">{station.name}</h2>
    </div>
  );
}
