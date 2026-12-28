"use client";

import { useEffect, useState } from "react";
import { AlertIcon, CheckIcon, DownloadIcon } from "./icons";

type FinanceSubTab = "prorata" | "usage" | "ramp" | "renewals" | "lineage" | "ops";

interface FinanceToolsPanelProps {
  apiUrl: string;
  dealId: string;
  currency: string;
  onNotify: (msg: string) => void;
}

interface ProrataData {
  currency: string;
  term_start: string;
  term_end: string;
  amendment_effective_date: string;
  total_term_days: number;
  days_at_old_rate: number;
  days_at_new_rate: number;
  old_period_earned: number;
  new_period_charge: number;
  unused_old_rate_credit: number;
  blended_term_total: number;
  already_billed: number;
  net_catchup_invoice: number;
  explanation: string;
}

interface UsageData {
  currency: string;
  model: string;
  units_consumed: number;
  usage_subtotal: number;
  minimum_commitment: number;
  true_up_amount: number;
  total_invoice: number;
  effective_unit_cost: number;
  breakdown: { range_label: string; units_billed: number; unit_price: number; subtotal: number }[];
}

interface RampData {
  currency: string;
  billing_cycle: string;
  total_contract_value: number;
  average_annual_value: number;
  years: {
    year_index: number;
    calendar_year: number;
    annual_amount: number;
    per_invoice_amount: number;
    invoices_count: number;
    cumulative_total: number;
  }[];
}

interface RenewalData {
  as_of_date: string;
  total_deals_scanned: number;
  total_value_at_risk: number;
  critical_count: number;
  alerts: {
    deal_id: string;
    customer_name: string;
    currency: string;
    value_at_risk: number;
    end_date: string | null;
    notice_deadline_date: string | null;
    days_until_deadline: number | null;
    urgency: string;
    action_note: string;
  }[];
}

interface LineageData {
  deal_id: string;
  winning_doc_id: string | null;
  resolution_rule: string;
  nodes: {
    source_doc_id: string;
    doc_type: string;
    precedence_rank: number;
    effective_date: string | null;
    cross_references: string[];
    override_fields: string[];
  }[];
}

interface StripeSyncData {
  mode: string;
  idempotency_key: string;
  invoice_id: string | null;
  hosted_invoice_url: string | null;
  message: string;
  api_steps: { method: string; endpoint: string; summary: string }[];
}

interface ProviderInfo {
  provider: string;
  configured: boolean;
  role: string;
  note: string;
}

function fmtCurrency(val: number, currency: string): string {
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: (currency || "USD").toUpperCase(),
      maximumFractionDigits: val % 1 === 0 ? 0 : 2,
    }).format(val);
  } catch {
    return `${currency} ${val.toLocaleString()}`;
  }
}

export default function FinanceToolsPanel({
  apiUrl,
  dealId,
  currency,
  onNotify,
}: FinanceToolsPanelProps) {
  const [subTab, setSubTab] = useState<FinanceSubTab>("prorata");
  const [error, setError] = useState<string | null>(null);

  // Pro-rata state
  const [prorata, setProrata] = useState<ProrataData | null>(null);
  const [termStart, setTermStart] = useState("2026-02-01");
  const [termEnd, setTermEnd] = useState("2027-01-31");
  const [amendDate, setAmendDate] = useState("2026-03-15");
  const [oldAmt, setOldAmt] = useState("50000");
  const [newAmt, setNewAmt] = useState("71250");

  // Usage simulator state
  const [usageUnits, setUsageUnits] = useState("650000");
  const [usageModel, setUsageModel] = useState<"GRADUATED" | "VOLUME">("GRADUATED");
  const [minCommit, setMinCommit] = useState("24000");
  const [usageRes, setUsageRes] = useState<UsageData | null>(null);

  // Ramp planner state
  const [rampBase, setRampBase] = useState("50000");
  const [rampYears, setRampYears] = useState("3");
  const [rampUplift, setRampUplift] = useState("7");
  const [rampRes, setRampRes] = useState<RampData | null>(null);

  // Renewals, Lineage, Ops
  const [renewals, setRenewals] = useState<RenewalData | null>(null);
  const [lineage, setLineage] = useState<LineageData | null>(null);
  const [stripeRes, setStripeRes] = useState<StripeSyncData | null>(null);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [isSyncingStripe, setIsSyncingStripe] = useState(false);

  useEffect(() => {
    setError(null);
    setStripeRes(null);
    if (!dealId) return;

    Promise.all([
      fetch(`${apiUrl}/api/v1/finance/prorata/${encodeURIComponent(dealId)}`).then((r) => (r.ok ? r.json() : null)),
      fetch(`${apiUrl}/api/v1/finance/renewals`).then((r) => (r.ok ? r.json() : null)),
      fetch(`${apiUrl}/api/v1/finance/lineage/${encodeURIComponent(dealId)}`).then((r) => (r.ok ? r.json() : null)),
      fetch(`${apiUrl}/api/v1/ai/providers`).then((r) => (r.ok ? r.json() : [])),
    ])
      .then(([pr, rn, ln, pv]) => {
        if (pr) {
          setProrata(pr);
          setTermStart(pr.term_start);
          setTermEnd(pr.term_end);
          setAmendDate(pr.amendment_effective_date);
          setOldAmt(String(pr.already_billed));
          setNewAmt(String(pr.new_period_charge ? Math.round((pr.new_period_charge / Math.max(1, pr.days_at_new_rate)) * pr.total_term_days) : pr.already_billed));
        }
        if (rn) setRenewals(rn);
        if (ln) setLineage(ln);
        if (Array.isArray(pv)) setProviders(pv);
      })
      .catch(() => {
        // leave graceful defaults
      });
  }, [apiUrl, dealId]);

  async function runProrata() {
    setError(null);
    try {
      const r = await fetch(`${apiUrl}/api/v1/finance/prorata/simulate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          term_start: termStart,
          term_end: termEnd,
          amendment_effective_date: amendDate,
          old_annual_amount: Number(oldAmt) || 0,
          new_annual_amount: Number(newAmt) || 0,
          currency,
        }),
      });
      if (!r.ok) throw new Error(`Pro-rata calculation failed (${r.status})`);
      setProrata(await r.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to calculate pro-rata.");
    }
  }

  async function runUsage() {
    setError(null);
    try {
      const r = await fetch(`${apiUrl}/api/v1/finance/usage/simulate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          units_consumed: Math.max(0, Math.round(Number(usageUnits) || 0)),
          model: usageModel,
          minimum_commitment: Number(minCommit) || 0,
          currency,
        }),
      });
      if (!r.ok) throw new Error(`Usage simulation failed (${r.status})`);
      setUsageRes(await r.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to simulate usage.");
    }
  }

  async function runRamp() {
    setError(null);
    try {
      const r = await fetch(`${apiUrl}/api/v1/finance/ramp/simulate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          base_annual_amount: Number(rampBase) || 0,
          years: Math.max(1, Math.min(10, Number(rampYears) || 3)),
          annual_uplift_percent: Number(rampUplift) || 0,
          billing_cycle: "ANNUAL",
          currency,
        }),
      });
      if (!r.ok) throw new Error(`Ramp calculation failed (${r.status})`);
      setRampRes(await r.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to compute ramp.");
    }
  }

  async function syncStripe() {
    setIsSyncingStripe(true);
    setError(null);
    try {
      const r = await fetch(`${apiUrl}/api/v1/integrations/stripe/sync/${encodeURIComponent(dealId)}`, {
        method: "POST",
      });
      if (!r.ok) throw new Error(`Stripe sync failed (${r.status})`);
      const data: StripeSyncData = await r.json();
      setStripeRes(data);
      onNotify(data.mode === "LIVE_TEST_MODE" ? "Synced draft invoice to Stripe Sandbox!" : "Stripe dry-run preview generated.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Stripe sync failed.");
    } finally {
      setIsSyncingStripe(false);
    }
  }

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
        <section className="card">
          <div className="cardHead" style={{ marginBottom: 12 }}>
            <div>
              <p className="sectionLabel">Day-count Decimal engine</p>
              <h2>Mid-term amendment pro-rata</h2>
            </div>
            <button className="smallPrimaryBtn" onClick={() => void runProrata()}>
              Calculate
            </button>
          </div>
          <div className="finInputGrid">
            <label>Term Start<input type="date" value={termStart} onChange={(e) => setTermStart(e.target.value)} /></label>
            <label>Term End<input type="date" value={termEnd} onChange={(e) => setTermEnd(e.target.value)} /></label>
            <label>Amendment Date<input type="date" value={amendDate} onChange={(e) => setAmendDate(e.target.value)} /></label>
            <label>Old Annual ({currency})<input type="number" value={oldAmt} onChange={(e) => setOldAmt(e.target.value)} /></label>
            <label>New Annual ({currency})<input type="number" value={newAmt} onChange={(e) => setNewAmt(e.target.value)} /></label>
          </div>
          {prorata && (
            <>
              <div className="aiStatGrid" style={{ marginTop: 14 }}>
                <div className="aiStat">
                  <span>Old / New Days</span>
                  <strong>{prorata.days_at_old_rate}d / {prorata.days_at_new_rate}d</strong>
                </div>
                <div className="aiStat">
                  <span>Blended Total</span>
                  <strong>{fmtCurrency(prorata.blended_term_total, prorata.currency)}</strong>
                </div>
                <div className="aiStat">
                  <span>Unused Credit</span>
                  <strong>{fmtCurrency(prorata.unused_old_rate_credit, prorata.currency)}</strong>
                </div>
                <div className="aiStat">
                  <span>Net Catch-up</span>
                  <strong>{fmtCurrency(prorata.net_catchup_invoice, prorata.currency)}</strong>
                </div>
              </div>
              <p className="cardNote">{prorata.explanation}</p>
            </>
          )}
        </section>
      )}

      {subTab === "usage" && (
        <section className="card">
          <div className="cardHead" style={{ marginBottom: 12 }}>
            <div>
              <p className="sectionLabel">Graduated &amp; volume simulator</p>
              <h2>Usage tier invoice preview</h2>
            </div>
            <button className="smallPrimaryBtn" onClick={() => void runUsage()}>
              Simulate
            </button>
          </div>
          <div className="finInputGrid">
            <label>Units Consumed<input type="number" value={usageUnits} onChange={(e) => setUsageUnits(e.target.value)} /></label>
            <label>Min Commitment ({currency})<input type="number" value={minCommit} onChange={(e) => setMinCommit(e.target.value)} /></label>
            <label>Pricing Model
              <select value={usageModel} onChange={(e) => setUsageModel(e.target.value as "GRADUATED" | "VOLUME")}>
                <option value="GRADUATED">Graduated Tiers</option>
                <option value="VOLUME">Volume Tiers</option>
              </select>
            </label>
          </div>
          {usageRes && (
            <>
              <div className="aiStatGrid" style={{ marginTop: 14 }}>
                <div className="aiStat"><span>Usage Subtotal</span><strong>{fmtCurrency(usageRes.usage_subtotal, usageRes.currency)}</strong></div>
                <div className="aiStat"><span>True-up</span><strong>{fmtCurrency(usageRes.true_up_amount, usageRes.currency)}</strong></div>
                <div className="aiStat"><span>Total Invoice</span><strong>{fmtCurrency(usageRes.total_invoice, usageRes.currency)}</strong></div>
                <div className="aiStat"><span>Eff. Unit Cost</span><strong>${usageRes.effective_unit_cost.toFixed(4)}</strong></div>
              </div>
              <div className="tableScroll" style={{ marginTop: 12 }}>
                <table className="dataTable">
                  <thead><tr><th>Tier Band</th><th className="right">Units</th><th className="right">Rate</th><th className="right">Subtotal</th></tr></thead>
                  <tbody>
                    {usageRes.breakdown.map((b) => (
                      <tr key={b.range_label}>
                        <td>{b.range_label}</td>
                        <td className="right">{b.units_billed.toLocaleString()}</td>
                        <td className="right">${b.unit_price.toFixed(4)}</td>
                        <td className="right"><strong>{fmtCurrency(b.subtotal, usageRes.currency)}</strong></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      )}

      {subTab === "ramp" && (
        <section className="card">
          <div className="cardHead" style={{ marginBottom: 12 }}>
            <div>
              <p className="sectionLabel">Multi-year escalator</p>
              <h2>Ramp schedule planner</h2>
            </div>
            <button className="smallPrimaryBtn" onClick={() => void runRamp()}>
              Generate
            </button>
          </div>
          <div className="finInputGrid">
            <label>Year 1 ARR ({currency})<input type="number" value={rampBase} onChange={(e) => setRampBase(e.target.value)} /></label>
            <label>Years<input type="number" min={1} max={10} value={rampYears} onChange={(e) => setRampYears(e.target.value)} /></label>
            <label>Annual Uplift %<input type="number" step="0.5" value={rampUplift} onChange={(e) => setRampUplift(e.target.value)} /></label>
          </div>
          {rampRes && (
            <div className="tableScroll" style={{ marginTop: 14 }}>
              <table className="dataTable">
                <thead><tr><th>Year</th><th className="right">Annual Amount</th><th className="right">Cumulative TCV</th></tr></thead>
                <tbody>
                  {rampRes.years.map((y) => (
                    <tr key={y.year_index}>
                      <td>Year {y.year_index} ({y.calendar_year})</td>
                      <td className="right"><strong>{fmtCurrency(y.annual_amount, rampRes.currency)}</strong></td>
                      <td className="right">{fmtCurrency(y.cumulative_total, rampRes.currency)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {subTab === "renewals" && (
        <section className="card">
          <div className="cardHead" style={{ marginBottom: 12 }}>
            <div>
              <p className="sectionLabel">Obligation radar</p>
              <h2>Auto-renewal notice deadlines</h2>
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
                    <span className={`badge ${a.urgency === "CRITICAL" ? "danger" : a.urgency === "WARNING" || a.urgency === "UPCOMING" ? "warning" : "success"}`}>
                      {a.urgency}
                    </span>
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
      )}

      {subTab === "lineage" && (
        <section className="card">
          <div className="cardHead" style={{ marginBottom: 12 }}>
            <div>
              <p className="sectionLabel">Precedence graph</p>
              <h2>Document lineage</h2>
            </div>
            {lineage?.winning_doc_id && <span className="badge accent">Winning: {lineage.winning_doc_id}</span>}
          </div>
          {lineage ? (
            <div className="aiList">
              {lineage.nodes.map((n, idx) => (
                <div key={n.source_doc_id} className="aiRowCard">
                  <div className="aiRowHead">
                    <strong>
                      {idx + 1}. {n.source_doc_id}
                    </strong>
                    <span className="sourceChip">{n.doc_type.replace("_", " ")} · Rank {n.precedence_rank}</span>
                  </div>
                  {n.override_fields.length > 0 && (
                    <p>Overrides: <strong>{n.override_fields.join(", ")}</strong></p>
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
      )}

      {subTab === "ops" && (
        <>
          <section className="card">
            <div className="cardHead" style={{ marginBottom: 12 }}>
              <div>
                <p className="sectionLabel">Finance actions</p>
                <h2>Approval Memo &amp; Stripe Sandbox</h2>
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
              <button className="ghostBtn small" onClick={() => void syncStripe()} disabled={isSyncingStripe}>
                {isSyncingStripe ? "Syncing..." : "Sync Stripe Sandbox"}
              </button>
            </div>
            {stripeRes && (
              <div className="aiRowCard" style={{ marginTop: 12 }}>
                <div className="aiRowHead">
                  <strong>Stripe Result</strong>
                  <span className={`badge ${stripeRes.mode === "LIVE_TEST_MODE" ? "success" : "accent"}`}>
                    {stripeRes.mode.replace(/_/g, " ")}
                  </span>
                </div>
                <p>{stripeRes.message}</p>
                <div className="agentFindingList">
                  {stripeRes.api_steps.map((s) => (
                    <span key={s.endpoint} className="sourceChip" style={{ width: "fit-content" }}>
                      {s.method} {s.endpoint} — {s.summary}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </section>

          <section className="card">
            <div className="cardHead" style={{ marginBottom: 10 }}>
              <div>
                <p className="sectionLabel">Multi-provider LLM router</p>
                <h2>Provider readiness</h2>
              </div>
            </div>
            <div className="aiList">
              {providers.map((p) => (
                <div key={p.provider} className="aiRowCard">
                  <div className="aiRowHead">
                    <strong style={{ display: "inline-flex", alignItems: "center", gap: 6, textTransform: "capitalize" }}>
                      {p.configured ? <CheckIcon size={13} /> : <AlertIcon size={13} />}
                      {p.provider} ({p.role.replace(/_/g, " ")})
                    </strong>
                    <span className={`badge ${p.configured ? "success" : "neutral"}`}>
                      {p.configured ? "Ready" : "Hook ready"}
                    </span>
                  </div>
                  <p>{p.note}</p>
                </div>
              ))}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
