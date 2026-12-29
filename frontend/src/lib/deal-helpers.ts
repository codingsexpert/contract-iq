import type { UiConflict } from "@/components/review/ConflictCard";
import type { UiLineItem } from "@/components/review/LineItemsCard";
import type { VerifiedTermItem } from "@/components/review/VerifiedTerms";
import { FIELD_GROUPS, FIELD_LABELS, fmtValue } from "@/lib/format";
import type { ClauseEvidence, DealAnalysisResponse, ExtractedField } from "@/types/contract";

export function buildUiConflicts(
  deal: DealAnalysisResponse | null,
  dealCurrency: string,
): UiConflict[] {
  if (!deal) return [];
  return deal.validation.conflicts.map((c) => ({
    id: c.field_name,
    fieldName: c.field_name,
    title: FIELD_LABELS[c.field_name] ?? c.field_name,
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
}

export interface DocTermChip {
  key: string;
  label: string;
  value: string;
  isConflict: boolean;
  evidence: ClauseEvidence | null;
}

export interface ActiveDocSnapshot {
  sourceDocId: string;
  docType: string;
  docTitle: string;
  roleLabel: string;
  rank: number;
  pageCount: number;
  terms: DocTermChip[];
  lineItemCount: number;
  conflictCount: number;
}

const DOC_RANK: Record<string, number> = {
  AMENDMENT: 1,
  ORDER_FORM: 2,
  MSA: 3,
  UNKNOWN: 4,
};

const DOC_TITLE: Record<string, string> = {
  AMENDMENT: "Amendment",
  ORDER_FORM: "Order Form",
  MSA: "MSA",
  UNKNOWN: "Document",
};

const DOC_ROLE: Record<string, string> = {
  AMENDMENT: "Highest precedence",
  ORDER_FORM: "Overrides MSA",
  MSA: "Base agreement",
  UNKNOWN: "Supporting doc",
};

export function findFirstDocEvidence(
  deal: DealAnalysisResponse | null,
  filename: string,
): { ev: ClauseEvidence; label: string } | null {
  if (!deal) return null;
  const doc = deal.documents.find((d) => d.source_doc_id === filename);
  if (!doc) return null;

  const preferredOrder = [
    ...deal.validation.conflicts
      .filter((c) => c.higher_doc_id === filename || c.lower_doc_id === filename)
      .map((c) => c.field_name),
    "total_contract_value",
    "annual_recurring_revenue",
    "payment_terms_days",
    "renewal_notice_days",
    "customer_name",
    "effective_date",
    "vendor_name",
  ];
  const checked = new Set<string>();
  for (const key of preferredOrder) {
    if (checked.has(key)) continue;
    checked.add(key);
    const fld = doc[key as keyof typeof doc] as ExtractedField | null | undefined;
    if (fld?.evidence) {
      return { ev: fld.evidence, label: FIELD_LABELS[key] ?? key };
    }
  }
  for (const [key, label] of Object.entries(FIELD_LABELS)) {
    const fld = doc[key as keyof typeof doc] as ExtractedField | null | undefined;
    if (fld?.evidence) return { ev: fld.evidence, label };
  }
  const li = doc.line_items?.find((item) => item.evidence);
  if (li?.evidence) {
    return { ev: li.evidence, label: li.description };
  }
  return null;
}

export function buildDocSnapshot(
  deal: DealAnalysisResponse | null,
  filename: string,
  dealCurrency: string,
  conflictFieldSet: Set<string>,
): ActiveDocSnapshot | null {
  if (!deal || !filename) return null;
  const doc = deal.documents.find((d) => d.source_doc_id === filename);
  if (!doc) return null;
  const docCurrency = String(doc.currency?.value ?? dealCurrency ?? "USD");
  const terms: DocTermChip[] = [];
  for (const [key, label] of Object.entries(FIELD_LABELS)) {
    const fld = doc[key as keyof typeof doc] as ExtractedField | null | undefined;
    if (fld && fld.value !== null && fld.value !== undefined) {
      terms.push({
        key,
        label,
        value: fmtValue(key, fld.value, docCurrency),
        isConflict: conflictFieldSet.has(key),
        evidence: fld.evidence,
      });
    }
  }
  const conflictCount = deal.validation.conflicts.filter(
    (c) => c.higher_doc_id === filename || c.lower_doc_id === filename,
  ).length;
  return {
    sourceDocId: doc.source_doc_id,
    docType: doc.doc_type,
    docTitle: DOC_TITLE[doc.doc_type] ?? "Document",
    roleLabel: DOC_ROLE[doc.doc_type] ?? "Supporting doc",
    rank: DOC_RANK[doc.doc_type] ?? 4,
    pageCount: Math.max(1, doc.page_count ?? 1),
    terms,
    lineItemCount: doc.line_items?.length ?? 0,
    conflictCount,
  };
}

export function buildLineItemsForDoc(
  deal: DealAnalysisResponse | null,
  filename: string,
): UiLineItem[] {
  if (!deal || !filename) return [];
  const doc = deal.documents.find((d) => d.source_doc_id === filename);
  if (!doc || !doc.line_items || doc.line_items.length === 0) return [];
  return doc.line_items.map((item) => ({
    ...item,
    sourceDocId: doc.source_doc_id,
    docType: doc.doc_type,
  }));
}

export function buildVerifiedItems(
  deal: DealAnalysisResponse | null,
  dealCurrency: string,
  conflictFieldSet: Set<string>,
  searchQuery: string,
): VerifiedTermItem[] {
  if (!deal) return [];
  const seen = new Map<string, VerifiedTermItem>();
  for (const doc of deal.documents) {
    for (const [key, label] of Object.entries(FIELD_LABELS)) {
      if (conflictFieldSet.has(key)) continue;
      const fld = doc[key as keyof typeof doc] as ExtractedField | null | undefined;
      if (fld && fld.value !== null && fld.value !== undefined) {
        seen.set(key, {
          key,
          label,
          value: fmtValue(key, fld.value, dealCurrency),
          source: `${doc.doc_type.replace("_", " ")} · p.${fld.evidence?.page_number ?? 1}`,
          sourceDocId: doc.source_doc_id,
          group: FIELD_GROUPS[key],
          evidence: fld.evidence,
        });
      }
    }
  }
  const q = searchQuery.trim().toLowerCase();
  if (!q) return Array.from(seen.values());
  return Array.from(seen.values()).filter(
    (item) =>
      item.label.toLowerCase().includes(q) ||
      item.value.toLowerCase().includes(q),
  );
}

export function buildLineItems(deal: DealAnalysisResponse | null): UiLineItem[] {
  if (!deal) return [];
  const firstWithItems = [...deal.documents]
    .reverse()
    .find((d) => d.line_items && d.line_items.length > 0);
  if (!firstWithItems) return [];
  return firstWithItems.line_items.map((item) => ({
    ...item,
    sourceDocId: firstWithItems.source_doc_id,
    docType: firstWithItems.doc_type,
  }));
}

const MONEY_FIELDS = new Set([
  "total_contract_value",
  "annual_recurring_revenue",
  "minimum_annual_commitment",
]);
const INT_FIELDS = new Set(["payment_terms_days", "renewal_notice_days", "term_months"]);

function normalizeOverrideValue(key: string, raw: string): unknown {
  const trimmed = raw.trim();
  const lower = trimmed.toLowerCase();
  if (key === "auto_renew") {
    if (["true", "yes", "y", "1", "on"].includes(lower)) return true;
    if (["false", "no", "n", "0", "off"].includes(lower)) return false;
    return trimmed;
  }
  if (key === "billing_cycle") {
    const normalized = trimmed.replace(/[\s-]+/g, "_").toUpperCase();
    const aliases: Record<string, string> = {
      YEARLY: "ANNUAL",
      HALF_YEAR: "SEMI_ANNUAL",
      HALF_YEARLY: "SEMI_ANNUAL",
      BIANNUAL: "SEMI_ANNUAL",
      USAGE: "USAGE_BASED",
      ONETIME: "ONE_TIME",
    };
    return aliases[normalized] ?? normalized;
  }
  if (MONEY_FIELDS.has(key) || key === "late_fee_percent") {
    const stripped = trimmed
      .replace(/^(?:USD|EUR|GBP|INR|CAD|AUD|SGD)\s*/i, "")
      .replace(/[$€£₹]/g, "")
      .replace(/\s*(?:per\s+month|\/\s*month|\/\s*mo|monthly|annually|%|percent)\s*$/i, "")
      .trim();
    const suffixMatch = stripped.match(/^([-+]?\d[\d,]*(?:\.\d+)?)([kmb])$/i);
    if (suffixMatch) {
      const base = Number(suffixMatch[1].replace(/,/g, ""));
      const mult = suffixMatch[2].toLowerCase() === "b" ? 1e9 : suffixMatch[2].toLowerCase() === "m" ? 1e6 : 1e3;
      if (!Number.isNaN(base)) return base * mult;
    }
    const num = Number(stripped.replace(/,/g, ""));
    if (stripped !== "" && !Number.isNaN(num)) return num;
    return trimmed;
  }
  if (INT_FIELDS.has(key)) {
    const match = trimmed.match(/[-+]?\d[\d,]*/);
    if (match) {
      const n = Number(match[0].replace(/,/g, ""));
      if (!Number.isNaN(n)) return Math.round(n);
    }
    return trimmed;
  }
  if (lower === "true" || lower === "false") {
    return lower === "true";
  }
  if (key !== "effective_date" && key !== "end_date" && !Number.isNaN(Number(trimmed))) {
    return Number(trimmed);
  }
  return trimmed;
}

export function buildTruthRows(
  deal: DealAnalysisResponse | null,
  uiConflicts: UiConflict[],
  choices: Record<string, string>,
  overrides: Record<string, string>,
  conflictFieldSet: Set<string>,
  resolved: Record<string, boolean>,
  dealCurrency: string,
) {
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
    if (v.trim() !== "") base[k] = normalizeOverrideValue(k, v);
  });
  const isPending = (key: string) => conflictFieldSet.has(key) && !resolved[key];
  return [
    {
      label: "Total Contract Value",
      value: fmtValue(
        "total_contract_value",
        base.total_contract_value ?? base.annual_recurring_revenue ?? base.minimum_annual_commitment,
        String(base.currency ?? dealCurrency),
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
}

export function buildPayloadOverrides(
  uiConflicts: UiConflict[],
  choices: Record<string, string>,
  overrides: Record<string, string>,
): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  uiConflicts.forEach((c) => {
    if (choices[c.id] !== "custom") {
      const opt = c.options.find((o) => o.id === choices[c.id]) ?? c.options[1];
      out[c.fieldName] = opt.rawValue;
    }
  });
  Object.entries(overrides).forEach(([k, raw]) => {
    if (raw.trim() === "") return;
    out[k] = normalizeOverrideValue(k, raw);
  });
  return out;
}
