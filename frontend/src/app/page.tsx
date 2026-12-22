"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  Clipboard,
  History,
  ListChecks,
  Loader2,
  ReceiptText,
  ShieldAlert,
} from "lucide-react";
import { ApprovalBar } from "@/components/ApprovalBar";
import { AuditPanel } from "@/components/AuditPanel";
import { BillingPanel } from "@/components/BillingPanel";
import { DealHeader } from "@/components/DealHeader";
import { PdfEvidenceViewer } from "@/components/PdfEvidenceViewer";
import { TermsPanel, type TermRow } from "@/components/TermsPanel";
import type {
  AuditEntry,
  ClauseEvidence,
  DealAnalysisResponse,
  SampleDealMeta,
} from "@/types/contract";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const GROUP_MAP: Record<string, TermRow["group"]> = {
  vendor_name: "Parties & Dates",
  customer_name: "Parties & Dates",
  effective_date: "Parties & Dates",
  end_date: "Parties & Dates",
  term_months: "Parties & Dates",
  currency: "Pricing & Revenue",
  billing_cycle: "Pricing & Revenue",
  payment_terms_days: "Pricing & Revenue",
  late_fee_percent: "Pricing & Revenue",
  total_contract_value: "Pricing & Revenue",
  annual_recurring_revenue: "Pricing & Revenue",
  minimum_annual_commitment: "Pricing & Revenue",
  auto_renew: "Renewal & Terms",
  renewal_notice_days: "Renewal & Terms",
};

const TERM_KEYS = Object.keys(GROUP_MAP) as (keyof typeof GROUP_MAP)[];

export default function ContractIQDashboard() {
  const [samples, setSamples] = useState<SampleDealMeta[]>([]);
  const [deal, setDeal] = useState<DealAnalysisResponse | null>(null);
  const [isSampleDeal, setIsSampleDeal] = useState(true);
  const [loading, setLoading] = useState(false);
  const [slowWake, setSlowWake] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const [activeDoc, setActiveDoc] = useState("");
  const [activePage, setActivePage] = useState(1);
  const [highlight, setHighlight] = useState<ClauseEvidence | null>(null);
  const [highlightLabel, setHighlightLabel] = useState<string | null>(null);

  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const [reviewer, setReviewer] = useState("mukesh@finance");
  const [rightTab, setRightTab] = useState<"terms" | "billing" | "stripe" | "audit">("terms");
  const [auditLogs, setAuditLogs] = useState<AuditEntry[]>([]);

  const notify = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((curr) => (curr === msg ? null : curr)), 2600);
  }, []);

  // Show friendly Cloud Run cold-start indicator if a request takes >2.5s
  useEffect(() => {
    if (!loading) {
      setSlowWake(false);
      return;
    }
    const timer = setTimeout(() => setSlowWake(true), 2500);
    return () => clearTimeout(timer);
  }, [loading]);

  const refreshAudit = useCallback(async (dealId: string) => {
    try {
      const r = await fetch(`${API_URL}/api/v1/deals/${encodeURIComponent(dealId)}/audit`);
      if (r.ok) setAuditLogs(await r.json());
    } catch {
      // ignore transient fetch errors
    }
  }, []);

  const loadSample = useCallback(
    async (dealId: string) => {
      setLoading(true);
      setError(null);
      setOverrides({});
      setRightTab("terms");
      try {
        const resp = await fetch(`${API_URL}/api/v1/samples/${encodeURIComponent(dealId)}/load`, {
          method: "POST",
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data: DealAnalysisResponse = await resp.json();
        setDeal(data);
        setIsSampleDeal(true);
        const firstDoc = data.documents[0];
        if (firstDoc) {
          setActiveDoc(firstDoc.source_doc_id);
          setActivePage(1);
          const firstField = firstDoc.payment_terms_days ?? firstDoc.customer_name;
          setHighlight(firstField?.evidence ?? null);
          setHighlightLabel(firstField?.field_name ?? null);
        }
        await refreshAudit(dealId);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load sample deal.");
      } finally {
        setLoading(false);
      }
    },
    [refreshAudit]
  );

  useEffect(() => {
    fetch(`${API_URL}/api/v1/samples`)
      .then((r) => r.json())
      .then((data: SampleDealMeta[]) => {
        setSamples(data);
        const preferred = data.find((d) => d.deal_id === "globex_conflict") ?? data[0];
        if (preferred) void loadSample(preferred.deal_id);
      })
      .catch(() => {
        setError(`Cannot reach ContractIQ API at ${API_URL}. Start FastAPI backend first.`);
      });
  }, [loadSample]);

  async function handleUploadFiles(files: FileList) {
    setLoading(true);
    setError(null);
    setOverrides({});
    setRightTab("terms");
    const formData = new FormData();
    formData.append("deal_id", `upload-${Date.now().toString().slice(-5)}`);
    Array.from(files).forEach((file) => formData.append("files", file));
    try {
      const resp = await fetch(`${API_URL}/api/v1/analyze`, {
        method: "POST",
        body: formData,
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        throw new Error(body.detail || `Upload analysis failed (${resp.status})`);
      }
      const data: DealAnalysisResponse = await resp.json();
      setDeal(data);
      setIsSampleDeal(false);
      setActiveDoc(data.documents[0]?.source_doc_id ?? "");
      setActivePage(1);
      setHighlight(null);
      setHighlightLabel(null);
      setAuditLogs([]);
      notify(`Analyzed ${files.length} PDF document(s).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to analyze uploaded PDF.");
    } finally {
      setLoading(false);
    }
  }

  async function handleDecision(action: "APPROVE" | "REJECT") {
    if (!deal) return;
    setLoading(true);
    setError(null);

    const parsedOverrides: Record<string, unknown> = {};
    for (const [k, raw] of Object.entries(overrides)) {
      if (raw.trim() === "") continue;
      if (raw.toLowerCase() === "true" || raw.toLowerCase() === "false") {
        parsedOverrides[k] = raw.toLowerCase() === "true";
      } else if (!Number.isNaN(Number(raw)) && k !== "effective_date" && k !== "end_date") {
        parsedOverrides[k] = Number(raw);
      } else {
        parsedOverrides[k] = raw.trim();
      }
    }

    const endpoint = isSampleDeal
      ? `${API_URL}/api/v1/samples/${encodeURIComponent(deal.deal_id)}/decision`
      : `${API_URL}/api/v1/deals/${encodeURIComponent(deal.thread_id)}/approve`;

    try {
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          approved_by: reviewer.trim() || "finance-reviewer",
          overrides: Object.keys(parsedOverrides).length > 0 ? parsedOverrides : undefined,
        }),
      });
      if (!resp.ok) throw new Error(`Decision failed (${resp.status})`);
      const updated: DealAnalysisResponse = await resp.json();
      setDeal(updated);
      if (action === "APPROVE") {
        setRightTab("billing");
        notify("Approved — billing schedule & Stripe JSON generated.");
      } else {
        notify("Deal rejected and logged to audit trail.");
      }
      if (isSampleDeal) await refreshAudit(deal.deal_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision failed.");
    } finally {
      setLoading(false);
    }
  }

  const jumpToEvidence = useCallback((ev: ClauseEvidence | null | undefined, label?: string) => {
    if (!ev) return;
    setActiveDoc(ev.source_doc_id);
    setActivePage(ev.page_number);
    setHighlight(ev);
    setHighlightLabel(label ?? null);
  }, []);

  const termRows: TermRow[] = useMemo(() => {
    if (!deal) return [];
    const rows: TermRow[] = [];
    for (const doc of deal.documents) {
      for (const key of TERM_KEYS) {
        const fld = doc[key as keyof typeof doc];
        if (fld && typeof fld === "object" && "field_name" in fld) {
          rows.push({
            docId: doc.source_doc_id,
            docType: doc.doc_type,
            field: fld,
            group: GROUP_MAP[key],
          });
        }
      }
    }
    return rows;
  }, [deal]);

  // Power-user keyboard shortcuts: J/K to step extracted terms, Esc to clear highlight
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if (e.key === "Escape") {
        setHighlight(null);
        setHighlightLabel(null);
        return;
      }
      if ((e.key === "j" || e.key === "k") && termRows.length > 0) {
        e.preventDefault();
        const currIdx = termRows.findIndex(
          (r) =>
            r.field.evidence?.source_doc_id === highlight?.source_doc_id &&
            r.field.evidence?.verbatim_quote === highlight?.verbatim_quote
        );
        const delta = e.key === "j" ? 1 : -1;
        const nextIdx =
          currIdx === -1 ? 0 : (currIdx + delta + termRows.length) % termRows.length;
        const next = termRows[nextIdx];
        if (next.field.evidence) {
          setRightTab("terms");
          jumpToEvidence(next.field.evidence, next.field.field_name);
        }
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [termRows, highlight, jumpToEvidence]);

  const overrideCount = Object.values(overrides).filter((v) => v.trim() !== "").length;
  const riskScore = deal?.validation.risk_score ?? 0;

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <DealHeader
        samples={samples}
        activeDealId={deal?.deal_id ?? ""}
        isSampleDeal={isSampleDeal}
        loading={loading}
        onSelectSample={(id) => void loadSample(id)}
        onUploadFiles={(files) => void handleUploadFiles(files)}
      />

      {slowWake && (
        <div className="mx-auto mt-3 w-full max-w-[1600px] px-5">
          <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2 text-xs text-slate-600 shadow-sm">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-slate-700" />
            <span>Waking up Cloud Run API (scale-to-zero cold start takes a few seconds)...</span>
          </div>
        </div>
      )}

      {error && (
        <div className="mx-auto mt-3 w-full max-w-[1600px] px-5">
          <div className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        </div>
      )}

      {/* Split Review Workspace */}
      <main className="mx-auto grid w-full max-w-[1600px] flex-1 grid-cols-1 gap-4 p-5 lg:grid-cols-12">
        <section className="h-[calc(100vh-142px)] min-h-[540px] lg:col-span-6">
          <PdfEvidenceViewer
            apiUrl={API_URL}
            dealId={deal?.deal_id ?? ""}
            isSampleDeal={isSampleDeal}
            documents={deal?.documents ?? []}
            activeFilename={activeDoc}
            activePage={activePage}
            highlight={highlight}
            highlightLabel={highlightLabel}
            onSelectDocument={(fn) => {
              setActiveDoc(fn);
              setActivePage(1);
            }}
            onSelectPage={setActivePage}
          />
        </section>

        <section className="flex h-[calc(100vh-142px)] min-h-[540px] flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm lg:col-span-6">
          {/* Summary Strip */}
          {deal && (
            <div className="grid grid-cols-4 gap-2 border-b border-slate-200 bg-slate-50 p-3">
              <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
                <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Status
                </div>
                <div className="mt-0.5 text-xs font-semibold text-slate-900">{deal.status}</div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
                <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Risk Score
                </div>
                <div
                  className={`mt-0.5 text-xs font-semibold ${
                    riskScore >= 0.5
                      ? "text-rose-700"
                      : riskScore > 0
                      ? "text-amber-700"
                      : "text-emerald-700"
                  }`}
                >
                  {riskScore.toFixed(2)}
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
                <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Conflicts
                </div>
                <div className="mt-0.5 text-xs font-semibold text-slate-900">
                  {deal.validation.conflicts.length}
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
                <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Issues
                </div>
                <div className="mt-0.5 text-xs font-semibold text-slate-900">
                  {deal.validation.issues.length}
                </div>
              </div>
            </div>
          )}

          {/* Panel Tabs */}
          <div
            className="flex items-center gap-1 border-b border-slate-200 bg-slate-50 px-3 pt-2"
            role="tablist"
            aria-label="Review panels"
          >
            {[
              { id: "terms", label: "Extracted Terms", icon: ListChecks },
              { id: "billing", label: "Billing Schedule", icon: ReceiptText },
              { id: "stripe", label: "Stripe JSON", icon: Clipboard },
              { id: "audit", label: `Audit Log (${auditLogs.length})`, icon: History },
            ].map((tab) => {
              const Icon = tab.icon;
              const active = rightTab === tab.id;
              return (
                <button
                  key={tab.id}
                  role="tab"
                  aria-selected={active}
                  onClick={() => setRightTab(tab.id as typeof rightTab)}
                  className={`flex items-center gap-1.5 rounded-t-lg border-x border-t px-3 py-2 text-xs font-medium transition ${
                    active
                      ? "border-slate-200 bg-white text-slate-900"
                      : "border-transparent text-slate-500 hover:text-slate-800"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {tab.label}
                </button>
              );
            })}
          </div>

          <div className="flex-1 overflow-auto p-4">
            {deal && rightTab === "terms" && (
              <TermsPanel
                deal={deal}
                termRows={termRows}
                loading={loading}
                highlight={highlight}
                overrides={overrides}
                onOverrideChange={(field, value) =>
                  setOverrides((prev) => ({ ...prev, [field]: value }))
                }
                onJumpToEvidence={jumpToEvidence}
              />
            )}
            {deal && rightTab === "billing" && (
              <BillingPanel mode="billing" config={deal.billing_config} onNotify={notify} />
            )}
            {deal && rightTab === "stripe" && (
              <BillingPanel mode="stripe" config={deal.billing_config} onNotify={notify} />
            )}
            {deal && rightTab === "audit" && <AuditPanel logs={auditLogs} />}
          </div>

          {deal && (
            <ApprovalBar
              reviewer={reviewer}
              status={deal.status}
              loading={loading}
              overrideCount={overrideCount}
              onReviewerChange={setReviewer}
              onClearOverrides={() => {
                setOverrides({});
                notify("Cleared pending overrides.");
              }}
              onDecision={(action) => void handleDecision(action)}
            />
          )}
        </section>
      </main>

      {/* Subtle Toast Notification */}
      {toast && (
        <div
          role="status"
          className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900 px-3.5 py-2 text-xs font-medium text-white shadow-lg"
        >
          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
          <span>{toast}</span>
        </div>
      )}
    </div>
  );
}
