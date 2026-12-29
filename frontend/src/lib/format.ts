import type { VerifiedTermItem } from "@/components/review/VerifiedTerms";

export const FIELD_LABELS: Record<string, string> = {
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

export const FIELD_GROUPS: Record<string, VerifiedTermItem["group"]> = {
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

const currencyFormatterCache = new Map<string, Intl.NumberFormat>();

function getCurrencyFormatter(code: string, hasCents: boolean): Intl.NumberFormat {
  const key = `${code}:${hasCents ? 2 : 0}`;
  let fmt = currencyFormatterCache.get(key);
  if (!fmt) {
    fmt = new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: code,
      maximumFractionDigits: hasCents ? 2 : 0,
    });
    currencyFormatterCache.set(key, fmt);
  }
  return fmt;
}

export function fmtCurrency(val: number, currency = "USD"): string {
  const code = (currency || "USD").toUpperCase();
  try {
    return getCurrencyFormatter(code, val % 1 !== 0).format(val);
  } catch {
    return `${code} ${val.toLocaleString()}`;
  }
}

export function fmtValue(field: string, raw: unknown, currency = "USD"): string {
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
    return Number.isNaN(n) ? String(raw) : fmtCurrency(n, currency);
  }
  if (field === "billing_cycle") {
    return String(raw)
      .toLowerCase()
      .replace(/_/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  }
  return String(raw);
}

export function toneForLevel(level: string): string {
  if (
    level === "HIGH" ||
    level === "FLAGGED" ||
    level === "NEEDS_HUMAN_REVIEW" ||
    level === "CRITICAL"
  ) {
    return "danger";
  }
  if (
    level === "MEDIUM" ||
    level === "WARNING" ||
    level === "PASS_WITH_WARNINGS" ||
    level === "SUPERSEDED" ||
    level === "MODIFIED" ||
    level === "NEEDS_REVIEW" ||
    level === "UPCOMING"
  ) {
    return "warning";
  }
  if (level === "INFO") return "accent";
  return "success";
}

export function downloadFile(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
