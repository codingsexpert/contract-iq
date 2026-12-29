"use client";

import { useEffect, useState } from "react";
import { postJson } from "@/lib/api";
import { fmtCurrency } from "@/lib/format";
import type { ProrataData, RampData, UsageData } from "@/types/finance";

export function ProrataTab({
  apiUrl,
  currency,
  defaultProrata,
  onError,
}: {
  apiUrl: string;
  currency: string;
  defaultProrata: ProrataData | null;
  onError: (msg: string | null) => void;
}) {
  const [prorata, setProrata] = useState<ProrataData | null>(defaultProrata);
  const [termStart, setTermStart] = useState("2026-02-01");
  const [termEnd, setTermEnd] = useState("2027-01-31");
  const [amendDate, setAmendDate] = useState("2026-03-15");
  const [oldAmt, setOldAmt] = useState("50000");
  const [newAmt, setNewAmt] = useState("71250");

  useEffect(() => {
    if (!defaultProrata) return;
    setProrata(defaultProrata);
    setTermStart(defaultProrata.term_start);
    setTermEnd(defaultProrata.term_end);
    setAmendDate(defaultProrata.amendment_effective_date);
    setOldAmt(String(defaultProrata.already_billed));
    const derivedNew = defaultProrata.new_period_charge
      ? Math.round(
          (defaultProrata.new_period_charge / Math.max(1, defaultProrata.days_at_new_rate)) *
            defaultProrata.total_term_days,
        )
      : defaultProrata.already_billed;
    setNewAmt(String(derivedNew));
  }, [defaultProrata]);

  async function runProrata() {
    onError(null);
    try {
      const data = await postJson<ProrataData>(`${apiUrl}/api/v1/finance/prorata/simulate`, {
        term_start: termStart,
        term_end: termEnd,
        amendment_effective_date: amendDate,
        old_annual_amount: Number(oldAmt) || 0,
        new_annual_amount: Number(newAmt) || 0,
        currency,
      });
      setProrata(data);
    } catch (e) {
      onError(e instanceof Error ? e.message : "Failed to calculate pro-rata.");
    }
  }

  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 12 }}>
        <div>
          <p className="sectionLabel">Pro-rata</p>
          <h2>Amendment billing</h2>
        </div>
        <button className="smallPrimaryBtn" onClick={() => void runProrata()}>
          Calculate
        </button>
      </div>
      <div className="finInputGrid">
        <label>
          Term Start
          <input type="date" value={termStart} onChange={(e) => setTermStart(e.target.value)} />
        </label>
        <label>
          Term End
          <input type="date" value={termEnd} onChange={(e) => setTermEnd(e.target.value)} />
        </label>
        <label>
          Amendment Date
          <input type="date" value={amendDate} onChange={(e) => setAmendDate(e.target.value)} />
        </label>
        <label>
          Old Annual ({currency})
          <input type="number" value={oldAmt} onChange={(e) => setOldAmt(e.target.value)} />
        </label>
        <label>
          New Annual ({currency})
          <input type="number" value={newAmt} onChange={(e) => setNewAmt(e.target.value)} />
        </label>
      </div>
      {prorata && (
        <>
          <div className="aiStatGrid" style={{ marginTop: 14 }}>
            <div className="aiStat">
              <span>Old / New Days</span>
              <strong>
                {prorata.days_at_old_rate}d / {prorata.days_at_new_rate}d
              </strong>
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
          <details className="compactDisclosure" style={{ marginTop: 10 }}>
            <summary>Calculation breakdown</summary>
            <p className="cardNote" style={{ marginTop: 6 }}>{prorata.explanation}</p>
          </details>
        </>
      )}
    </section>
  );
}

export function UsageTiersTab({
  apiUrl,
  currency,
  onError,
}: {
  apiUrl: string;
  currency: string;
  onError: (msg: string | null) => void;
}) {
  const [usageUnits, setUsageUnits] = useState("650000");
  const [usageModel, setUsageModel] = useState<"GRADUATED" | "VOLUME">("GRADUATED");
  const [minCommit, setMinCommit] = useState("24000");
  const [usageRes, setUsageRes] = useState<UsageData | null>(null);

  async function runUsage() {
    onError(null);
    try {
      const data = await postJson<UsageData>(`${apiUrl}/api/v1/finance/usage/simulate`, {
        units_consumed: Math.max(0, Math.round(Number(usageUnits) || 0)),
        model: usageModel,
        minimum_commitment: Number(minCommit) || 0,
        currency,
      });
      setUsageRes(data);
    } catch (e) {
      onError(e instanceof Error ? e.message : "Failed to simulate usage.");
    }
  }

  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 12 }}>
        <div>
          <p className="sectionLabel">Usage</p>
          <h2>Tier simulator</h2>
        </div>
        <button className="smallPrimaryBtn" onClick={() => void runUsage()}>
          Simulate
        </button>
      </div>
      <div className="finInputGrid">
        <label>
          Units Consumed
          <input type="number" value={usageUnits} onChange={(e) => setUsageUnits(e.target.value)} />
        </label>
        <label>
          Min Commitment ({currency})
          <input type="number" value={minCommit} onChange={(e) => setMinCommit(e.target.value)} />
        </label>
        <label>
          Pricing Model
          <select
            value={usageModel}
            onChange={(e) => setUsageModel(e.target.value as "GRADUATED" | "VOLUME")}
          >
            <option value="GRADUATED">Graduated Tiers</option>
            <option value="VOLUME">Volume Tiers</option>
          </select>
        </label>
      </div>
      {usageRes && (
        <>
          <div className="aiStatGrid" style={{ marginTop: 14 }}>
            <div className="aiStat">
              <span>Usage Subtotal</span>
              <strong>{fmtCurrency(usageRes.usage_subtotal, usageRes.currency)}</strong>
            </div>
            <div className="aiStat">
              <span>True-up</span>
              <strong>{fmtCurrency(usageRes.true_up_amount, usageRes.currency)}</strong>
            </div>
            <div className="aiStat">
              <span>Total Invoice</span>
              <strong>{fmtCurrency(usageRes.total_invoice, usageRes.currency)}</strong>
            </div>
            <div className="aiStat">
              <span>Eff. Unit Cost</span>
              <strong>${usageRes.effective_unit_cost.toFixed(4)}</strong>
            </div>
          </div>
          <div className="tableScroll" style={{ marginTop: 12 }}>
            <table className="dataTable">
              <thead>
                <tr>
                  <th>Tier Band</th>
                  <th className="right">Units</th>
                  <th className="right">Rate</th>
                  <th className="right">Subtotal</th>
                </tr>
              </thead>
              <tbody>
                {usageRes.breakdown.map((b) => (
                  <tr key={b.range_label}>
                    <td>{b.range_label}</td>
                    <td className="right">{b.units_billed.toLocaleString()}</td>
                    <td className="right">${b.unit_price.toFixed(4)}</td>
                    <td className="right">
                      <strong>{fmtCurrency(b.subtotal, usageRes.currency)}</strong>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

export function RampTab({
  apiUrl,
  currency,
  onError,
}: {
  apiUrl: string;
  currency: string;
  onError: (msg: string | null) => void;
}) {
  const [rampBase, setRampBase] = useState("50000");
  const [rampYears, setRampYears] = useState("3");
  const [rampUplift, setRampUplift] = useState("7");
  const [rampRes, setRampRes] = useState<RampData | null>(null);

  async function runRamp() {
    onError(null);
    try {
      const data = await postJson<RampData>(`${apiUrl}/api/v1/finance/ramp/simulate`, {
        base_annual_amount: Number(rampBase) || 0,
        years: Math.max(1, Math.min(10, Number(rampYears) || 3)),
        annual_uplift_percent: Number(rampUplift) || 0,
        billing_cycle: "ANNUAL",
        currency,
      });
      setRampRes(data);
    } catch (e) {
      onError(e instanceof Error ? e.message : "Failed to compute ramp.");
    }
  }

  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 12 }}>
        <div>
          <p className="sectionLabel">Ramp</p>
          <h2>Multi-year schedule</h2>
        </div>
        <button className="smallPrimaryBtn" onClick={() => void runRamp()}>
          Generate
        </button>
      </div>
      <div className="finInputGrid">
        <label>
          Year 1 ARR ({currency})
          <input type="number" value={rampBase} onChange={(e) => setRampBase(e.target.value)} />
        </label>
        <label>
          Years
          <input
            type="number"
            min={1}
            max={10}
            value={rampYears}
            onChange={(e) => setRampYears(e.target.value)}
          />
        </label>
        <label>
          Annual Uplift %
          <input
            type="number"
            step="0.5"
            value={rampUplift}
            onChange={(e) => setRampUplift(e.target.value)}
          />
        </label>
      </div>
      {rampRes && (
        <div className="tableScroll" style={{ marginTop: 14 }}>
          <table className="dataTable">
            <thead>
              <tr>
                <th>Year</th>
                <th className="right">Annual Amount</th>
                <th className="right">Cumulative TCV</th>
              </tr>
            </thead>
            <tbody>
              {rampRes.years.map((y) => (
                <tr key={y.year_index}>
                  <td>
                    Year {y.year_index} ({y.calendar_year})
                  </td>
                  <td className="right">
                    <strong>{fmtCurrency(y.annual_amount, rampRes.currency)}</strong>
                  </td>
                  <td className="right">{fmtCurrency(y.cumulative_total, rampRes.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
