export interface ProrataData {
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

export interface UsageData {
  currency: string;
  model: string;
  units_consumed: number;
  usage_subtotal: number;
  minimum_commitment: number;
  true_up_amount: number;
  total_invoice: number;
  effective_unit_cost: number;
  breakdown: {
    range_label: string;
    units_billed: number;
    unit_price: number;
    subtotal: number;
  }[];
}

export interface RampData {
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

export interface RenewalData {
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

export interface LineageData {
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

export interface StripeSyncData {
  mode: string;
  idempotency_key: string;
  invoice_id: string | null;
  hosted_invoice_url: string | null;
  message: string;
  api_steps: { method: string; endpoint: string; summary: string }[];
}

export interface ProviderInfo {
  provider: string;
  configured: boolean;
  role: string;
  note: string;
}
