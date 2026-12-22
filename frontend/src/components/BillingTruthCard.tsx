export interface TruthRow {
  label: string;
  value: string;
  pending?: boolean;
}

interface BillingTruthProps {
  rows: TruthRow[];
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
        {rows.map((row) => (
          <div key={row.label} className="truthItem">
            <span>
              {row.label}
              {row.pending && <em className="pendingTag" style={{ fontStyle: "normal" }}>Pending</em>}
            </span>
            <strong style={row.pending ? { opacity: 0.78 } : undefined}>{row.value}</strong>
          </div>
        ))}
      </div>
      <p className="cardNote">Updates live as you resolve conflicts or edit terms below.</p>
    </section>
  );
}
