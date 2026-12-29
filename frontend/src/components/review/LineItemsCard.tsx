"use client";

import React, { useMemo } from "react";
import { fmtCurrency } from "@/lib/format";
import type { ClauseEvidence, LineItem } from "@/types/contract";
import { AlertIcon, CheckIcon } from "../layout/icons";

export interface UiLineItem extends LineItem {
  sourceDocId: string;
  docType: string;
}

interface LineItemsCardProps {
  items: UiLineItem[];
  currency: string;
  statedTotal?: number | null;
  sourceLabel?: string;
  emptyMessage?: string;
  onJumpToEvidence: (ev: ClauseEvidence | null, label: string) => void;
}

function fmtMoney(val: number | string | null | undefined, currency: string): string {
  if (val === null || val === undefined || val === "") return "—";
  const n = Number(val);
  return Number.isNaN(n) ? String(val) : fmtCurrency(n, currency);
}

function LineItemsCardInner({
  items,
  currency,
  statedTotal,
  sourceLabel,
  emptyMessage,
  onJumpToEvidence,
}: LineItemsCardProps) {
  const computedSum = useMemo(
    () =>
      items.reduce((acc, item) => {
        const n = Number(item.annual_amount ?? 0);
        return acc + (Number.isNaN(n) ? 0 : n);
      }, 0),
    [items],
  );

  if (!items.length) {
    if (!emptyMessage) return null;
    return (
      <section className="card">
        <div className="cardHead">
          <div>
            <p className="sectionLabel">Pricing table</p>
            <h2>Extracted line items (0)</h2>
          </div>
          {sourceLabel && <span className="sourceChip">{sourceLabel}</span>}
        </div>
        <p className="cardNote">{emptyMessage}</p>
      </section>
    );
  }

  const hasMismatch =
    typeof statedTotal === "number" &&
    !Number.isNaN(statedTotal) &&
    statedTotal > 0 &&
    computedSum > 0 &&
    Math.abs(computedSum - statedTotal) > 0.01;

  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 12 }}>
        <div>
          <p className="sectionLabel">Pricing table{sourceLabel ? ` · ${sourceLabel}` : ""}</p>
          <h2>Extracted line items ({items.length})</h2>
        </div>
        {computedSum > 0 && (
          <span
            className={hasMismatch ? "badge danger" : "badge success"}
            style={{ display: "inline-flex", alignItems: "center", gap: 4 }}
          >
            {hasMismatch ? <AlertIcon size={12} /> : <CheckIcon size={12} />}
            {hasMismatch
              ? `Sum ${fmtMoney(computedSum, currency)} vs stated ${fmtMoney(statedTotal, currency)}`
              : `Reconciled · ${fmtMoney(computedSum, currency)}`}
          </span>
        )}
      </div>

      <div className="tableScroll">
        <table className="dataTable lineItemTable">
          <thead>
            <tr>
              <th>Description</th>
              <th className="right">Qty</th>
              <th className="right">Unit Price</th>
              <th className="right">Annual Amount</th>
              <th className="right">Source</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item, idx) => {
              const qty =
                item.quantity !== null && item.quantity !== undefined
                  ? Number(item.quantity)
                  : null;
              const unit =
                item.unit_price !== null && item.unit_price !== undefined
                  ? Number(item.unit_price)
                  : null;
              const amt =
                item.annual_amount !== null && item.annual_amount !== undefined
                  ? Number(item.annual_amount)
                  : null;
              const rowMismatch =
                qty !== null &&
                unit !== null &&
                amt !== null &&
                (!item.billing_cycle || item.billing_cycle === "ANNUAL") &&
                Math.abs(qty * unit - amt) > 0.01;
              return (
                <tr
                  key={`${item.sourceDocId}-${idx}`}
                  className={item.evidence ? "clickableRow" : undefined}
                  tabIndex={item.evidence ? 0 : undefined}
                  role={item.evidence ? "button" : undefined}
                  onClick={() => {
                    if (item.evidence) onJumpToEvidence(item.evidence, item.description);
                  }}
                  onKeyDown={(e) => {
                    if (item.evidence && (e.key === "Enter" || e.key === " ")) {
                      e.preventDefault();
                      onJumpToEvidence(item.evidence, item.description);
                    }
                  }}
                  title={item.evidence ? "Click to highlight in PDF" : undefined}
                >
                  <td>
                    <span className="lineItemDesc">{item.description}</span>
                    {rowMismatch && (
                      <span className="badge danger" style={{ marginLeft: 6 }}>
                        Qty × Price mismatch
                      </span>
                    )}
                  </td>
                  <td className="right">{qty !== null ? qty.toLocaleString() : "—"}</td>
                  <td className="right">{unit !== null ? fmtMoney(unit, currency) : "—"}</td>
                  <td className="right">
                    <strong>{amt !== null ? fmtMoney(amt, currency) : "—"}</strong>
                  </td>
                  <td className="right">
                    <span className="sourceChip">
                      {item.docType.replace("_", " ")} · p.{item.evidence?.page_number ?? 1}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const LineItemsCard = React.memo(LineItemsCardInner);
export default LineItemsCard;
