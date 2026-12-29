"use client";

import { AlertIcon, CheckIcon, HistoryIcon } from "@/components/layout/icons";
import type { AuditChainStatus } from "@/hooks/useDealWorkspace";
import { downloadFile } from "@/lib/format";
import type { AuditEntry, DealAnalysisResponse } from "@/types/contract";

interface AuditHistoryTabProps {
  deal: DealAnalysisResponse;
  auditLogs: AuditEntry[];
  chainStatus: AuditChainStatus | null;
  onVerifyChain: () => void;
  onNotify: (msg: string) => void;
}

export default function AuditHistoryTab({
  deal,
  auditLogs,
  chainStatus,
  onVerifyChain,
  onNotify,
}: AuditHistoryTabProps) {
  return (
    <section className="card tabPanelEnter">
      <div className="cardHead" style={{ marginBottom: 10 }}>
        <div>
          <p className="sectionLabel">Audit ledger</p>
          <h2>History</h2>
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <button className="ghostBtn small" onClick={onVerifyChain}>
            Verify chain
          </button>
          <button
            className="ghostBtn small"
            onClick={() => {
              const packet = {
                deal_id: deal.deal_id,
                status: deal.status,
                exported_at: new Date().toISOString(),
                resolved_terms: deal.validation.resolved_terms,
                conflicts: deal.validation.conflicts,
                validation_issues: deal.validation.issues,
                billing_config: deal.billing_config,
                audit_chain: chainStatus,
                audit_trail: auditLogs,
              };
              downloadFile(
                `${deal.deal_id}-audit-report.json`,
                JSON.stringify(packet, null, 2),
                "application/json",
              );
              onNotify("Downloaded audit report JSON.");
            }}
          >
            Export JSON
          </button>
        </div>
      </div>

      {chainStatus && (
        <div
          className={chainStatus.valid ? "bannerAlert info" : "bannerAlert danger"}
          role={chainStatus.valid ? "status" : "alert"}
          style={{ margin: "0 0 10px" }}
        >
          {chainStatus.valid ? <CheckIcon size={14} /> : <AlertIcon size={14} />}
          <span>
            <strong>{chainStatus.valid ? "SHA-256 verified" : "Chain broken"}</strong>{" "}
            · {chainStatus.entries_checked} entries · <code>{chainStatus.head_hash.slice(0, 14)}…</code>
          </span>
        </div>
      )}

      {auditLogs.length === 0 ? (
        <div className="emptyState">
          <span className="emptyIcon">
            <HistoryIcon size={20} />
          </span>
          <strong>No events yet</strong>
          <p>Conflict overrides and approvals will appear here.</p>
        </div>
      ) : (
        <div className="timeline">
          {auditLogs.map((log, i) => (
            <div key={`${log.created_at}-${i}`} className="timelineRow">
              <span className={i === 0 ? "timelineDot" : "timelineDot muted"} />
              <div>
                <strong>{log.action}</strong>
                <span>
                  {log.actor}
                  {log.field_name
                    ? ` · ${log.field_name}: ${String(log.old_value)} → ${String(log.new_value)}`
                    : log.note
                    ? ` · ${log.note}`
                    : ""}
                </span>
              </div>
              <span className="sourceChip">
                {new Date(log.created_at).toLocaleTimeString()}
              </span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
