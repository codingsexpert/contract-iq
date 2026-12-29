"use client";

import { toneForLevel } from "@/lib/format";
import type {
  AnomalyReport,
  CalibrationSummary,
  FeedbackStats,
  SemanticDiffReport,
} from "@/types/contract";

interface RisksTabProps {
  calibration: CalibrationSummary | null;
  anomalies: AnomalyReport | null;
  diffReport: SemanticDiffReport | null;
  feedback: FeedbackStats | null;
  isLoading: boolean;
}

export function RisksTab({
  calibration,
  anomalies,
  diffReport,
  feedback,
  isLoading,
}: RisksTabProps) {
  return (
    <>
      <section className="card">
        <div className="cardHead" style={{ marginBottom: 10 }}>
          <div>
            <p className="sectionLabel">Calibration</p>
            <h2>Reliability</h2>
          </div>
          {feedback && (
            <span className={feedback.active_few_shot_enabled ? "badge success" : "badge neutral"}>
              {feedback.total_examples} learned
            </span>
          )}
        </div>
        {isLoading && !calibration ? (
          <p className="cardNote">Loading...</p>
        ) : calibration ? (
          <div className="aiStatGrid">
            <div className="aiStat">
              <span>Auto-Pass</span>
              <strong>{calibration.auto_pass_count}</strong>
            </div>
            <div className="aiStat">
              <span>Spot-Check</span>
              <strong>{calibration.spot_check_count}</strong>
            </div>
            <div className="aiStat">
              <span>Review</span>
              <strong>{calibration.needs_review_count}</strong>
            </div>
            <div className="aiStat">
              <span>Brier / ECE</span>
              <strong>
                {calibration.brier_score.toFixed(2)} / {calibration.ece.toFixed(2)}
              </strong>
            </div>
          </div>
        ) : (
          <p className="cardNote">Unavailable.</p>
        )}
      </section>

      <section className="card">
        <div className="cardHead" style={{ marginBottom: 10 }}>
          <div>
            <p className="sectionLabel">MAD outliers</p>
            <h2>Anomalies</h2>
          </div>
          {anomalies && (
            <span
              className={`badge ${
                anomalies.overall_anomaly_score >= 0.45
                  ? "danger"
                  : anomalies.overall_anomaly_score > 0
                  ? "warning"
                  : "success"
              }`}
            >
              Score {anomalies.overall_anomaly_score.toFixed(2)}
            </span>
          )}
        </div>
        {anomalies && anomalies.findings.length > 0 ? (
          <div className="aiList">
            {anomalies.findings.map((f, idx) => (
              <div key={`${f.field_name}-${idx}`} className="aiRowCard">
                <div className="aiRowHead">
                  <strong>{f.field_name.replace(/_/g, " ")}</strong>
                  <span className={`badge ${toneForLevel(f.severity)}`}>{f.severity}</span>
                </div>
                <p>{f.reason}</p>
                <span className="sourceChip">
                  method: {f.method} · z={f.modified_z_score.toFixed(2)}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="cardNote">{anomalies?.summary ?? "No anomalies detected."}</p>
        )}
      </section>

      <section className="card">
        <div className="cardHead" style={{ marginBottom: 10 }}>
          <div>
            <p className="sectionLabel">Traps</p>
            <h2>Legal risks</h2>
          </div>
        </div>
        {diffReport && diffReport.risk_traps.length > 0 ? (
          <div className="aiList">
            {diffReport.risk_traps.map((t, idx) => (
              <div key={`${t.rule}-${idx}`} className="aiRowCard">
                <div className="aiRowHead">
                  <strong>{t.rule.replace(/_/g, " ")}</strong>
                  <span className={`badge ${toneForLevel(t.risk_level)}`}>{t.risk_level}</span>
                </div>
                <p>{t.explanation}</p>
              </div>
            ))}
          </div>
        ) : (
          <p className="cardNote">None flagged.</p>
        )}
      </section>
    </>
  );
}

export function ClauseDiffTab({ diffReport }: { diffReport: SemanticDiffReport | null }) {
  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 10 }}>
        <div>
          <p className="sectionLabel">Semantic clause redlining</p>
          <h2>Precedence diff</h2>
        </div>
        {diffReport && (
          <span className="sourceChip">{diffReport.documents_compared.length} docs</span>
        )}
      </div>
      {diffReport && diffReport.diff_items.length > 0 ? (
        <div className="aiList">
          {diffReport.diff_items.map((item, idx) => (
            <div key={`${item.topic}-${idx}`} className="aiRowCard">
              <div className="aiRowHead">
                <strong>{item.topic}</strong>
                <div style={{ display: "flex", gap: 6 }}>
                  <span className={`badge ${toneForLevel(item.status)}`}>{item.status}</span>
                  <span className="sourceChip">{Math.round(item.similarity * 100)}% sim</span>
                </div>
              </div>
              <p>{item.impact_note}</p>
              <div className="diffExcerpt">
                <span>{item.higher_doc_type.replace("_", " ")}:</span> {item.higher_excerpt}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <p className="cardNote">
          {diffReport?.summary ?? "Upload 2+ documents to compare clauses."}
        </p>
      )}
    </section>
  );
}
