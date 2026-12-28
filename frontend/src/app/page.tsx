"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Sidebar, { type PanelTab } from "@/components/Sidebar";
import Topbar from "@/components/Topbar";
import PdfViewer from "@/components/PdfViewer";
import BillingTruthCard from "@/components/BillingTruthCard";
import ConflictCard, { type UiConflict } from "@/components/ConflictCard";
import VerifiedTerms, { type VerifiedTermItem } from "@/components/VerifiedTerms";
import LineItemsCard, { type UiLineItem } from "@/components/LineItemsCard";
import AiCopilotPanel from "@/components/AiCopilotPanel";
import FinanceToolsPanel from "@/components/FinanceToolsPanel";
import { CheckIcon, AlertIcon } from "@/components/icons";
import type {
  AuditEntry,
  ClauseEvidence,
  DealAnalysisResponse,
  ExtractedField,
  SampleDealMeta,
} from "@/types/contract";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const LABELS: Record<string, string> = {
  vendor_name: "Vendor",
  customer_name: "Customer",
  effective_date: "Start Date",
  end_date: "End Date",
  term_months: "Term",
  currency: "Currency",
  billing_cycle: "Billing Cycle",
  payment_terms_days: "Payment Terms",
  late_fee_percent: "Late Fee",
  total_contract_value: "Total Contract Value",
  annual_recurring_revenue: "Annual Revenue",
  minimum_annual_commitment: "Minimum Commitment",
  auto_renew: "Auto-Renewal",
  renewal_notice_days: "Renewal Notice",
};

const GROUPS: Record<string, VerifiedTermItem["group"]> = {
  vendor_name: "Parties & dates",
  customer_name: "Parties & dates",
  effective_date: "Parties & dates",
  end_date: "Parties & dates",
  term_months: "Parties & dates",
  currency: "Pricing & payment",
  billing_cycle: "Pricing & payment",
  payment_terms_days: "Pricing & payment",
  late_fee_percent: "Pricing & payment",
  total_contract_value: "Pricing & payment",
  annual_recurring_revenue: "Pricing & payment",
  minimum_annual_commitment: "Pricing & payment",
  auto_renew: "Renewal",
  renewal_notice_days: "Renewal",
};

function fmtValue(field: string, raw: unknown, currency = "USD"): string {
  if (raw === null || raw === undefined || raw === "") return "—";
  if (field === "effective_date" || field === "end_date") {
    const d = new Date(`${String(raw)}T00:00:00`);
    if (!Number.isNaN(d.getTime())) {
      return d.toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
      });
    }
  }
  if (field === "payment_terms_days") return `Net ${raw} days`;
  if (field === "renewal_notice_days") return `${raw} days notice`;
  if (field === "term_months") return `${raw} months`;
  if (field === "late_fee_percent") return `${raw}% / month`;
  if (field === "auto_renew") return raw === true || raw === "true" ? "Yes" : "No";
  if (
    field === "total_contract_value" ||
    field === "annual_recurring_revenue" ||
    field === "minimum_annual_commitment"
  ) {
    const n = Number(raw);
    if (Number.isNaN(n)) return String(raw);
    const code = (currency || "USD").toUpperCase();
    try {
      return new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: code,
        maximumFractionDigits: n % 1 === 0 ? 0 : 2,
      }).format(n);
    } catch {
      return `${code} ${n.toLocaleString()}`;
    }
  }
  if (field === "billing_cycle") {
    return String(raw)
      .toLowerCase()
      .replace(/_/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  }
  return String(raw);
}

function downloadFile(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default function Page() {
  const [samples, setSamples] = useState<SampleDealMeta[]>([]);
  const [deal, setDeal] = useState<DealAnalysisResponse | null>(null);
  const [isSampleDeal, setIsSampleDeal] = useState(true);
  const [isLoadingDeal, setIsLoadingDeal] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [isSubmittingDecision, setIsSubmittingDecision] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<PanelTab>("terms");
  const [searchQuery, setSearchQuery] = useState("");
  const [activeDoc, setActiveDoc] = useState("");
  const [activePage, setActivePage] = useState(1);
  const [highlight, setHighlight] = useState<ClauseEvidence | null>(null);
  const [highlightLabel, setHighlightLabel] = useState<string | null>(null);

  const [selectedConflictId, setSelectedConflictId] = useState<string>("");
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [resolved, setResolved] = useState<Record<string, boolean>>({});
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const [email, setEmail] = useState("mukesh@finance.com");
  const [auditLogs, setAuditLogs] = useState<AuditEntry[]>([]);
  const [approvedSnapshot, setApprovedSnapshot] = useState<string | null>(null);
  const [insightsVersion, setInsightsVersion] = useState(0);
  const [uploadStage, setUploadStage] = useState<{ label: string; pct: number } | null>(null);
  const [chainStatus, setChainStatus] = useState<{ valid: boolean; head_hash: string; entries_checked: number } | null>(null);

  const notify = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((curr) => (curr === msg ? null : curr)), 2600);
  }, []);

  const refreshAudit = useCallback(async (dealId: string) => {
    try {
      const r = await fetch(`${API_URL}/api/v1/deals/${encodeURIComponent(dealId)}/audit`);
      if (r.ok) setAuditLogs(await r.json());
    } catch {
      // ignore transient error
    }
  }, []);

  const loadSample = useCallback(
    async (
      dealId: string,
      opts?: { keepTab?: boolean; focusEvidence?: { ev: ClauseEvidence; label: string } }
    ) => {
      setIsLoadingDeal(true);
      setError(null);
      setHighlight(null);
      setHighlightLabel(null);
      setOverrides({});
      setApprovedSnapshot(null);
      if (!opts?.keepTab) setActiveTab("terms");
      try {
        const resp = await fetch(`${API_URL}/api/v1/samples/${encodeURIComponent(dealId)}/load`, {
          method: "POST",
        });
        if (!resp.ok) throw new Error(`API error (${resp.status})`);
        const data: DealAnalysisResponse = await resp.json();
        setDeal(data);
        setIsSampleDeal(true);

        const nextChoices: Record<string, string> = {};
        const nextResolved: Record<string, boolean> = {};
        data.validation.conflicts.forEach((c) => {
          nextChoices[c.field_name] = "high";
          nextResolved[c.field_name] = false;
        });
        setChoices(nextChoices);
        setResolved(nextResolved);
        setSelectedConflictId(data.validation.conflicts[0]?.field_name ?? "");

        if (opts?.focusEvidence) {
          setActiveDoc(opts.focusEvidence.ev.source_doc_id);
          setActivePage(opts.focusEvidence.ev.page_number);
          setHighlight(opts.focusEvidence.ev);
          setHighlightLabel(opts.focusEvidence.label);
        } else {
          const firstDoc = data.documents[data.documents.length - 1] ?? data.documents[0];
          if (firstDoc) {
            setActiveDoc(firstDoc.source_doc_id);
            setActivePage(1);
            const firstEv = firstDoc.payment_terms_days?.evidence ?? firstDoc.customer_name?.evidence ?? null;
            if (firstEv) {
              setHighlight(firstEv);
              setHighlightLabel(firstDoc.payment_terms_days ? "Payment Terms" : "Customer");
            }
          }
        }
        await refreshAudit(dealId);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load sample deal.");
      } finally {
        setIsLoadingDeal(false);
      }
    },
    [refreshAudit]
  );

  useEffect(() => {
    fetch(`${API_URL}/api/v1/samples`)
      .then(async (r) => {
        if (!r.ok) throw new Error(`API error (${r.status})`);
        return r.json();
      })
      .then((data: unknown) => {
        if (!Array.isArray(data)) throw new Error("Invalid API response for samples.");
        const list = data as SampleDealMeta[];
        setSamples(list);
        const preferred = list.find((d) => d.deal_id === "globex_conflict") ?? list[0];
        if (preferred) void loadSample(preferred.deal_id);
      })
      .catch(() => setError(`Cannot reach ContractIQ API at ${API_URL}.`));
  }, [loadSample]);

  async function handleUploadFiles(files: FileList) {
    setIsUploading(true);
    setUploadStage({ label: "Validating PDF upload...", pct: 12 });
    setError(null);
    setHighlight(null);
    setHighlightLabel(null);
    setOverrides({});
    setApprovedSnapshot(null);
    setActiveTab("terms");
    const formData = new FormData();
    formData.append("deal_id", `upload-${Date.now().toString().slice(-5)}`);
    Array.from(files).forEach((file) => formData.append("files", file));
    try {
      let data: DealAnalysisResponse | null = null;

      // Try real-time SSE streaming endpoint first for live step progress
      const streamResp = await fetch(`${API_URL}/api/v1/analyze/stream`, {
        method: "POST",
        body: formData,
      });

      if (
        streamResp.ok &&
        streamResp.body &&
        (streamResp.headers.get("content-type") ?? "").includes("text/event-stream")
      ) {
        const reader = streamResp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() ?? "";
          for (const frame of frames) {
            const dataLine = frame
              .split("\n")
              .find((ln) => ln.startsWith("data:"));
            if (!dataLine) continue;
            const evt = JSON.parse(dataLine.slice(5).trim());
            if (evt.stage === "error") {
              throw new Error(evt.message || "Analysis pipeline failed.");
            }
            if (evt.label && typeof evt.pct === "number") {
              setUploadStage({ label: evt.label, pct: evt.pct });
            }
            if (evt.stage === "complete" && evt.result) {
              data = evt.result as DealAnalysisResponse;
            }
          }
        }
      } else if (!streamResp.ok && streamResp.status !== 404 && streamResp.status !== 405) {
        const body = await streamResp.json().catch(() => ({}));
        throw new Error(body.detail || `Upload failed (${streamResp.status})`);
      }

      // Graceful fallback to standard POST /analyze
      if (!data) {
        setUploadStage({ label: "Analyzing contract with Gemini...", pct: 55 });
        const resp = await fetch(`${API_URL}/api/v1/analyze`, {
          method: "POST",
          body: formData,
        });
        if (!resp.ok) {
          const body = await resp.json().catch(() => ({}));
          throw new Error(body.detail || `Upload failed (${resp.status})`);
        }
        data = (await resp.json()) as DealAnalysisResponse;
      }
      if (!data) {
        throw new Error("Analysis completed without returning deal data.");
      }

      setDeal(data);
      setIsSampleDeal(false);
      const nextChoices: Record<string, string> = {};
      const nextResolved: Record<string, boolean> = {};
      data.validation.conflicts.forEach((c) => {
        nextChoices[c.field_name] = "high";
        nextResolved[c.field_name] = false;
      });
      setChoices(nextChoices);
      setResolved(nextResolved);
      setSelectedConflictId(data.validation.conflicts[0]?.field_name ?? "");
      setActiveDoc(data.documents[0]?.source_doc_id ?? "");
      setActivePage(1);
      setAuditLogs([]);
      await refreshAudit(data.deal_id);
      notify(`Analyzed ${files.length} PDF document(s).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setIsUploading(false);
      setUploadStage(null);
    }
  }

  const dealCurrency = String(deal?.validation.resolved_terms.currency ?? "USD");

  const uiConflicts: UiConflict[] = useMemo(() => {
    if (!deal) return [];
    return deal.validation.conflicts.map((c) => ({
      id: c.field_name,
      fieldName: c.field_name,
      title: LABELS[c.field_name] ?? c.field_name,
      reason: `${c.higher_doc_type.replace("_", " ")} overrides ${c.lower_doc_type.replace("_", " ")}`,
      options: [
        {
          id: "low",
          value: fmtValue(c.field_name, c.lower_value, dealCurrency),
          detail: c.lower_doc_id,
          source: `${c.lower_doc_type.replace("_", " ")} · p.${c.lower_page ?? 1}`,
          rawValue: c.lower_value,
        },
        {
          id: "high",
          value: fmtValue(c.field_name, c.higher_value, dealCurrency),
          detail: c.higher_doc_id,
          source: `${c.higher_doc_type.replace("_", " ")} · p.${c.higher_page ?? 1}`,
          rawValue: c.higher_value,
          suggested: true,
        },
      ],
    }));
  }, [deal, dealCurrency]);

  const conflictFieldSet = useMemo(() => new Set(uiConflicts.map((c) => c.fieldName)), [uiConflicts]);

  const verifiedItems: VerifiedTermItem[] = useMemo(() => {
    if (!deal) return [];
    const seen = new Map<string, VerifiedTermItem>();
    for (const doc of deal.documents) {
      for (const [key, label] of Object.entries(LABELS)) {
        if (conflictFieldSet.has(key)) continue;
        const fld = doc[key as keyof typeof doc] as ExtractedField | null | undefined;
        if (fld && fld.value !== null && fld.value !== undefined) {
          seen.set(key, {
            key,
            label,
            value: fmtValue(key, fld.value, dealCurrency),
            source: `${doc.doc_type.replace("_", " ")} · p.${fld.evidence?.page_number ?? 1}`,
            group: GROUPS[key],
            evidence: fld.evidence,
          });
        }
      }
    }
    const q = searchQuery.trim().toLowerCase();
    return Array.from(seen.values()).filter(
      (item) =>
        !q ||
        item.label.toLowerCase().includes(q) ||
        item.value.toLowerCase().includes(q)
    );
  }, [deal, dealCurrency, conflictFieldSet, searchQuery]);

  const allLineItems: UiLineItem[] = useMemo(() => {
    if (!deal) return [];
    const ordered = [...deal.documents].reverse();
    const firstWithItems = ordered.find((d) => d.line_items && d.line_items.length > 0);
    if (!firstWithItems) return [];
    return firstWithItems.line_items.map((item) => ({
      ...item,
      sourceDocId: firstWithItems.source_doc_id,
      docType: firstWithItems.doc_type,
    }));
  }, [deal]);

  const statedLineTotal = useMemo(() => {
    if (!deal) return null;
    const raw =
      deal.validation.resolved_terms.total_contract_value ??
      deal.validation.resolved_terms.annual_recurring_revenue;
    const n = Number(raw);
    return raw !== undefined && raw !== null && !Number.isNaN(n) ? n : null;
  }, [deal]);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (e.key === "Escape") {
        setHighlight(null);
        setHighlightLabel(null);
        return;
      }
      if (!uiConflicts.length) return;
      if (e.key.toLowerCase() === "j" || e.key.toLowerCase() === "k") {
        const dir = e.key.toLowerCase() === "j" ? 1 : -1;
        const currIdx = Math.max(
          0,
          uiConflicts.findIndex((c) => c.id === selectedConflictId)
        );
        const nextIdx = (currIdx + dir + uiConflicts.length) % uiConflicts.length;
        const nextConflict = uiConflicts[nextIdx];
        if (nextConflict) {
          setActiveTab("terms");
          jumpToConflict(nextConflict.id);
        }
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const resolvedCount = uiConflicts.filter((c) => resolved[c.id]).length;
  const allResolved = resolvedCount === uiConflicts.length;

  const truthRows = useMemo(() => {
    if (!deal) return [];
    const base: Record<string, unknown> = { ...deal.validation.resolved_terms };
    uiConflicts.forEach((c) => {
      if (choices[c.id] === "custom" && (overrides[c.fieldName] ?? "").trim()) {
        base[c.fieldName] = overrides[c.fieldName].trim();
      } else {
        const opt = c.options.find((o) => o.id === choices[c.id]) ?? c.options[1];
        base[c.fieldName] = opt.rawValue;
      }
    });
    Object.entries(overrides).forEach(([k, v]) => {
      if (v.trim() !== "") base[k] = v.trim();
    });
    const isPending = (key: string) =>
      conflictFieldSet.has(key) && !resolved[key];
    return [
      {
        label: "Total Contract Value",
        value: fmtValue(
          "total_contract_value",
          base.total_contract_value ?? base.annual_recurring_revenue ?? base.minimum_annual_commitment,
          String(base.currency ?? dealCurrency)
        ),
        pending: isPending("total_contract_value"),
      },
      {
        label: "Payment Terms",
        value: fmtValue("payment_terms_days", base.payment_terms_days),
        pending: isPending("payment_terms_days"),
      },
      {
        label: "Billing Cycle",
        value: fmtValue("billing_cycle", base.billing_cycle),
        pending: isPending("billing_cycle"),
      },
      {
        label: "Start Date",
        value: fmtValue("effective_date", base.effective_date),
        pending: isPending("effective_date"),
      },
      {
        label: "End Date",
        value: fmtValue("end_date", base.end_date),
        pending: isPending("end_date"),
      },
      {
        label: "Renewal Notice",
        value: fmtValue("renewal_notice_days", base.renewal_notice_days),
        pending: isPending("renewal_notice_days"),
      },
    ];
  }, [deal, uiConflicts, choices, overrides, conflictFieldSet, resolved]);

  function jumpToConflict(conflictId: string) {
    setSelectedConflictId(conflictId);
    if (!deal) return;
    const raw = deal.validation.conflicts.find((c) => c.field_name === conflictId);
    if (!raw) return;
    const doc = deal.documents.find((d) => d.source_doc_id === raw.higher_doc_id);
    const fld = doc?.[raw.field_name as keyof typeof doc] as ExtractedField | undefined;
    if (fld?.evidence) {
      setActiveDoc(fld.evidence.source_doc_id);
      setActivePage(fld.evidence.page_number);
      setHighlight(fld.evidence);
      setHighlightLabel(LABELS[raw.field_name] ?? raw.field_name);
    }
  }

  function acceptAll() {
    const nextChoices: Record<string, string> = {};
    const nextResolved: Record<string, boolean> = {};
    uiConflicts.forEach((c) => {
      nextChoices[c.id] = "high";
      nextResolved[c.id] = true;
    });
    setChoices(nextChoices);
    setResolved(nextResolved);
  }

  const currentPayloadOverrides = useMemo(() => {
    const out: Record<string, unknown> = {};
    uiConflicts.forEach((c) => {
      if (choices[c.id] !== "custom") {
        const opt = c.options.find((o) => o.id === choices[c.id]) ?? c.options[1];
        out[c.fieldName] = opt.rawValue;
      }
    });
    Object.entries(overrides).forEach(([k, raw]) => {
      if (raw.trim() === "") return;
      if (raw.toLowerCase() === "true" || raw.toLowerCase() === "false") {
        out[k] = raw.toLowerCase() === "true";
      } else if (!Number.isNaN(Number(raw)) && k !== "effective_date" && k !== "end_date") {
        out[k] = Number(raw);
      } else {
        out[k] = raw.trim();
      }
    });
    return out;
  }, [uiConflicts, choices, overrides]);

  const currentSnapshot = useMemo(
    () => JSON.stringify(currentPayloadOverrides),
    [currentPayloadOverrides]
  );

  const isAlreadyApproved =
    deal?.status === "APPROVED" && approvedSnapshot === currentSnapshot;
  const isAlreadyRejected = deal?.status === "REJECTED";

  async function submitDecision(action: "APPROVE" | "REJECT") {
    if (!deal || isSubmittingDecision) return;
    if (action === "APPROVE" && isAlreadyApproved) return;
    if (action === "REJECT" && isAlreadyRejected) return;
    setIsSubmittingDecision(true);
    setError(null);

    const payloadOverrides = currentPayloadOverrides;

    const endpoint = isSampleDeal
      ? `${API_URL}/api/v1/samples/${encodeURIComponent(deal.deal_id)}/decision`
      : `${API_URL}/api/v1/deals/${encodeURIComponent(deal.thread_id)}/approve`;

    try {
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          approved_by: email.trim() || "finance-reviewer",
          overrides: Object.keys(payloadOverrides).length ? payloadOverrides : undefined,
        }),
      });
      if (!resp.ok) throw new Error(`Decision failed (${resp.status})`);
      const updated: DealAnalysisResponse = await resp.json();
      setDeal(updated);
      setInsightsVersion((v) => v + 1);
      if (action === "APPROVE") {
        setApprovedSnapshot(currentSnapshot);
        notify("Billing plan generated!");
      } else {
        setApprovedSnapshot(null);
        notify("Deal rejected.");
      }
      if (isSampleDeal) await refreshAudit(deal.deal_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision failed.");
    } finally {
      setIsSubmittingDecision(false);
    }
  }

  const customerName = String(deal?.validation.resolved_terms.customer_name ?? "");
  const vendorName = String(deal?.validation.resolved_terms.vendor_name ?? "");
  const issuesCount = deal?.validation.issues.length ?? 0;

  return (
    <div className="appShell">
      <Sidebar activeTab={activeTab} onSelectTab={setActiveTab} />
      <div className="main">
        <Topbar
          customerName={customerName}
          samples={samples}
          activeDealId={deal?.deal_id ?? ""}
          isSampleDeal={isSampleDeal}
          isLoadingDeal={isLoadingDeal}
          isUploading={isUploading}
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          onSelectSample={(id) => void loadSample(id)}
          onUploadFiles={(files) => void handleUploadFiles(files)}
        />

        {deal && (
          <div className="dealHeader">
            <div>
              <h1>{customerName || deal.deal_id}</h1>
              <p>
                {vendorName ? `${vendorName} · ` : ""}
                {deal.documents.length} document{deal.documents.length === 1 ? "" : "s"} analyzed
              </p>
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

        {error && (
          <div className="bannerAlert danger">
            <AlertIcon size={15} /> {error}
          </div>
        )}

        {isUploading && uploadStage && (
          <div className="uploadProgressBanner" role="status" aria-live="polite">
            <div className="uploadProgressTop">
              <strong>{uploadStage.label}</strong>
              <span className="sourceChip">{uploadStage.pct}%</span>
            </div>
            <div className="progressBar" style={{ margin: 0 }}>
              <div
                className="progressFill"
                style={{ width: `${Math.min(100, Math.max(5, uploadStage.pct))}%` }}
              />
            </div>
          </div>
        )}

        {(isLoadingDeal || isUploading) && !deal && !uploadStage && (
          <div className="bannerAlert info">Loading contract intelligence workspace...</div>
        )}

        {deal && (
          <div className="workspace">
            <PdfViewer
              apiUrl={API_URL}
              dealId={isSampleDeal ? deal.deal_id : deal.thread_id}
              isSampleDeal={isSampleDeal}
              documents={deal.documents}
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

            <section className="reviewCol">
              <div className="tabs" role="tablist">
                {(
                  [
                    ["terms", "Terms"],
                    ["billing", "Billing Plan"],
                    ["finance", "Finance & Ops"],
                    ["stripe", "Export JSON"],
                    ["ai", "AI Copilot"],
                    ["audit", `History (${auditLogs.length})`],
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
                    rows={truthRows}
                    badgeText={
                      deal.status === "APPROVED"
                        ? "Approved"
                        : uiConflicts.length === 0
                        ? "Verified"
                        : allResolved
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

                  {issuesCount > 0 && (
                    <section className="card">
                      <div className="cardHead" style={{ marginBottom: 10 }}>
                        <div>
                          <p className="sectionLabel">Validation checks</p>
                          <h2>{issuesCount} issue{issuesCount === 1 ? "" : "s"} detected</h2>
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

                  {uiConflicts.length > 0 && (
                    <section className="card">
                      <div className="cardHead">
                        <div>
                          <p className="sectionLabel">Resolve conflicts</p>
                          <h2>
                            {resolvedCount} of {uiConflicts.length} resolved
                          </h2>
                        </div>
                        <button className="textBtn" onClick={acceptAll}>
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
                        {uiConflicts.map((conflict) => (
                          <ConflictCard
                            key={conflict.id}
                            conflict={conflict}
                            choice={choices[conflict.id] ?? "high"}
                            customValue={overrides[conflict.fieldName]}
                            resolved={Boolean(resolved[conflict.id])}
                            active={selectedConflictId === conflict.id}
                            onSelect={() => jumpToConflict(conflict.id)}
                            onChoice={(optionId) => {
                              setChoices((prev) => ({ ...prev, [conflict.id]: optionId }));
                              setOverrides((prev) => {
                                const next = { ...prev };
                                delete next[conflict.fieldName];
                                return next;
                              });
                            }}
                            onAcceptSuggestion={() => {
                              setChoices((prev) => ({ ...prev, [conflict.id]: "high" }));
                              setOverrides((prev) => {
                                const next = { ...prev };
                                delete next[conflict.fieldName];
                                return next;
                              });
                              setResolved((prev) => ({ ...prev, [conflict.id]: true }));
                              setAuditLogs((prev) => [
                                {
                                  deal_id: deal.deal_id,
                                  action: "RESOLVED",
                                  actor: email.trim() || "finance-reviewer",
                                  field_name: conflict.fieldName,
                                  old_value: conflict.options[0].value,
                                  new_value: conflict.options[1].value,
                                  note: "Accepted suggested override.",
                                  created_at: new Date().toISOString(),
                                },
                                ...prev,
                              ]);
                            }}
                            onConfirm={() => {
                              const picked =
                                conflict.options.find((o) => o.id === (choices[conflict.id] ?? "high")) ??
                                conflict.options[1];
                              setResolved((prev) => ({ ...prev, [conflict.id]: true }));
                              setAuditLogs((prev) => [
                                {
                                  deal_id: deal.deal_id,
                                  action: "RESOLVED",
                                  actor: email.trim() || "finance-reviewer",
                                  field_name: conflict.fieldName,
                                  old_value: conflict.options[0].value,
                                  new_value: picked.value,
                                  note: `Confirmed ${picked.source}.`,
                                  created_at: new Date().toISOString(),
                                },
                                ...prev,
                              ]);
                            }}
                            onSaveCustom={(customVal) => {
                              setChoices((prev) => ({ ...prev, [conflict.id]: "custom" }));
                              setOverrides((prev) => ({ ...prev, [conflict.fieldName]: customVal }));
                              setResolved((prev) => ({ ...prev, [conflict.id]: true }));
                              setAuditLogs((prev) => [
                                {
                                  deal_id: deal.deal_id,
                                  action: "EDIT",
                                  actor: email.trim() || "finance-reviewer",
                                  field_name: conflict.fieldName,
                                  old_value: conflict.options[1].value,
                                  new_value: customVal,
                                  note: "Manual override entered during conflict review.",
                                  created_at: new Date().toISOString(),
                                },
                                ...prev,
                              ]);
                              notify(`Saved custom value for ${conflict.title}.`);
                            }}
                            onReopen={() =>
                              setResolved((prev) => ({ ...prev, [conflict.id]: false }))
                            }
                          />
                        ))}
                      </div>
                    </section>
                  )}

                  <VerifiedTerms
                    items={verifiedItems}
                    overrides={overrides}
                    onOverrideChange={(k, v) => setOverrides((prev) => ({ ...prev, [k]: v }))}
                    onJumpToEvidence={(ev, label) => {
                      if (!ev) return;
                      setActiveDoc(ev.source_doc_id);
                      setActivePage(ev.page_number);
                      setHighlight(ev);
                      setHighlightLabel(label);
                    }}
                  />

                  <LineItemsCard
                    items={allLineItems}
                    currency={dealCurrency}
                    statedTotal={statedLineTotal}
                    onJumpToEvidence={(ev, label) => {
                      if (!ev) return;
                      setActiveDoc(ev.source_doc_id);
                      setActivePage(ev.page_number);
                      setHighlight(ev);
                      setHighlightLabel(label);
                    }}
                  />
                </>
              )}

              {activeTab === "billing" && (
                <section className="card">
                  <div className="cardHead" style={{ marginBottom: 12 }}>
                    <div>
                      <p className="sectionLabel">Billing schedule</p>
                      <h2>{deal.billing_config ? `${deal.billing_config.billing_cycle} schedule` : "Not generated yet"}</h2>
                    </div>
                    {deal.billing_config && (
                      <button
                        className="ghostBtn small"
                        onClick={() => {
                          const cfg = deal.billing_config!;
                          const csv = [
                            "period_index,label,amount,currency,payment_terms_days",
                            ...cfg.schedule.map(
                              (r) =>
                                `${r.period_index},"${r.label}",${r.amount},${r.currency},${r.payment_terms_days}`
                            ),
                          ].join("\n");
                          downloadFile(`${cfg.deal_id}-billing-schedule.csv`, csv, "text/csv");
                          notify("Downloaded CSV.");
                        }}
                      >
                        Download CSV
                      </button>
                    )}
                  </div>
                  {deal.billing_config ? (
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
                          {deal.billing_config.schedule.map((row) => (
                            <tr key={row.period_index}>
                              <td>{row.period_index}</td>
                              <td>{row.label}</td>
                              <td className="right">
                                <strong>
                                  {row.currency} {Number(row.amount).toLocaleString()}
                                </strong>
                              </td>
                              <td className="right">Net {row.payment_terms_days}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <p className="cardNote">Click Approve &amp; Generate below to create the schedule.</p>
                  )}
                </section>
              )}

              {activeTab === "stripe" && (
                <section className="card">
                  <div className="cardHead">
                    <div>
                      <p className="sectionLabel">Stripe / ERP payload</p>
                      <h2>Export JSON</h2>
                    </div>
                    {deal.billing_config && (
                      <div style={{ display: "flex", gap: 8 }}>
                        <button
                          className="ghostBtn small"
                          onClick={() => {
                            downloadFile(
                              `${deal.deal_id}-stripe-payload.json`,
                              JSON.stringify(deal.billing_config!.stripe_payload, null, 2),
                              "application/json"
                            );
                            notify("Downloaded JSON.");
                          }}
                        >
                          Download
                        </button>
                        <button
                          className="smallPrimaryBtn"
                          onClick={() => {
                            void navigator.clipboard.writeText(
                              JSON.stringify(deal.billing_config!.stripe_payload, null, 2)
                            );
                            notify("Copied JSON!");
                          }}
                        >
                          Copy JSON
                        </button>
                      </div>
                    )}
                  </div>
                  {deal.billing_config ? (
                    <pre className="jsonPre">
                      {JSON.stringify(deal.billing_config.stripe_payload, null, 2)}
                    </pre>
                  ) : (
                    <p className="cardNote">Approve the deal first to emit the Stripe-ready payload.</p>
                  )}
                </section>
              )}

              {activeTab === "finance" && (
                <FinanceToolsPanel
                  apiUrl={API_URL}
                  dealId={deal.deal_id}
                  currency={dealCurrency}
                  onNotify={notify}
                />
              )}

              {activeTab === "ai" && (
                <AiCopilotPanel
                  apiUrl={API_URL}
                  dealId={deal.deal_id}
                  insightsVersion={insightsVersion}
                  activeDealDocs={deal.documents.map((d) => d.source_doc_id)}
                  sampleDealIds={samples.map((s) => s.deal_id)}
                  onJumpToCitation={(ev, label) => {
                    setActiveDoc(ev.source_doc_id);
                    setActivePage(ev.page_number);
                    setHighlight(ev);
                    setHighlightLabel(label);
                  }}
                  onJumpCrossDeal={(targetDealId, ev, label) => {
                    void loadSample(targetDealId, {
                      keepTab: true,
                      focusEvidence: { ev, label },
                    });
                    notify(`Switched to ${targetDealId} & highlighted clause.`);
                  }}
                />
              )}

              {activeTab === "audit" && (
                <section className="card">
                  <div className="cardHead" style={{ marginBottom: 8 }}>
                    <div>
                      <p className="sectionLabel">Immutable audit trail</p>
                      <h2>Review history</h2>
                    </div>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      <button
                        className="ghostBtn small"
                        onClick={async () => {
                          try {
                            const r = await fetch(`${API_URL}/api/v1/deals/${encodeURIComponent(deal.deal_id)}/audit/verify`);
                            if (r.ok) {
                              const v = await r.json();
                              setChainStatus(v);
                              notify(v.valid ? "Audit SHA-256 hash chain verified!" : "Tampering detected!");
                            }
                          } catch {
                            notify("Could not verify chain.");
                          }
                        }}
                      >
                        Verify Chain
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
                            "application/json"
                          );
                          notify("Downloaded audit report JSON.");
                        }}
                      >
                        Download Audit Report
                      </button>
                    </div>
                  </div>
                  {chainStatus && (
                    <div
                      className={chainStatus.valid ? "bannerAlert info" : "bannerAlert danger"}
                      style={{ margin: "0 0 10px" }}
                    >
                      {chainStatus.valid ? <CheckIcon size={14} /> : <AlertIcon size={14} />}
                      <span>
                        <strong>{chainStatus.valid ? "SHA-256 Chain Verified" : "Chain Broken"}</strong>{" "}
                        · {chainStatus.entries_checked} entries · head{" "}
                        <code>{chainStatus.head_hash.slice(0, 16)}…</code>
                      </span>
                    </div>
                  )}
                  {auditLogs.length === 0 ? (
                    <p className="cardNote">No audit entries yet.</p>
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
                  {isAlreadyApproved
                    ? `Approved by ${deal.billing_config?.approved_by ?? email}`
                    : isAlreadyRejected
                    ? "Deal rejected"
                    : deal.status === "APPROVED"
                    ? "Changes detected — re-approve to update billing plan"
                    : allResolved
                    ? "All conflicts resolved"
                    : `Resolve ${uiConflicts.length - resolvedCount} more to approve`}
                </span>
                <input
                  className="emailInput"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  disabled={isAlreadyApproved}
                  aria-label="Approver email"
                />
                <button
                  className="ghostBtn"
                  disabled={isSubmittingDecision || isAlreadyRejected}
                  onClick={() => void submitDecision("REJECT")}
                >
                  {isAlreadyRejected ? "Rejected" : "Reject"}
                </button>
                <button
                  className="primaryBtn"
                  disabled={isSubmittingDecision || !allResolved || isAlreadyApproved}
                  onClick={() => void submitDecision("APPROVE")}
                  title={
                    isAlreadyApproved
                      ? "Already approved — edit a term to re-approve"
                      : allResolved
                      ? "Approve and generate"
                      : "Resolve all conflicts first"
                  }
                >
                  {isAlreadyApproved ? (
                    <>
                      <CheckIcon size={14} /> Approved
                    </>
                  ) : isSubmittingDecision ? (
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

      {toast && (
        <div className="toast" role="status">
          <CheckIcon size={14} /> {toast}
        </div>
      )}
    </div>
  );
}
