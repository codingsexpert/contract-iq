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
  currency: "Pricing & Payment",
  billing_cycle: "Pricing & Payment",
  payment_terms_days: "Pricing & Payment",
  late_fee_percent: "Pricing & Payment",
  total_contract_value: "Pricing & Payment",
  annual_recurring_revenue: "Pricing & Payment",
  minimum_annual_commitment: "Pricing & Payment",
  auto_renew: "Renewal",
  renewal_notice_days: "Renewal",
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
  const [isDark, setIsDark] = useState(false);

  useEffect(() => {
    const saved = typeof window !== "undefined" ? window.localStorage.getItem("contractiq-theme") : null;
    if (saved === "dark") {
      setIsDark(true);
      document.documentElement.classList.add("dark");
    }
  }, []);

  const toggleTheme = useCallback(() => {
    setIsDark((prev) => {
      const next = !prev;
      document.documentElement.classList.toggle("dark", next);
      window.localStorage.setItem("contractiq-theme", next ? "dark" : "light");
      return next;
    });
  }, []);

  const notify = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((curr) => (curr === msg ? null : curr)), 2600);
  }, []);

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
      setHighlight(null);
      setHighlightLabel(null);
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
          setHighlightLabel(firstField?.field_name === "payment_terms_days" ? "Payment Terms" : "Customer");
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
        setError(`Cannot reach ContractIQ API at ${API_URL}.`);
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
        notify("Approved — your billing plan is ready.");
      } else {
        notify("Marked as rejected.");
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

  const overrideCount = Object.values(overrides).filter((v) => v.trim() !== "").length;
  const conflictsCount = deal?.validation.conflicts.length ?? 0;
  const issuesCount = deal?.validation.issues.length ?? 0;
  const statusSummary =
    deal?.status === "APPROVED"
      ? { label: "Approved", detail: "Billing plan generated", tone: "text-emerald-700 dark:text-emerald-400" }
      : deal?.status === "REJECTED"
      ? { label: "Rejected", detail: "No billing plan created", tone: "text-rose-700 dark:text-rose-400" }
      : conflictsCount + issuesCount > 0
      ? {
          label: "Needs review",
          detail: `${conflictsCount} conflict${conflictsCount === 1 ? "" : "s"} · ${issuesCount} issue${issuesCount === 1 ? "" : "s"}`,
          tone: "text-amber-700 dark:text-amber-400",
        }
      : { label: "Ready to approve", detail: "No conflicts or math errors", tone: "text-emerald-700 dark:text-emerald-400" };

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900 dark:bg-[#090d16] dark:text-slate-100">
      <DealHeader
        samples={samples}
        activeDealId={deal?.deal_id ?? ""}
        isSampleDeal={isSampleDeal}
        loading={loading}
        isDark={isDark}
        onToggleTheme={toggleTheme}
        onSelectSample={(id) => void loadSample(id)}
        onUploadFiles={(files) => void handleUploadFiles(files)}
      />

      {/* Friendly 3-Step Guide Strip */}
      <div className="mx-auto flex w-full max-w-[1440px] flex-wrap items-center gap-x-6 gap-y-1 px-5 pt-3 text-xs text-slate-500 dark:text-slate-400">
        <span>
          <strong className="font-semibold text-slate-800 dark:text-slate-200">1.</strong> Pick a sample or upload PDF
        </span>
        <span>
          <strong className="font-semibold text-slate-800 dark:text-slate-200">2.</strong> Click any term to verify in the contract
        </span>
        <span>
          <strong className="font-semibold text-slate-800 dark:text-slate-200">3.</strong> Click Approve to generate billing
        </span>
      </div>

      {slowWake && (
        <div className="mx-auto mt-3 w-full max-w-[1440px] px-5">
          <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2 text-xs text-slate-600 shadow-sm dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-slate-700 dark:text-slate-300" />
            <span>Starting up the server (first load takes a few seconds)...</span>
          </div>
        </div>
      )}

      {error && (
        <div className="mx-auto mt-3 w-full max-w-[1440px] px-5">
          <div className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        </div>
      )}

      {/* Calm Side-by-Side Workspace */}
      <main className="mx-auto grid w-full max-w-[1440px] flex-1 grid-cols-1 gap-4 p-5 pt-3 lg:grid-cols-12">
        <section className="h-[calc(100vh-175px)] min-h-[520px] lg:col-span-6">
          <PdfEvidenceViewer
            apiUrl={API_URL}
            dealId={isSampleDeal ? (deal?.deal_id ?? "") : (deal?.thread_id ?? "")}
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

        <section className="flex h-[calc(100vh-175px)] min-h-[520px] flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm lg:col-span-6 dark:border-slate-800 dark:bg-slate-950">
          {/* Plain-English Status Header */}
          {deal && (
            <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50/70 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/60">
              <div>
                <div className={`text-sm font-semibold ${statusSummary.tone}`}>
                  {statusSummary.label}
                </div>
                <div className="text-xs text-slate-500 dark:text-slate-400">
                  {statusSummary.detail}
                </div>
              </div>
              <div className="text-right text-[11px] text-slate-500 dark:text-slate-400">
                {deal.documents.length} document{deal.documents.length === 1 ? "" : "s"} analyzed
              </div>
            </div>
          )}

          {/* Clean Simple Tabs */}
          <div
            className="flex items-center gap-1 border-b border-slate-200 bg-slate-50/70 px-3 pt-1.5 dark:border-slate-800 dark:bg-slate-900/60"
            role="tablist"
            aria-label="Review panels"
          >
            {[
              { id: "terms", label: "Terms", icon: ListChecks },
              { id: "billing", label: "Billing Plan", icon: ReceiptText },
              { id: "stripe", label: "Export JSON", icon: Clipboard },
              { id: "audit", label: "History", icon: History },
            ].map((tab) => {
              const Icon = tab.icon;
              const active = rightTab === tab.id;
              return (
                <button
                  key={tab.id}
                  role="tab"
                  aria-selected={active}
                  onClick={() => setRightTab(tab.id as typeof rightTab)}
                  className={`flex items-center gap-1.5 rounded-t-lg border-x border-t px-3.5 py-2 text-xs font-medium transition ${
                    active
                      ? "border-slate-200 bg-white text-slate-900 dark:border-slate-800 dark:bg-slate-950 dark:text-white"
                      : "border-transparent text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200"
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
                notify("Cleared edits.");
              }}
              onDecision={(action) => void handleDecision(action)}
            />
          )}
        </section>
      </main>

      {toast && (
        <div
          role="status"
          className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white shadow-lg"
        >
          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
          <span>{toast}</span>
        </div>
      )}
    </div>
  );
}
