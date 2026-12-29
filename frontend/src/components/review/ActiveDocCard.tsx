"use client";

import type { ActiveDocSnapshot } from "@/lib/deal-helpers";
import type { ClauseEvidence } from "@/types/contract";

interface ActiveDocCardProps {
  snapshot: ActiveDocSnapshot;
  scopeMode: "all" | "doc";
  onScopeChange: (mode: "all" | "doc") => void;
  onJumpToEvidence: (ev: ClauseEvidence | null, label: string) => void;
}

export default function ActiveDocCard({
  snapshot,
  scopeMode,
  onScopeChange,
  onJumpToEvidence,
}: ActiveDocCardProps) {
  return (
    <section className="card activeDocCard" aria-live="polite">
      <div className="activeDocHead">
        <div className="activeDocTitleWrap">
          <span className="docRank activeDocRank">{snapshot.rank}</span>
          <div style={{ minWidth: 0 }}>
            <div className="activeDocTitleRow">
              <strong>{snapshot.docTitle}</strong>
              <span className="badge accent">{snapshot.roleLabel}</span>
            </div>
            <span className="activeDocMeta">
              {snapshot.sourceDocId} · {snapshot.terms.length} terms · {snapshot.lineItemCount} items
              {snapshot.conflictCount > 0 ? ` · ${snapshot.conflictCount} conflicts` : ""}
            </span>
          </div>
        </div>
        <div className="docScopeToggle" role="group" aria-label="Right panel scope">
          <button
            className={scopeMode === "all" ? "docScopeBtn active" : "docScopeBtn"}
            onClick={() => onScopeChange("all")}
          >
            All deal
          </button>
          <button
            className={scopeMode === "doc" ? "docScopeBtn active" : "docScopeBtn"}
            onClick={() => onScopeChange("doc")}
          >
            This PDF
          </button>
        </div>
      </div>

      {snapshot.terms.length > 0 ? (
        <div className="activeDocTerms">
          {snapshot.terms.map((t) => (
            <button
              key={t.key}
              className={t.isConflict ? "activeDocChip conflict" : "activeDocChip"}
              onClick={() => onJumpToEvidence(t.evidence, t.label)}
              title={`Highlight ${t.label} in ${snapshot.docTitle}`}
            >
              <span className="activeDocChipLabel">{t.label}</span>
              <span className="activeDocChipVal">{t.value}</span>
            </button>
          ))}
        </div>
      ) : (
        <p className="cardNote" style={{ marginTop: 8 }}>
          No structured commercial terms extracted from this document.
        </p>
      )}
    </section>
  );
}
