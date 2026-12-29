"use client";

import { useEffect, useState } from "react";
import { AlertIcon } from "@/components/layout/icons";
import type { LineageData, ProrataData, ProviderInfo, RenewalData } from "@/types/finance";
import { ProrataTab, RampTab, UsageTiersTab } from "./CalculatorsTabs";
import { LineageTab, OpsTab, RenewalsTab } from "./PortfolioOpsTabs";

type FinanceSubTab = "prorata" | "usage" | "ramp" | "renewals" | "lineage" | "ops";

// Bounded per-deal & portfolio caches avoid redundant fetches and prevent error poisoning
const DEAL_FINANCE_CACHE = new Map<
  string,
  { prorata: ProrataData | null; lineage: LineageData | null }
>();
const MAX_FINANCE_CACHE = 24;
let PORTFOLIO_CACHE: { ts: number; renewals: RenewalData | null; providers: ProviderInfo[] } | null = null;
const PORTFOLIO_TTL_MS = 120_000;

interface FinanceToolsPanelProps {
  apiUrl: string;
  dealId: string;
  currency: string;
  onNotify: (msg: string) => void;
}

export default function FinanceToolsPanel({
  apiUrl,
  dealId,
  currency,
  onNotify,
}: FinanceToolsPanelProps) {
  const [subTab, setSubTab] = useState<FinanceSubTab>("prorata");
  const [error, setError] = useState<string | null>(null);
  const [prorata, setProrata] = useState<ProrataData | null>(null);
  const [lineage, setLineage] = useState<LineageData | null>(null);
  const [renewals, setRenewals] = useState<RenewalData | null>(PORTFOLIO_CACHE?.renewals ?? null);
  const [providers, setProviders] = useState<ProviderInfo[]>(PORTFOLIO_CACHE?.providers ?? []);

  useEffect(() => {
    setError(null);
    if (!dealId) return;

    const cachedDeal = DEAL_FINANCE_CACHE.get(dealId);
    if (cachedDeal) {
      setProrata(cachedDeal.prorata);
      setLineage(cachedDeal.lineage);
    }

    const ctrl = new AbortController();
    const tasks: Promise<void>[] = [];

    if (!cachedDeal) {
      tasks.push(
        Promise.all([
          fetch(`${apiUrl}/api/v1/finance/prorata/${encodeURIComponent(dealId)}`, { signal: ctrl.signal }).then((r) =>
            r.ok ? (r.json() as Promise<ProrataData>) : null,
          ),
          fetch(`${apiUrl}/api/v1/finance/lineage/${encodeURIComponent(dealId)}`, { signal: ctrl.signal }).then((r) =>
            r.ok ? (r.json() as Promise<LineageData>) : null,
          ),
        ]).then(([pr, ln]) => {
          if (ctrl.signal.aborted) return;
          if (pr || ln) {
            DEAL_FINANCE_CACHE.set(dealId, { prorata: pr, lineage: ln });
            while (DEAL_FINANCE_CACHE.size > MAX_FINANCE_CACHE) {
              const oldest = DEAL_FINANCE_CACHE.keys().next().value;
              if (oldest) DEAL_FINANCE_CACHE.delete(oldest);
              else break;
            }
          }
          setProrata(pr);
          setLineage(ln);
        }),
      );
    }

    const portfolioFresh = PORTFOLIO_CACHE && Date.now() - PORTFOLIO_CACHE.ts < PORTFOLIO_TTL_MS;
    if (!portfolioFresh) {
      tasks.push(
        Promise.all([
          fetch(`${apiUrl}/api/v1/finance/renewals`, { signal: ctrl.signal }).then((r) =>
            r.ok ? (r.json() as Promise<RenewalData>) : null,
          ),
          fetch(`${apiUrl}/api/v1/ai/providers`, { signal: ctrl.signal }).then((r) =>
            r.ok ? (r.json() as Promise<ProviderInfo[]>) : [],
          ),
        ]).then(([rn, pv]) => {
          if (ctrl.signal.aborted) return;
          const pvList = Array.isArray(pv) ? pv : [];
          if (rn || pvList.length > 0) {
            PORTFOLIO_CACHE = { ts: Date.now(), renewals: rn, providers: pvList };
          }
          setRenewals(rn);
          setProviders(pvList);
        }),
      );
    }

    void Promise.all(tasks).catch(() => {
      // fail gracefully on abort / offline
    });

    return () => ctrl.abort();
  }, [apiUrl, dealId]);

  return (
    <div className="aiStack">
      <div className="aiSubTabs" role="tablist" aria-label="Finance and Ops sections">
        {(
          [
            ["prorata", "Pro-Rata"],
            ["usage", "Usage Tiers"],
            ["ramp", "Ramp"],
            ["renewals", `Renewals (${renewals?.critical_count ?? 0})`],
            ["lineage", "Lineage"],
            ["ops", "Stripe & Memo"],
          ] as [FinanceSubTab, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            role="tab"
            aria-selected={subTab === id}
            className={subTab === id ? "aiSubTab active" : "aiSubTab"}
            onClick={() => setSubTab(id)}
          >
            {label}
          </button>
        ))}
      </div>

      {error && (
        <div className="issueRow">
          <AlertIcon size={14} /> {error}
        </div>
      )}

      {subTab === "prorata" && (
        <ProrataTab
          apiUrl={apiUrl}
          currency={currency}
          defaultProrata={prorata}
          onError={setError}
        />
      )}
      {subTab === "usage" && (
        <UsageTiersTab apiUrl={apiUrl} currency={currency} onError={setError} />
      )}
      {subTab === "ramp" && (
        <RampTab apiUrl={apiUrl} currency={currency} onError={setError} />
      )}
      {subTab === "renewals" && <RenewalsTab renewals={renewals} />}
      {subTab === "lineage" && <LineageTab lineage={lineage} />}
      {subTab === "ops" && (
        <OpsTab
          apiUrl={apiUrl}
          dealId={dealId}
          providers={providers}
          onNotify={onNotify}
          onError={setError}
        />
      )}
    </div>
  );
}
