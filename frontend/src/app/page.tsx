"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Clipboard,
  FileSearch,
  History,
  ListChecks,
  ReceiptText,
  ShieldAlert,
  Upload,
  XCircle,
} from "lucide-react";
import { PdfEvidenceViewer } from "@/components/PdfEvidenceViewer";
import type {
  AuditEntry,
  ClauseEvidence,
  DealAnalysisResponse,
  ExtractedField,
  SampleDealMeta,
} from "@/types/contract";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const TERM_KEYS = [
  "vendor_name",
  "customer_name",
  "effective_date",
  "end_date",
  "term_months",
  "currency",
  "billing_cycle",
  "payment_terms_days",
  "late_fee_percent",
  "total_contract_value",
  "annual_recurring_revenue",
  "minimum_annual_commitment",
  "auto_renew",
  "renewal_notice_days",
] as const;

const FIELD_STATUS_STYLE: Record<string, string> = {
  VALID: "border-slate-200 bg-slate-100 text-slate-700",
  CONFLICT: "border-amber-300 bg-amber-50 text-amber-800",
  LOW_CONFIDENCE: "border-amber-200 bg-amber-50 text-amber-700",
  MISSING: "border-rose-200 bg-rose-50 text-rose-700",
  HUMAN_OVERRIDDEN: "border-slate-300 bg-slate-200 text-slate-800",
};

interface TermRow {
  docId: string;
  docType: string;
  field: ExtractedField;
}

export default function ContractIQDashboard() {
  const [samples, setSamples] = useState<SampleDealMeta[]>([]);
  const [deal, setDeal] = useState<DealAnalysisResponse | null>(null);
  const [isSampleDeal, setIsSampleDeal] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [activeDoc, setActiveDoc] = useState("");
  const [activePage, setActivePage] = useState(1);
  const [highlight, setHighlight] = useState<ClauseEvidence | null>(null);

  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const [reviewer, setReviewer] = useState("mukesh@finance");
  const [rightTab, setRightTab] = useState<"terms" | "billing" | "stripe" | "audit">("terms");
  const [auditLogs, setAuditLogs] = useState<AuditEntry[]>([]);
  const [copied, setCopied] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    fetch(`${API_URL}/api/v1/samples`)
      .then((r) => r.json())
      .then((data: SampleDealMeta[]) => {
        setSamples(data);
        const preferred = data.find((d) => d.deal_id === "globex_conflict") ?? data[0];
        if (preferred) {
          void loadSample(preferred.deal_id);
        }
      })
      .catch(() => {
        setError(`Cannot reach ContractIQ API at ${API_URL}. Start FastAPI backend first.`);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function refreshAudit(dealId: string) {
    try {
      const r = await fetch(`${API_URL}/api/v1/deals/${encodeURIComponent(dealId)}/audit`);
      if (r.ok) {
        setAuditLogs(await r.json());
      }
    } catch {
      // ignore transient audit fetch error
    }
  }

  async function loadSample(dealId: string) {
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
        const firstEv = firstDoc.payment_terms_days?.evidence ?? firstDoc.customer_name?.evidence ?? null;
        setHighlight(firstEv);
      }
      await refreshAudit(dealId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load sample deal.");
    } finally {
      setLoading(false);
    }
  }

  async function handleUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const files = e.target.files;
    if (!files || files.length === 0) return;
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
      setAuditLogs([]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to analyze uploaded PDF.");
    } finally {
      setLoading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  async function submitDecision(action: "APPROVE" | "REJECT") {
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
      }
      if (isSampleDeal) {
        await refreshAudit(deal.deal_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision failed.");
    } finally {
      setLoading(false);
    }
  }

  function jumpToEvidence(ev: ClauseEvidence | null | undefined) {
    if (!ev) return;
    setActiveDoc(ev.source_doc_id);
    setActivePage(ev.page_number);
    setHighlight(ev);
  }

  function copyStripeJson() {
    if (!deal?.billing_config) return;
    void navigator.clipboard.writeText(JSON.stringify(deal.billing_config.stripe_payload, null, 2));
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  const termRows: TermRow[] = useMemo(() => {
    if (!deal) return [];
    const rows: TermRow[] = [];
    for (const doc of deal.documents) {
      for (const key of TERM_KEYS) {
        const fld = doc[key];
        if (fld) {
          rows.push({ docId: doc.source_doc_id, docType: doc.doc_type, field: fld });
        }
      }
    }
    return rows;
  }, [deal]);

  const riskScore = deal?.validation.risk_score ?? 0;

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      {/* Top Navbar */}
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 px-5 py-3 backdrop-blur">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-900 bg-slate-900 text-white">
              <FileSearch className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-sm font-semibold tracking-tight text-slate-900">ContractIQ</h1>
              <p className="text-[11px] text-slate-500">
                Contract-to-Billing Intelligence · Review Console
              </p>
            </div>
          </div>

          {/* 1-Click Sample Deal Pills */}
          <div className="flex flex-wrap items-center gap-1.5">
            {samples.map((s) => {
              const active = deal?.deal_id === s.deal_id && isSampleDeal;
              return (
                <button
                  key={s.deal_id}
                  onClick={() => void loadSample(s.deal_id)}
                  className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                    active
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50"
                  }`}
                  title={s.summary}
                >
                  <span>{s.title}</span>
                  <span
                    className={`rounded px-1 py-0.5 text-[9px] font-medium uppercase ${
                      active ? "bg-white/15 text-slate-200" : "bg-slate-100 text-slate-500"
                    }`}
                  >
                    {s.tag.replace("_", " ")}
                  </span>
                </button>
              );
            })}

            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf"
              multiple
              className="hidden"
              onChange={(e) => void handleUpload(e)}
            />
            <button
              onClick={() => fileInputRef.current?.click()}
              className="ml-1 flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 transition hover:bg-slate-100"
            >
              <Upload className="h-3.5 w-3.5" />
              Upload PDFs
            </button>
          </div>
        </div>
      </header>

      {error && (
        <div className="mx-auto mt-3 w-full max-w-[1600px] px-5">
          <div className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        </div>
      )}

      {/* Main Split Workspace */}
      <main className="mx-auto grid w-full max-w-[1600px] flex-1 grid-cols-1 gap-4 p-5 lg:grid-cols-12">
        {/* Left: PDF Viewer with Normalized BBox Highlights */}
        <section className="h-[calc(100vh-110px)] min-h-[540px] lg:col-span-6">
          <PdfEvidenceViewer
            apiUrl={API_URL}
            dealId={deal?.deal_id ?? ""}
            isSampleDeal={isSampleDeal}
            documents={deal?.documents ?? []}
            activeFilename={activeDoc}
            activePage={activePage}
            highlight={highlight}
            onSelectDocument={(fn) => {
              setActiveDoc(fn);
              setActivePage(1);
            }}
            onSelectPage={setActivePage}
          />
        </section>

        {/* Right: Validation, Extracted Terms, Billing Config & Audit */}
        <section className="flex h-[calc(100vh-110px)] min-h-[540px] flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm lg:col-span-6">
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

          {/* Right Panel Tabs */}
          <div className="flex items-center gap-1 border-b border-slate-200 bg-slate-50 px-3 pt-2">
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

          {/* Scrollable Tab Content */}
          <div className="flex-1 space-y-4 overflow-auto p-4">
            {loading && (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-6 text-center text-xs text-slate-500">
                Processing contract documents...
              </div>
            )}

            {!loading && deal && rightTab === "terms" && (
              <>
                {/* Conflicts Banner */}
                {deal.validation.conflicts.length > 0 && (
                  <div className="space-y-2 rounded-xl border border-amber-200 bg-amber-50/70 p-3">
                    <div className="flex items-center gap-2 text-xs font-semibold text-amber-900">
                      <AlertTriangle className="h-4 w-4 text-amber-700" />
                      Cross-Document Conflicts ({deal.validation.conflicts.length})
                    </div>
                    {deal.validation.conflicts.map((c, idx) => (
                      <button
                        key={`${c.field_name}-${idx}`}
                        onClick={() => {
                          const targetDoc = deal.documents.find(
                            (d) => d.source_doc_id === c.higher_doc_id
                          );
                          const fld = targetDoc?.[c.field_name as keyof typeof targetDoc] as
                            | ExtractedField
                            | undefined;
                          if (fld?.evidence) jumpToEvidence(fld.evidence);
                        }}
                        className="w-full rounded-lg border border-amber-200 bg-white p-2.5 text-left text-xs transition hover:border-amber-400"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-semibold text-slate-900">
                            {c.field_name}
                          </span>
                          <span className="text-[11px] font-medium text-amber-800">
                            Recommended: {String(c.recommended_value)}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] text-slate-600">{c.note}</p>
                      </button>
                    ))}
                  </div>
                )}

                {/* Validation Errors Banner */}
                {deal.validation.issues.length > 0 && (
                  <div className="space-y-1.5 rounded-xl border border-rose-200 bg-rose-50/70 p-3">
                    <div className="flex items-center gap-2 text-xs font-semibold text-rose-900">
                      <ShieldAlert className="h-4 w-4 text-rose-700" />
                      Validation Issues ({deal.validation.issues.length})
                    </div>
                    {deal.validation.issues.map((issue, idx) => (
                      <div
                        key={`${issue.rule}-${idx}`}
                        className="rounded-lg border border-rose-200 bg-white p-2 text-[11px] text-slate-700"
                      >
                        <span className="font-mono font-semibold text-rose-700">
                          [{issue.severity}]
                        </span>{" "}
                        {issue.message}
                      </div>
                    ))}
                  </div>
                )}

                {/* Terms List */}
                <div className="space-y-2">
                  {termRows.map((row, idx) => {
                    const f = row.field;
                    const displayVal = f.value === null ? "—" : String(f.value);
                    const isSelected =
                      highlight?.source_doc_id === row.docId &&
                      highlight?.verbatim_quote === f.evidence?.verbatim_quote;
                    return (
                      <div
                        key={`${row.docId}-${f.field_name}-${idx}`}
                        onClick={() => jumpToEvidence(f.evidence)}
                        className={`cursor-pointer rounded-lg border p-3 transition ${
                          isSelected
                            ? "border-slate-900 bg-slate-50"
                            : "border-slate-200 bg-white hover:border-slate-300"
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs font-medium text-slate-800">
                              {f.field_name}
                            </span>
                            <span
                              className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${
                                FIELD_STATUS_STYLE[f.status] ?? FIELD_STATUS_STYLE.VALID
                              }`}
                            >
                              {f.status.replace("_", " ")}
                            </span>
                          </div>
                          <span className="font-mono text-[10px] text-slate-500">
                            {row.docType.replace("_", " ")} · p.{f.evidence?.page_number ?? "?"} ·{" "}
                            {f.evidence ? `${Math.round(f.evidence.confidence * 100)}%` : "—"}
                          </span>
                        </div>

                        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                          <span className="text-sm font-semibold text-slate-900">{displayVal}</span>
                          <input
                            type="text"
                            placeholder="Override value..."
                            value={overrides[f.field_name] ?? ""}
                            onClick={(e) => e.stopPropagation()}
                            onChange={(e) =>
                              setOverrides((prev) => ({
                                ...prev,
                                [f.field_name]: e.target.value,
                              }))
                            }
                            className="w-40 rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
                          />
                        </div>

                        {f.evidence?.verbatim_quote && (
                          <p className="mt-1.5 truncate text-[11px] text-slate-500">
                            &ldquo;{f.evidence.verbatim_quote}&rdquo;
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>
              </>
            )}

            {!loading && deal && rightTab === "billing" && (
              <div>
                {deal.billing_config ? (
                  <div className="space-y-4">
                    <div className="grid grid-cols-2 gap-3 text-xs">
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <div className="text-slate-500">Customer</div>
                        <div className="mt-1 font-semibold text-slate-900">
                          {deal.billing_config.customer_name}
                        </div>
                      </div>
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <div className="text-slate-500">Cycle / Terms</div>
                        <div className="mt-1 font-semibold text-slate-900">
                          {deal.billing_config.billing_cycle} · Net{" "}
                          {deal.billing_config.payment_terms_days}
                        </div>
                      </div>
                    </div>

                    <div className="overflow-hidden rounded-lg border border-slate-200">
                      <table className="w-full text-left text-xs">
                        <thead className="bg-slate-50 text-slate-600">
                          <tr>
                            <th className="px-3 py-2 font-medium">#</th>
                            <th className="px-3 py-2 font-medium">Invoice</th>
                            <th className="px-3 py-2 font-medium">Amount</th>
                            <th className="px-3 py-2 font-medium">Terms</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200 bg-white">
                          {deal.billing_config.schedule.map((row) => (
                            <tr key={row.period_index}>
                              <td className="px-3 py-2 font-mono text-slate-500">
                                {row.period_index}
                              </td>
                              <td className="px-3 py-2 text-slate-800">{row.label}</td>
                              <td className="px-3 py-2 font-mono font-medium text-slate-900">
                                {row.currency} {Number(row.amount).toLocaleString()}
                              </td>
                              <td className="px-3 py-2 text-slate-600">
                                Net {row.payment_terms_days}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ) : (
                  <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-xs text-slate-500">
                    Click <strong className="text-slate-800">Approve &amp; Generate</strong> below
                    to create the final billing schedule.
                  </div>
                )}
              </div>
            )}

            {!loading && deal && rightTab === "stripe" && (
              <div>
                {deal.billing_config ? (
                  <div className="space-y-2">
                    <div className="flex justify-end">
                      <button
                        onClick={copyStripeJson}
                        className="flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                      >
                        {copied ? (
                          <Check className="h-3.5 w-3.5 text-emerald-700" />
                        ) : (
                          <Clipboard className="h-3.5 w-3.5" />
                        )}
                        {copied ? "Copied" : "Copy JSON"}
                      </button>
                    </div>
                    <pre className="overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-[11px] text-slate-800">
                      {JSON.stringify(deal.billing_config.stripe_payload, null, 2)}
                    </pre>
                  </div>
                ) : (
                  <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-xs text-slate-500">
                    Approve the deal first to inspect the Stripe/ERP-ready JSON payload.
                  </div>
                )}
              </div>
            )}

            {!loading && rightTab === "audit" && (
              <div className="space-y-2">
                {auditLogs.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-xs text-slate-500">
                    No audit entries yet.
                  </div>
                ) : (
                  auditLogs.map((log, i) => (
                    <div
                      key={`${log.created_at}-${i}`}
                      className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold text-slate-900">{log.action}</span>
                        <span className="font-mono text-[10px] text-slate-500">
                          {new Date(log.created_at).toLocaleTimeString()}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-600">
                        {log.actor}
                        {log.field_name
                          ? ` changed ${log.field_name}: ${String(log.old_value)} → ${String(
                              log.new_value
                            )}`
                          : log.note
                          ? ` — ${log.note}`
                          : ""}
                      </p>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          {/* Sticky HITL Approval Bar */}
          {deal && (
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 bg-slate-50 px-4 py-3">
              <input
                type="text"
                value={reviewer}
                onChange={(e) => setReviewer(e.target.value)}
                placeholder="Reviewer email"
                className="w-44 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-slate-900 focus:outline-none"
              />
              <div className="flex items-center gap-2">
                <button
                  onClick={() => void submitDecision("REJECT")}
                  disabled={loading}
                  className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-100 disabled:opacity-50"
                >
                  <XCircle className="h-3.5 w-3.5" />
                  Reject
                </button>
                <button
                  onClick={() => void submitDecision("APPROVE")}
                  disabled={loading}
                  className="flex items-center gap-1.5 rounded-lg border border-slate-900 bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-slate-800 disabled:opacity-50"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Approve &amp; Generate
                </button>
              </div>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
