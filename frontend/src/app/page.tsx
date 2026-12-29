"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import Sidebar, { type PanelTab } from "@/components/layout/Sidebar";
import Topbar from "@/components/layout/Topbar";
import { AlertIcon, CheckIcon } from "@/components/layout/icons";
import ActiveDocCard from "@/components/review/ActiveDocCard";
import BillingTruthCard from "@/components/review/BillingTruthCard";
import ConflictCard from "@/components/review/ConflictCard";
import LineItemsCard from "@/components/review/LineItemsCard";
import PdfViewer from "@/components/review/PdfViewer";
import VerifiedTerms from "@/components/review/VerifiedTerms";
import { useDealWorkspace } from "@/hooks/useDealWorkspace";
import { useKeyboardNav } from "@/hooks/useKeyboardNav";
import {
  buildDocSnapshot,
  buildLineItemsForDoc,
  findFirstDocEvidence,
} from "@/lib/deal-helpers";

const TabFallback = () => (
  <section className="card">
    <p className="cardNote" style={{ margin: 0 }}>
      Loading module...
    </p>
  </section>
);

// Lazy-load secondary tabs so the default Terms workspace ships minimal JS
const BillingPlanTab = dynamic(() => import("@/components/review/BillingPlanTab"), {
  loading: TabFallback,
});
const ExportJsonTab = dynamic(() => import("@/components/review/ExportJsonTab"), {
  loading: TabFallback,
});
const AuditHistoryTab = dynamic(() => import("@/components/review/AuditHistoryTab"), {
  loading: TabFallback,
});
const FinanceToolsPanel = dynamic(() => import("@/components/finance/FinanceToolsPanel"), {
  loading: TabFallback,
});
const AiCopilotPanel = dynamic(() => import("@/components/ai/AiCopilotPanel"), {
  loading: TabFallback,
});

export default function Page() {
  const ws = useDealWorkspace();
  const { deal, activeTab, setActiveTab, uiConflicts, resolved, resolvedCount, allResolved } = ws;

  const [docScopeMode, setDocScopeMode] = useState<"all" | "doc">("all");
  const conflictIds = useMemo(() => uiConflicts.map((c) => c.id), [uiConflicts]);

  // Reset scope to full deal when switching to another deal
  useEffect(() => {
    setDocScopeMode("all");
  }, [deal?.deal_id]);

  const conflictFieldSet = useMemo(
    () => new Set(uiConflicts.map((c) => c.fieldName)),
    [uiConflicts],
  );

  const activeDocSnapshot = useMemo(
    () => buildDocSnapshot(deal, ws.activeDoc, ws.dealCurrency, conflictFieldSet),
    [deal, ws.activeDoc, ws.dealCurrency, conflictFieldSet],
  );

  const activeDocLineItems = useMemo(
    () => buildLineItemsForDoc(deal, ws.activeDoc),
    [deal, ws.activeDoc],
  );

  const docConflictIds = useMemo(() => {
    if (!deal || !ws.activeDoc) return new Set<string>();
    return new Set(
      deal.validation.conflicts
        .filter((c) => c.higher_doc_id === ws.activeDoc || c.lower_doc_id === ws.activeDoc)
        .map((c) => c.field_name),
    );
  }, [deal, ws.activeDoc]);

  const visibleConflicts = useMemo(
    () =>
      docScopeMode === "doc" && ws.activeDoc
        ? uiConflicts.filter((c) => docConflictIds.has(c.fieldName))
        : uiConflicts,
    [docScopeMode, ws.activeDoc, uiConflicts, docConflictIds],
  );

  const visibleVerifiedItems = useMemo(
    () =>
      docScopeMode === "doc" && ws.activeDoc
        ? ws.verifiedItems.filter((item) => item.sourceDocId === ws.activeDoc)
        : ws.verifiedItems,
    [docScopeMode, ws.activeDoc, ws.verifiedItems],
  );

  const displayedLineItems =
    docScopeMode === "doc"
      ? activeDocLineItems
      : activeDocLineItems.length > 0
      ? activeDocLineItems
      : ws.allLineItems;

  const lineItemsSourceLabel =
    activeDocLineItems.length > 0 && activeDocSnapshot
      ? activeDocSnapshot.docTitle
      : docScopeMode === "doc" && activeDocSnapshot
      ? activeDocSnapshot.docTitle
      : "Deal schedule";

  useKeyboardNav({
    conflictIds: activeTab === "terms" ? conflictIds : [],
    selectedConflictId: ws.selectedConflictId,
    onStepConflict: (id) => ws.jumpToConflict(id),
    onClearHighlight: () => {
      ws.setHighlight(null);
      ws.setHighlightLabel(null);
    },
  });

  const activeDealDocs = useMemo(
    () => (deal ? deal.documents.map((d) => d.source_doc_id) : []),
    [deal],
  );
  const sampleDealIds = useMemo(() => ws.samples.map((s) => s.deal_id), [ws.samples]);

  const customerName = String(deal?.validation.resolved_terms.customer_name ?? "");
  const vendorName = String(deal?.validation.resolved_terms.vendor_name ?? "");
  const issuesCount = deal?.validation.issues.length ?? 0;
  const openConflictCount = uiConflicts.length - resolvedCount;

  return (
    <div className="appShell">
      <Sidebar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        openConflictCount={openConflictCount}
        auditCount={ws.auditLogs.length}
      />
      <div className="main">
        <Topbar
          customerName={customerName}
          samples={ws.samples}
          activeDealId={deal?.deal_id ?? ""}
          isSampleDeal={ws.isSampleDeal}
          isLoadingDeal={ws.isLoadingDeal}
          isUploading={ws.isUploading}
          searchQuery={ws.searchQuery}
          onSearchChange={ws.setSearchQuery}
          onSelectSample={(id) => void ws.loadSample(id)}
          onUploadFiles={(files) => void ws.handleUploadFiles(files)}
        />

        {deal && (
          <div className="dealHeader">
            <div>
              <h1>{customerName || deal.deal_id}</h1>
              <div className="dealMetaRow">
                {vendorName && <span>{vendorName}</span>}
                <span className="metaDot" aria-hidden="true">·</span>
                <span>{deal.documents.length} doc{deal.documents.length === 1 ? "" : "s"}</span>
                <span className="metaDot" aria-hidden="true">·</span>
                <span>{ws.dealCurrency}</span>
              </div>
            </div>
            <span
              className={
                deal.status === "APPROVED" || (allResolved && issuesCount === 0)
                  ? "statusPill success"
                  : issuesCount > 0
                  ? "statusPill danger"
                  : "statusPill warning"
              }
            >
              {deal.status === "APPROVED"
                ? "Approved"
                : !allResolved
                ? `Needs review · ${uiConflicts.length - resolvedCount} conflicts`
                : issuesCount > 0
                ? `${issuesCount} issue${issuesCount === 1 ? "" : "s"} found`
                : "Ready to approve"}
            </span>
          </div>
        )}

        {ws.error && (
          <div className="bannerAlert danger" role="alert">
            <AlertIcon size={15} /> {ws.error}
          </div>
        )}

        {ws.isUploading && ws.uploadStage && (
          <div className="uploadProgressBanner" role="status" aria-live="polite">
            <div className="uploadProgressTop">
              <strong>{ws.uploadStage.label}</strong>
              <span className="sourceChip">{ws.uploadStage.pct}%</span>
            </div>
            <div className="progressBar" style={{ margin: 0 }}>
              <div
                className="progressFill"
                style={{ width: `${Math.min(100, Math.max(5, ws.uploadStage.pct))}%` }}
              />
            </div>
          </div>
        )}

        {(ws.isLoadingDeal || ws.isUploading) && !deal && !ws.uploadStage && (
          <div className="workspace" aria-busy="true" aria-label="Loading workspace">
            <div className="panel skeletonPanel">
              <div className="skeletonLine w40" />
              <div className="skeletonRow">
                <div className="skeletonBox" />
                <div className="skeletonBox" />
                <div className="skeletonBox" />
              </div>
              <div className="skeletonPage" />
            </div>
            <div className="reviewCol">
              <div className="card skeletonCard">
                <div className="skeletonLine w30" />
                <div className="skeletonGrid">
                  <div className="skeletonLine w80" />
                  <div className="skeletonLine w60" />
                  <div className="skeletonLine w70" />
                </div>
              </div>
              <div className="card skeletonCard">
                <div className="skeletonLine w40" />
                <div className="skeletonBox tall" />
                <div className="skeletonBox tall" />
              </div>
            </div>
          </div>
        )}

        {deal && (
          <div className="workspace">
            <PdfViewer
              apiUrl={ws.apiUrl}
              dealId={ws.isSampleDeal ? deal.deal_id : deal.thread_id}
              isSampleDeal={ws.isSampleDeal}
              documents={deal.documents}
              activeFilename={ws.activeDoc}
              activePage={ws.activePage}
              highlight={ws.highlight}
              highlightLabel={ws.highlightLabel}
              onSelectDocument={(fn) => {
                ws.setActiveDoc(fn);
                ws.setActivePage(1);
                const firstHit = findFirstDocEvidence(deal, fn);
                if (firstHit) {
                  ws.setHighlight(firstHit.ev);
                  ws.setHighlightLabel(firstHit.label);
                } else {
                  ws.setHighlight(null);
                  ws.setHighlightLabel(null);
                }
              }}
              onSelectPage={ws.setActivePage}
            />

            <section className="reviewCol">
              <div className="tabs" role="tablist">
                {(
                  [
                    ["terms", "Terms"],
                    ["billing", "Billing Plan"],
                    ["finance", "Finance & Ops"],
                    ["stripe", "Export JSON"],
                    ["ai", "AI Copilot"],
                    ["audit", `History (${ws.auditLogs.length})`],
                  ] as [PanelTab, string][]
                ).map(([id, label]) => (
                  <button
                    key={id}
                    role="tab"
                    aria-selected={activeTab === id}
                    className={activeTab === id ? "tab active" : "tab"}
                    onClick={() => setActiveTab(id)}
                  >
                    {label}
                  </button>
                ))}
              </div>

              {activeTab === "terms" && (
                <>
                  <BillingTruthCard
                    rows={ws.truthRows}
                    badgeText={
                      deal.status === "APPROVED"
                        ? "Approved"
                        : uiConflicts.length === 0 || allResolved
                        ? "Verified"
                        : `${resolvedCount} of ${uiConflicts.length} resolved`
                    }
                    badgeTone={
                      deal.status === "APPROVED" || allResolved
                        ? "success"
                        : issuesCount > 0
                        ? "danger"
                        : "warning"
                    }
                  />

                  {activeDocSnapshot && deal.documents.length > 1 && (
                    <ActiveDocCard
                      snapshot={activeDocSnapshot}
                      scopeMode={docScopeMode}
                      onScopeChange={setDocScopeMode}
                      onJumpToEvidence={ws.focusEvidence}
                    />
                  )}

                  {issuesCount > 0 && (
                    <section className="card">
                      <div className="cardHead" style={{ marginBottom: 10 }}>
                        <div>
                          <p className="sectionLabel">Validation checks</p>
                          <h2>
                            {issuesCount} issue{issuesCount === 1 ? "" : "s"} detected
                          </h2>
                        </div>
                        <span className="badge danger">Action needed</span>
                      </div>
                      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                        {deal.validation.issues.map((issue, idx) => (
                          <div key={`${issue.rule}-${idx}`} className="issueRow">
                            <strong>[{issue.severity}]</strong> {issue.message}
                          </div>
                        ))}
                      </div>
                    </section>
                  )}

                  {visibleConflicts.length > 0 && (
                    <section className="card">
                      <div className="cardHead">
                        <div>
                          <p className="sectionLabel">
                            Resolve conflicts
                            {docScopeMode === "doc" && activeDocSnapshot
                              ? ` · ${activeDocSnapshot.docTitle}`
                              : ""}
                          </p>
                          <h2>
                            {resolvedCount} of {uiConflicts.length} resolved
                          </h2>
                        </div>
                        <button className="textBtn" onClick={ws.acceptAll}>
                          Accept all suggestions
                        </button>
                      </div>
                      <div className="progressBar">
                        <div
                          className={allResolved ? "progressFill done" : "progressFill"}
                          style={{ width: `${(resolvedCount / uiConflicts.length) * 100}%` }}
                        />
                      </div>
                      <div className="conflictList">
                        {visibleConflicts.map((conflict) => (
                          <ConflictCard
                            key={conflict.id}
                            conflict={conflict}
                            choice={ws.choices[conflict.id] ?? "high"}
                            customValue={ws.overrides[conflict.fieldName]}
                            resolved={Boolean(resolved[conflict.id])}
                            active={ws.selectedConflictId === conflict.id}
                            onSelect={() => ws.jumpToConflict(conflict.id)}
                            onChoice={(optionId) => {
                              ws.setChoices((prev) => ({ ...prev, [conflict.id]: optionId }));
                              ws.setOverrides((prev) => {
                                const next = { ...prev };
                                delete next[conflict.fieldName];
                                return next;
                              });
                            }}
                            onAcceptSuggestion={() => {
                              ws.setChoices((prev) => ({ ...prev, [conflict.id]: "high" }));
                              ws.setOverrides((prev) => {
                                const next = { ...prev };
                                delete next[conflict.fieldName];
                                return next;
                              });
                              ws.setResolved((prev) => ({ ...prev, [conflict.id]: true }));
                              ws.appendLocalAudit({
                                action: "RESOLVED",
                                field_name: conflict.fieldName,
                                old_value: conflict.options[0].value,
                                new_value: conflict.options[1].value,
                                note: "Accepted suggested override.",
                              });
                            }}
                            onConfirm={() => {
                              const picked =
                                conflict.options.find(
                                  (o) => o.id === (ws.choices[conflict.id] ?? "high"),
                                ) ?? conflict.options[1];
                              ws.setResolved((prev) => ({ ...prev, [conflict.id]: true }));
                              ws.appendLocalAudit({
                                action: "RESOLVED",
                                field_name: conflict.fieldName,
                                old_value: conflict.options[0].value,
                                new_value: picked.value,
                                note: `Confirmed ${picked.source}.`,
                              });
                            }}
                            onSaveCustom={(customVal) => {
                              ws.setChoices((prev) => ({ ...prev, [conflict.id]: "custom" }));
                              ws.setOverrides((prev) => ({
                                ...prev,
                                [conflict.fieldName]: customVal,
                              }));
                              ws.setResolved((prev) => ({ ...prev, [conflict.id]: true }));
                              ws.appendLocalAudit({
                                action: "EDIT",
                                field_name: conflict.fieldName,
                                old_value: conflict.options[1].value,
                                new_value: customVal,
                                note: "Manual override entered during conflict review.",
                              });
                              ws.notify(`Saved custom value for ${conflict.title}.`);
                            }}
                            onReopen={() =>
                              ws.setResolved((prev) => ({ ...prev, [conflict.id]: false }))
                            }
                          />
                        ))}
                      </div>
                    </section>
                  )}

                  <VerifiedTerms
                    items={visibleVerifiedItems}
                    overrides={ws.overrides}
                    activeDocId={deal.documents.length > 1 ? ws.activeDoc : undefined}
                    title={
                      docScopeMode === "doc" && activeDocSnapshot
                        ? `Extracted from ${activeDocSnapshot.docTitle}`
                        : "Agreed across documents"
                    }
                    onOverrideChange={(k, v) => ws.setOverrides((prev) => ({ ...prev, [k]: v }))}
                    onJumpToEvidence={ws.focusEvidence}
                  />

                  <LineItemsCard
                    items={displayedLineItems}
                    currency={ws.dealCurrency}
                    statedTotal={
                      activeDocLineItems.length > 0 && docScopeMode === "doc"
                        ? null
                        : ws.statedLineTotal
                    }
                    sourceLabel={lineItemsSourceLabel}
                    emptyMessage={
                      docScopeMode === "doc" && activeDocSnapshot
                        ? `No pricing table extracted from ${activeDocSnapshot.docTitle} (${activeDocSnapshot.sourceDocId}).`
                        : undefined
                    }
                    onJumpToEvidence={ws.focusEvidence}
                  />
                </>
              )}

              {activeTab === "billing" && (
                <BillingPlanTab
                  deal={deal}
                  onNotify={ws.notify}
                  onGoToTerms={() => setActiveTab("terms")}
                />
              )}

              {activeTab === "stripe" && (
                <ExportJsonTab
                  deal={deal}
                  onNotify={ws.notify}
                  onGoToTerms={() => setActiveTab("terms")}
                />
              )}

              {activeTab === "finance" && (
                <FinanceToolsPanel
                  apiUrl={ws.apiUrl}
                  dealId={deal.deal_id}
                  currency={ws.dealCurrency}
                  onNotify={ws.notify}
                />
              )}

              {activeTab === "ai" && (
                <AiCopilotPanel
                  apiUrl={ws.apiUrl}
                  dealId={deal.deal_id}
                  insightsVersion={ws.insightsVersion}
                  activeDealDocs={activeDealDocs}
                  sampleDealIds={sampleDealIds}
                  onJumpToCitation={ws.focusEvidence}
                  onJumpCrossDeal={(targetDealId, ev, label) => {
                    void ws.loadSample(targetDealId, {
                      keepTab: true,
                      focusEvidence: { ev, label },
                    });
                    ws.notify(`Switched to ${targetDealId} & highlighted clause.`);
                  }}
                  onOpenFinanceTab={() => setActiveTab("finance")}
                  onNotify={ws.notify}
                />
              )}

              {activeTab === "audit" && (
                <AuditHistoryTab
                  deal={deal}
                  auditLogs={ws.auditLogs}
                  chainStatus={ws.chainStatus}
                  onVerifyChain={() => void ws.verifyAuditChain()}
                  onNotify={ws.notify}
                />
              )}

              {deal.status === "APPROVED" && deal.billing_config && activeTab === "terms" && (
                <section className="successBox">
                  <span className="successIcon">
                    <CheckIcon size={18} />
                  </span>
                  <div>
                    <strong>Billing plan generated</strong>
                    <p>
                      {deal.billing_config.schedule.length} invoice(s) ready for{" "}
                      {deal.billing_config.customer_name}. Approver: {deal.billing_config.approved_by}
                    </p>
                    <div className="successActions">
                      <button className="smallPrimaryBtn" onClick={() => setActiveTab("billing")}>
                        View Billing Plan
                      </button>
                      <button className="ghostBtn small" onClick={() => setActiveTab("stripe")}>
                        Export JSON
                      </button>
                    </div>
                  </div>
                </section>
              )}

              <div className="stickyFooter">
                <span className="footerProgress">
                  {ws.isAlreadyApproved
                    ? `Approved by ${deal.billing_config?.approved_by ?? ws.email}`
                    : ws.isAlreadyRejected
                    ? "Deal rejected"
                    : deal.status === "APPROVED"
                    ? "Changes detected — re-approve to update billing plan"
                    : allResolved
                    ? "All conflicts resolved"
                    : `Resolve ${uiConflicts.length - resolvedCount} more to approve`}
                </span>
                <input
                  className="emailInput"
                  value={ws.email}
                  onChange={(e) => ws.setEmail(e.target.value)}
                  disabled={ws.isAlreadyApproved}
                  aria-label="Approver email"
                />
                <button
                  className="ghostBtn"
                  disabled={ws.isSubmittingDecision || ws.isAlreadyRejected}
                  onClick={() => void ws.submitDecision("REJECT")}
                >
                  {ws.isAlreadyRejected ? "Rejected" : "Reject"}
                </button>
                <button
                  className={`approveBtn${ws.isAlreadyApproved ? " isApproved" : ""}`}
                  disabled={ws.isSubmittingDecision || !allResolved || ws.isAlreadyApproved}
                  onClick={() => void ws.submitDecision("APPROVE")}
                  title={
                    ws.isAlreadyApproved
                      ? "Already approved — edit a term to re-approve"
                      : allResolved
                      ? "Approve and generate"
                      : "Resolve all conflicts first"
                  }
                >
                  {ws.isAlreadyApproved ? (
                    <>
                      <CheckIcon size={14} /> Approved
                    </>
                  ) : ws.isSubmittingDecision ? (
                    "Saving..."
                  ) : deal.status === "APPROVED" ? (
                    "Re-Approve Changes"
                  ) : (
                    "Approve & Generate"
                  )}
                </button>
              </div>
            </section>
          </div>
        )}
      </div>

      {ws.toast && (
        <div className="toast" role="status">
          <CheckIcon size={14} /> {ws.toast}
        </div>
      )}
    </div>
  );
}
