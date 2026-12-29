"use client";

import { useEffect, useRef, useState } from "react";
import { AlertIcon, CheckIcon, DownloadIcon } from "@/components/layout/icons";
import { postJson } from "@/lib/api";
import { fmtCurrency, toneForLevel } from "@/lib/format";
import type { LineageData, ProviderInfo, RenewalData, StripeSyncData } from "@/types/finance";

export function RenewalsTab({ renewals }: { renewals: RenewalData | null }) {
  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 12 }}>
        <div>
          <p className="sectionLabel">Renewals</p>
          <h2>Notice deadlines</h2>
        </div>
        {renewals && (
          <span className="badge warning">
            {fmtCurrency(renewals.total_value_at_risk, "USD")} at risk
          </span>
        )}
      </div>
      {renewals ? (
        <div className="aiList">
          {renewals.alerts.map((a) => (
            <div key={a.deal_id} className="aiRowCard">
              <div className="aiRowHead">
                <strong>{a.customer_name}</strong>
                <span className={`badge ${toneForLevel(a.urgency)}`}>{a.urgency}</span>
              </div>
              <p>{a.action_note}</p>
              {a.value_at_risk > 0 && (
                <span className="sourceChip">
                  {fmtCurrency(a.value_at_risk, a.currency)} · End {a.end_date ?? "—"}
                </span>
              )}
            </div>
          ))}
        </div>
      ) : (
        <p className="cardNote">Loading renewal deadlines...</p>
      )}
    </section>
  );
}

export function LineageTab({ lineage }: { lineage: LineageData | null }) {
  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 12 }}>
        <div>
          <p className="sectionLabel">Precedence graph</p>
          <h2>Document lineage</h2>
        </div>
        {lineage?.winning_doc_id && (
          <span className="badge accent">Winning: {lineage.winning_doc_id}</span>
        )}
      </div>
      {lineage ? (
        <div className="aiList">
          {lineage.nodes.map((n, idx) => (
            <div key={n.source_doc_id} className="aiRowCard">
              <div className="aiRowHead">
                <strong>
                  {idx + 1}. {n.source_doc_id}
                </strong>
                <span className="sourceChip">
                  {n.doc_type.replace("_", " ")} · Rank {n.precedence_rank}
                </span>
              </div>
              {n.override_fields.length > 0 && (
                <p>
                  Overrides: <strong>{n.override_fields.join(", ")}</strong>
                </p>
              )}
              {n.cross_references.length > 0 && (
                <span className="sourceChip">Refs: {n.cross_references.join(" · ")}</span>
              )}
            </div>
          ))}
        </div>
      ) : (
        <p className="cardNote">Loading lineage graph...</p>
      )}
    </section>
  );
}

export function OpsTab({
  apiUrl,
  dealId,
  providers,
  onNotify,
  onError,
}: {
  apiUrl: string;
  dealId: string;
  providers: ProviderInfo[];
  onNotify: (msg: string) => void;
  onError: (msg: string | null) => void;
}) {
  const [stripeRes, setStripeRes] = useState<StripeSyncData | null>(null);
  const [isSyncing, setIsSyncing] = useState(false);
  const ctrlRef = useRef<AbortController | null>(null);

  useEffect(() => {
    ctrlRef.current?.abort();
    ctrlRef.current = null;
    setIsSyncing(false);
    setStripeRes(null);
    return () => {
      ctrlRef.current?.abort();
    };
  }, [dealId]);

  async function syncStripe() {
    ctrlRef.current?.abort();
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;
    setIsSyncing(true);
    onError(null);
    try {
      const data = await postJson<StripeSyncData>(
        `${apiUrl}/api/v1/integrations/stripe/sync/${encodeURIComponent(dealId)}`,
        {},
        ctrl.signal,
      );
      if (ctrl.signal.aborted) return;
      setStripeRes(data);
      onNotify(
        data.mode === "LIVE_TEST_MODE"
          ? "Synced draft invoice to Stripe Sandbox!"
          : "Stripe dry-run preview generated.",
      );
    } catch (e) {
      if ((e as Error)?.name === "AbortError") return;
      onError(e instanceof Error ? e.message : "Stripe sync failed.");
    } finally {
      if (ctrlRef.current === ctrl) setIsSyncing(false);
    }
  }

  return (
    <>
      <section className="card">
        <div className="cardHead" style={{ marginBottom: 12 }}>
          <div>
            <p className="sectionLabel">Actions</p>
            <h2>Memo &amp; Stripe</h2>
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <a
            className="smallPrimaryBtn"
            style={{ textDecoration: "none" }}
            href={`${apiUrl}/api/v1/deals/${encodeURIComponent(dealId)}/memo.pdf`}
            target="_blank"
            rel="noreferrer"
          >
            <DownloadIcon size={14} /> Download PDF Memo
          </a>
          <button className="ghostBtn small" onClick={() => void syncStripe()} disabled={isSyncing}>
            {isSyncing ? "Syncing..." : "Sync Stripe Sandbox"}
          </button>
        </div>
        {stripeRes && (
          <div className="aiRowCard" style={{ marginTop: 12 }}>
            <div className="aiRowHead">
              <strong>Stripe Result</strong>
              <span
                className={`badge ${stripeRes.mode === "LIVE_TEST_MODE" ? "success" : "accent"}`}
              >
                {stripeRes.mode.replace(/_/g, " ")}
              </span>
            </div>
            <p>{stripeRes.message}</p>
            <details className="compactDisclosure">
              <summary>API steps ({stripeRes.api_steps.length})</summary>
              <div className="agentFindingList" style={{ marginTop: 6 }}>
                {stripeRes.api_steps.map((s) => (
                  <span key={s.endpoint} className="sourceChip" style={{ width: "fit-content" }}>
                    {s.method} {s.endpoint}
                  </span>
                ))}
              </div>
            </details>
          </div>
        )}
      </section>

      <section className="card">
        <div className="cardHead" style={{ marginBottom: 10 }}>
          <div>
            <p className="sectionLabel">Router</p>
            <h2>LLM providers</h2>
          </div>
        </div>
        <div className="aiList">
          {providers.map((p) => (
            <div key={p.provider} className="aiRowCard">
              <div className="aiRowHead">
                <strong
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    textTransform: "capitalize",
                  }}
                >
                  {p.configured ? <CheckIcon size={13} /> : <AlertIcon size={13} />}
                  {p.provider}
                </strong>
                <span className={`badge ${p.configured ? "success" : "neutral"}`}>
                  {p.configured ? "Ready" : "Standby"}
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>
    </>
  );
}
