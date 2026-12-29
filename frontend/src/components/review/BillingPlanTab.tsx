"use client";

import { ReceiptIcon } from "@/components/layout/icons";
import { downloadFile, fmtCurrency } from "@/lib/format";
import type { DealAnalysisResponse } from "@/types/contract";

interface BillingPlanTabProps {
  deal: DealAnalysisResponse;
  onNotify: (msg: string) => void;
  onGoToTerms?: () => void;
}

export default function BillingPlanTab({ deal, onNotify, onGoToTerms }: BillingPlanTabProps) {
  const cfg = deal.billing_config;
  const totalAmount = cfg
    ? cfg.schedule.reduce((acc, r) => acc + Number(r.amount || 0), 0)
    : 0;

  return (
    <section className="card tabPanelEnter">
      <div className="cardHead" style={{ marginBottom: 14 }}>
        <div>
          <p className="sectionLabel">Schedule</p>
          <h2>{cfg ? `${cfg.billing_cycle.replace("_", " ")} billing plan` : "Billing plan"}</h2>
        </div>
        {cfg && (
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span className="badge success">{fmtCurrency(totalAmount, cfg.currency)}</span>
            <button
              className="ghostBtn small"
              onClick={() => {
                const csv = [
                  "period_index,label,amount,currency,payment_terms_days",
                  ...cfg.schedule.map(
                    (r) =>
                      `${r.period_index},"${r.label}",${r.amount},${r.currency},${r.payment_terms_days}`,
                  ),
                ].join("\n");
                downloadFile(`${cfg.deal_id}-billing-schedule.csv`, csv, "text/csv");
                onNotify("Downloaded CSV.");
              }}
            >
              Download CSV
            </button>
          </div>
        )}
      </div>

      {cfg ? (
        <div className="tableScroll">
          <table className="dataTable">
            <thead>
              <tr>
                <th>#</th>
                <th>Invoice</th>
                <th className="right">Amount</th>
                <th className="right">Terms</th>
              </tr>
            </thead>
            <tbody>
              {cfg.schedule.map((row) => (
                <tr key={row.period_index}>
                  <td>{row.period_index}</td>
                  <td>{row.label}</td>
                  <td className="right">
                    <strong>{fmtCurrency(Number(row.amount), row.currency)}</strong>
                  </td>
                  <td className="right">
                    <span className="sourceChip">Net {row.payment_terms_days}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="emptyState">
          <span className="emptyIcon">
            <ReceiptIcon size={20} />
          </span>
          <strong>No billing plan yet</strong>
          <p>Approve this deal to generate its invoice schedule.</p>
          {onGoToTerms && (
            <button className="ghostBtn small" onClick={onGoToTerms}>
              Review Terms
            </button>
          )}
        </div>
      )}
    </section>
  );
}
