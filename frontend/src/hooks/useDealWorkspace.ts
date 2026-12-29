"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { PanelTab } from "@/components/layout/Sidebar";
import { API_URL, postJson, uploadDealWithProgress } from "@/lib/api";
import {
  buildLineItems,
  buildPayloadOverrides,
  buildTruthRows,
  buildUiConflicts,
  buildVerifiedItems,
} from "@/lib/deal-helpers";
import { FIELD_LABELS } from "@/lib/format";
import type {
  AuditEntry,
  ClauseEvidence,
  DealAnalysisResponse,
  ExtractedField,
  SampleDealMeta,
} from "@/types/contract";

export interface AuditChainStatus {
  valid: boolean;
  head_hash: string;
  entries_checked: number;
}

export function useDealWorkspace() {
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

  const [selectedConflictId, setSelectedConflictId] = useState("");
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [resolved, setResolved] = useState<Record<string, boolean>>({});
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const [email, setEmail] = useState("mukesh@finance.com");
  const [auditLogs, setAuditLogs] = useState<AuditEntry[]>([]);
  const [approvedSnapshot, setApprovedSnapshot] = useState<string | null>(null);
  const [insightsVersion, setInsightsVersion] = useState(0);
  const [uploadStage, setUploadStage] = useState<{ label: string; pct: number } | null>(null);
  const [chainStatus, setChainStatus] = useState<AuditChainStatus | null>(null);

  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const loadCtrlRef = useRef<AbortController | null>(null);
  const uploadCtrlRef = useRef<AbortController | null>(null);
  const activeDealIdRef = useRef("");

  const notify = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(null), 2600);
  }, []);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
      loadCtrlRef.current?.abort();
      uploadCtrlRef.current?.abort();
    };
  }, []);

  const refreshAudit = useCallback(async (dealId: string, signal?: AbortSignal) => {
    try {
      const r = await fetch(`${API_URL}/api/v1/deals/${encodeURIComponent(dealId)}/audit`, {
        signal,
      });
      if (r.ok && !signal?.aborted) setAuditLogs(await r.json());
    } catch {
      // ignore abort / transient error
    }
  }, []);

  const resetConflictState = useCallback((data: DealAnalysisResponse) => {
    const nextChoices: Record<string, string> = {};
    const nextResolved: Record<string, boolean> = {};
    data.validation.conflicts.forEach((c) => {
      nextChoices[c.field_name] = "high";
      nextResolved[c.field_name] = false;
    });
    setChoices(nextChoices);
    setResolved(nextResolved);
    setSelectedConflictId(data.validation.conflicts[0]?.field_name ?? "");
  }, []);

  const focusEvidence = useCallback((ev: ClauseEvidence | null | undefined, label: string) => {
    if (!ev) return;
    setActiveDoc(ev.source_doc_id);
    setActivePage(ev.page_number);
    setHighlight(ev);
    setHighlightLabel(label);
  }, []);

  const loadSample = useCallback(
    async (
      dealId: string,
      opts?: { keepTab?: boolean; focusEvidence?: { ev: ClauseEvidence; label: string } },
    ) => {
      loadCtrlRef.current?.abort();
      const ctrl = new AbortController();
      loadCtrlRef.current = ctrl;
      setIsLoadingDeal(true);
      setError(null);
      setHighlight(null);
      setHighlightLabel(null);
      setOverrides({});
      setApprovedSnapshot(null);
      setChainStatus(null);
      if (!opts?.keepTab) setActiveTab("terms");
      try {
        // Run deal load + audit fetch in parallel (eliminates sequential waterfall)
        const [data] = await Promise.all([
          postJson<DealAnalysisResponse>(
            `${API_URL}/api/v1/samples/${encodeURIComponent(dealId)}/load`,
            {},
            ctrl.signal,
          ),
          refreshAudit(dealId, ctrl.signal),
        ]);
        if (ctrl.signal.aborted) return;
        activeDealIdRef.current = data.deal_id;
        setDeal(data);
        setIsSampleDeal(true);
        resetConflictState(data);

        if (opts?.focusEvidence) {
          focusEvidence(opts.focusEvidence.ev, opts.focusEvidence.label);
        } else {
          const firstDoc = data.documents[data.documents.length - 1] ?? data.documents[0];
          if (firstDoc) {
            setActiveDoc(firstDoc.source_doc_id);
            setActivePage(1);
            const firstEv =
              firstDoc.payment_terms_days?.evidence ?? firstDoc.customer_name?.evidence ?? null;
            if (firstEv) {
              setHighlight(firstEv);
              setHighlightLabel(firstDoc.payment_terms_days ? "Payment Terms" : "Customer");
            }
          }
        }
      } catch (err) {
        if ((err as Error)?.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Failed to load sample deal.");
      } finally {
        if (loadCtrlRef.current === ctrl) setIsLoadingDeal(false);
      }
    },
    [focusEvidence, refreshAudit, resetConflictState],
  );

  useEffect(() => {
    const ctrl = new AbortController();
    fetch(`${API_URL}/api/v1/samples`, { signal: ctrl.signal })
      .then(async (r) => {
        if (!r.ok) throw new Error(`API error (${r.status})`);
        return r.json();
      })
      .then((data: unknown) => {
        if (ctrl.signal.aborted) return;
        if (!Array.isArray(data)) throw new Error("Invalid API response for samples.");
        const list = data as SampleDealMeta[];
        setSamples(list);
        const preferred = list.find((d) => d.deal_id === "globex_conflict") ?? list[0];
        if (preferred) void loadSample(preferred.deal_id);
      })
      .catch((err) => {
        if ((err as Error)?.name === "AbortError") return;
        setError(`Cannot reach ContractIQ API at ${API_URL}.`);
      });
    return () => ctrl.abort();
  }, [loadSample]);

  const handleUploadFiles = useCallback(
    async (files: FileList) => {
      uploadCtrlRef.current?.abort();
      const ctrl = new AbortController();
      uploadCtrlRef.current = ctrl;
      setIsUploading(true);
      setUploadStage({ label: "Validating PDF upload...", pct: 12 });
      setError(null);
      setHighlight(null);
      setHighlightLabel(null);
      setOverrides({});
      setApprovedSnapshot(null);
      setChainStatus(null);
      setActiveTab("terms");
      try {
        const data = await uploadDealWithProgress(API_URL, files, setUploadStage, ctrl.signal);
        if (ctrl.signal.aborted) return;
        activeDealIdRef.current = data.deal_id;
        setDeal(data);
        setIsSampleDeal(false);
        resetConflictState(data);
        setActiveDoc(data.documents[0]?.source_doc_id ?? "");
        setActivePage(1);
        setAuditLogs([]);
        await refreshAudit(data.deal_id, ctrl.signal);
        notify(`Analyzed ${files.length} PDF document(s).`);
      } catch (err) {
        if ((err as Error)?.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Upload failed.");
      } finally {
        if (uploadCtrlRef.current === ctrl) {
          setIsUploading(false);
          setUploadStage(null);
        }
      }
    },
    [notify, refreshAudit, resetConflictState],
  );

  const dealCurrency = String(deal?.validation.resolved_terms.currency ?? "USD");

  const uiConflicts = useMemo(
    () => buildUiConflicts(deal, dealCurrency),
    [deal, dealCurrency],
  );

  const conflictFieldSet = useMemo(
    () => new Set(uiConflicts.map((c) => c.fieldName)),
    [uiConflicts],
  );

  const verifiedItems = useMemo(
    () => buildVerifiedItems(deal, dealCurrency, conflictFieldSet, searchQuery),
    [deal, dealCurrency, conflictFieldSet, searchQuery],
  );

  const allLineItems = useMemo(() => buildLineItems(deal), [deal]);

  const statedLineTotal = useMemo(() => {
    if (!deal) return null;
    const raw =
      deal.validation.resolved_terms.total_contract_value ??
      deal.validation.resolved_terms.annual_recurring_revenue;
    const n = Number(raw);
    return raw !== undefined && raw !== null && !Number.isNaN(n) ? n : null;
  }, [deal]);

  const resolvedCount = useMemo(
    () => uiConflicts.filter((c) => resolved[c.id]).length,
    [uiConflicts, resolved],
  );
  const allResolved = resolvedCount === uiConflicts.length;

  const truthRows = useMemo(
    () =>
      buildTruthRows(
        deal,
        uiConflicts,
        choices,
        overrides,
        conflictFieldSet,
        resolved,
        dealCurrency,
      ),
    [deal, uiConflicts, choices, overrides, conflictFieldSet, resolved, dealCurrency],
  );

  const currentPayloadOverrides = useMemo(
    () => buildPayloadOverrides(uiConflicts, choices, overrides),
    [uiConflicts, choices, overrides],
  );

  const currentSnapshot = useMemo(
    () => JSON.stringify(currentPayloadOverrides),
    [currentPayloadOverrides],
  );

  const isAlreadyApproved = deal?.status === "APPROVED" && approvedSnapshot === currentSnapshot;
  const isAlreadyRejected = deal?.status === "REJECTED";

  const jumpToConflict = useCallback(
    (conflictId: string) => {
      setSelectedConflictId(conflictId);
      if (!deal) return;
      const raw = deal.validation.conflicts.find((c) => c.field_name === conflictId);
      if (!raw) return;
      const doc = deal.documents.find((d) => d.source_doc_id === raw.higher_doc_id);
      const fld = doc?.[raw.field_name as keyof typeof doc] as ExtractedField | undefined;
      focusEvidence(fld?.evidence, FIELD_LABELS[raw.field_name] ?? raw.field_name);
    },
    [deal, focusEvidence],
  );

  const acceptAll = useCallback(() => {
    const nextChoices: Record<string, string> = {};
    const nextResolved: Record<string, boolean> = {};
    uiConflicts.forEach((c) => {
      nextChoices[c.id] = "high";
      nextResolved[c.id] = true;
    });
    setChoices(nextChoices);
    setResolved(nextResolved);
  }, [uiConflicts]);

  const appendLocalAudit = useCallback(
    (entry: Omit<AuditEntry, "deal_id" | "actor" | "created_at">) => {
      if (!deal) return;
      setAuditLogs((prev) => [
        {
          deal_id: deal.deal_id,
          actor: email.trim() || "finance-reviewer",
          created_at: new Date().toISOString(),
          ...entry,
        },
        ...prev,
      ]);
    },
    [deal, email],
  );

  const submitDecision = useCallback(
    async (action: "APPROVE" | "REJECT") => {
      if (!deal || isSubmittingDecision) return;
      if (action === "APPROVE" && isAlreadyApproved) return;
      if (action === "REJECT" && isAlreadyRejected) return;
      setIsSubmittingDecision(true);
      setError(null);

      const endpoint = isSampleDeal
        ? `${API_URL}/api/v1/samples/${encodeURIComponent(deal.deal_id)}/decision`
        : `${API_URL}/api/v1/deals/${encodeURIComponent(deal.thread_id)}/approve`;

      try {
        const updated = await postJson<DealAnalysisResponse>(endpoint, {
          action,
          approved_by: email.trim() || "finance-reviewer",
          overrides: Object.keys(currentPayloadOverrides).length
            ? currentPayloadOverrides
            : undefined,
        });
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
    },
    [
      currentPayloadOverrides,
      currentSnapshot,
      deal,
      email,
      isAlreadyApproved,
      isAlreadyRejected,
      isSampleDeal,
      isSubmittingDecision,
      notify,
      refreshAudit,
    ],
  );

  const verifyAuditChain = useCallback(async () => {
    if (!deal) return;
    const requestedId = deal.deal_id;
    try {
      const r = await fetch(
        `${API_URL}/api/v1/deals/${encodeURIComponent(requestedId)}/audit/verify`,
      );
      if (r.ok && activeDealIdRef.current === requestedId) {
        const v: AuditChainStatus = await r.json();
        setChainStatus(v);
        notify(v.valid ? "Audit SHA-256 hash chain verified!" : "Tampering detected!");
      }
    } catch {
      notify("Could not verify chain.");
    }
  }, [deal, notify]);

  return {
    apiUrl: API_URL,
    samples,
    deal,
    isSampleDeal,
    isLoadingDeal,
    isUploading,
    isSubmittingDecision,
    error,
    toast,
    activeTab,
    setActiveTab,
    searchQuery,
    setSearchQuery,
    activeDoc,
    setActiveDoc,
    activePage,
    setActivePage,
    highlight,
    setHighlight,
    highlightLabel,
    setHighlightLabel,
    selectedConflictId,
    choices,
    setChoices,
    resolved,
    setResolved,
    overrides,
    setOverrides,
    email,
    setEmail,
    auditLogs,
    insightsVersion,
    uploadStage,
    chainStatus,
    dealCurrency,
    uiConflicts,
    verifiedItems,
    allLineItems,
    statedLineTotal,
    resolvedCount,
    allResolved,
    truthRows,
    isAlreadyApproved,
    isAlreadyRejected,
    notify,
    loadSample,
    handleUploadFiles,
    focusEvidence,
    jumpToConflict,
    acceptAll,
    appendLocalAudit,
    submitDecision,
    verifyAuditChain,
  };
}
