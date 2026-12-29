"use client";

import { useEffect, useState } from "react";
import {
  CpuIcon,
  DiffIcon,
  ShieldIcon,
  SparklesIcon,
} from "@/components/layout/icons";
import type {
  ClauseEvidence,
  DealInsightsResponse,
} from "@/types/contract";
import AgentTab from "./AgentTab";
import MultiAgentTab from "./MultiAgentTab";
import RagTab from "./RagTab";
import { ClauseDiffTab, RisksTab } from "./RisksDiffTabs";

const INSIGHTS_CACHE = new Map<string, DealInsightsResponse>();
const MAX_INSIGHTS_CACHE = 24;

function setInsightsCache(dealId: string, cacheKey: string, data: DealInsightsResponse) {
  for (const k of Array.from(INSIGHTS_CACHE.keys())) {
    if (k.startsWith(`${dealId}:`) && k !== cacheKey) INSIGHTS_CACHE.delete(k);
  }
  INSIGHTS_CACHE.set(cacheKey, data);
  while (INSIGHTS_CACHE.size > MAX_INSIGHTS_CACHE) {
    const oldest = INSIGHTS_CACHE.keys().next().value;
    if (oldest) INSIGHTS_CACHE.delete(oldest);
    else break;
  }
}

type AiSubTab = "agent" | "rag" | "risks" | "diff" | "agents";

interface AiCopilotPanelProps {
  apiUrl: string;
  dealId: string;
  insightsVersion: number;
  activeDealDocs: string[];
  sampleDealIds: string[];
  onJumpToCitation: (ev: ClauseEvidence, label: string) => void;
  onJumpCrossDeal: (targetDealId: string, ev: ClauseEvidence, label: string) => void;
  onOpenFinanceTab?: () => void;
  onNotify?: (msg: string) => void;
}

export default function AiCopilotPanel({
  apiUrl,
  dealId,
  insightsVersion,
  activeDealDocs,
  sampleDealIds,
  onJumpToCitation,
  onJumpCrossDeal,
  onOpenFinanceTab,
  onNotify,
}: AiCopilotPanelProps) {
  const [subTab, setSubTab] = useState<AiSubTab>("agent");
  const [insights, setInsights] = useState<DealInsightsResponse | null>(null);
  const [isLoadingInsights, setIsLoadingInsights] = useState(false);

  useEffect(() => {
    if (!dealId) return;
    const cacheKey = `${dealId}:v${insightsVersion}`;
    const cached = INSIGHTS_CACHE.get(cacheKey);
    if (cached) {
      setInsights(cached);
      setIsLoadingInsights(false);
      return;
    }

    const ctrl = new AbortController();
    setInsights(null);
    setIsLoadingInsights(true);

    fetch(`${apiUrl}/api/v1/ai/insights/${encodeURIComponent(dealId)}`, {
      signal: ctrl.signal,
    })
      .then((r) => (r.ok ? (r.json() as Promise<DealInsightsResponse>) : null))
      .then((data) => {
        if (ctrl.signal.aborted || !data) return;
        setInsightsCache(dealId, cacheKey, data);
        setInsights(data);
      })
      .catch(() => {
        // ignore abort / offline gracefully
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setIsLoadingInsights(false);
      });

    return () => ctrl.abort();
  }, [apiUrl, dealId, insightsVersion]);

  const riskCount =
    (insights?.anomalies.findings.length ?? 0) + (insights?.diff.risk_traps.length ?? 0);
  const diffCount = insights?.diff.diff_items.length ?? 0;

  return (
    <div className="aiStack">
      <div className="aiSubTabs" role="tablist" aria-label="AI Intelligence sections">
        <button
          role="tab"
          aria-selected={subTab === "agent"}
          className={subTab === "agent" ? "aiSubTab active" : "aiSubTab"}
          onClick={() => setSubTab("agent")}
        >
          <CpuIcon size={14} /> Agent (13)
        </button>
        <button
          role="tab"
          aria-selected={subTab === "rag"}
          className={subTab === "rag" ? "aiSubTab active" : "aiSubTab"}
          onClick={() => setSubTab("rag")}
        >
          <SparklesIcon size={14} /> Ask RAG
        </button>
        <button
          role="tab"
          aria-selected={subTab === "risks"}
          className={subTab === "risks" ? "aiSubTab active" : "aiSubTab"}
          onClick={() => setSubTab("risks")}
        >
          <ShieldIcon size={14} /> Risks ({riskCount})
        </button>
        <button
          role="tab"
          aria-selected={subTab === "diff"}
          className={subTab === "diff" ? "aiSubTab active" : "aiSubTab"}
          onClick={() => setSubTab("diff")}
        >
          <DiffIcon size={14} /> Diff ({diffCount})
        </button>
        <button
          role="tab"
          aria-selected={subTab === "agents"}
          className={subTab === "agents" ? "aiSubTab active" : "aiSubTab"}
          onClick={() => setSubTab("agents")}
        >
          <CpuIcon size={14} /> 4-Agent
        </button>
      </div>

      {subTab === "agent" && (
        <AgentTab
          apiUrl={apiUrl}
          dealId={dealId}
          onOpenFinanceTab={onOpenFinanceTab}
          onNotify={onNotify}
        />
      )}

      {subTab === "rag" && (
        <RagTab
          apiUrl={apiUrl}
          dealId={dealId}
          activeDealDocs={activeDealDocs}
          sampleDealIds={sampleDealIds}
          onJumpToCitation={onJumpToCitation}
          onJumpCrossDeal={onJumpCrossDeal}
        />
      )}

      {subTab === "risks" && (
        <RisksTab
          calibration={insights?.calibration ?? null}
          anomalies={insights?.anomalies ?? null}
          diffReport={insights?.diff ?? null}
          feedback={insights?.feedback ?? null}
          isLoading={isLoadingInsights}
        />
      )}

      {subTab === "diff" && <ClauseDiffTab diffReport={insights?.diff ?? null} />}

      {subTab === "agents" && <MultiAgentTab apiUrl={apiUrl} dealId={dealId} />}
    </div>
  );
}
