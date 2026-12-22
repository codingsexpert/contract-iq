interface BillingTruthProps {
  rows: Array<[string, string]>;
  badgeText: string;
  badgeTone: "success" | "warning" | "danger";
}

export default function BillingTruthCard({ rows, badgeText, badgeTone }: BillingTruthProps) {
  return (
    <section className="card truthCard">
      <div className="cardHead">
        <div>
          <p className="sectionLabel">Final billing truth</p>
          <h2>What finance will actually bill</h2>
        </div>
        <span className={`badge ${badgeTone}`}>{badgeText}</span>
      </div>
      <div className="truthGrid">
        {rows.map(([label, value]) => (
          <div key={label} className="truthItem">
            <span>{label}</span>
            <strong>{value}</strong>
          </div>
        ))}
      </div>
      <p className="cardNote">Updates live as you resolve conflicts or edit terms below.</p>
    </section>
  );
}
