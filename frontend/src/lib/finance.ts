/** Phase 3 finance types + PKR formatting. Money arrives as Decimal strings. */
export interface Balance {
  total_billed: string; total_collected: string;
  outstanding_balance: string; overdue_amount: string; currency_code: string;
}
export interface Customer {
  id: string; business_id: string; name: string; phone: string | null;
  email: string | null; address: string | null; notes: string | null;
  is_active: boolean; balance: Balance | null;
}
export interface InvoiceItem {
  id: string; description: string; quantity: string; unit: string | null;
  unit_price: string; discount_amount: string; tax_amount: string;
  line_total: string; sort_order: number;
}
export interface Invoice {
  id: string; customer_id: string; customer_name: string;
  invoice_number: string; issue_date: string; due_date: string;
  currency_code: string; subtotal: string; discount_total: string;
  tax_total: string; total: string; lifecycle: string; status: string;
  payment_status: string; is_overdue: boolean; allocated_amount: string;
  outstanding_amount: string; void_reason: string | null;
  notes: string | null; items: InvoiceItem[];
}
export interface Allocation {
  id: string; invoice_id: string; invoice_number: string;
  allocated_amount: string;
}
export interface Payment {
  id: string; customer_id: string; customer_name: string; amount: string;
  currency_code: string; payment_date: string; method: string;
  reference: string | null; notes: string | null; status: string;
  allocated_amount: string; unallocated_amount: string;
  allocations: Allocation[]; reverse_reason: string | null;
}
export interface Expense {
  id: string; category: string; vendor: string | null;
  description: string | null; amount: string; currency_code: string;
  expense_date: string; payment_method: string | null; status: string;
  void_reason: string | null;
}
export interface Page<T> { items: T[]; total: number; limit: number; offset: number }

export const num = (v: string | number | null | undefined) => Number(v ?? 0);

export function pkr(v: string | number | null | undefined, currency = "PKR") {
  return `${currency} ${num(v).toLocaleString("en-PK", {
    minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export const STATUS_LABEL: Record<string, string> = {
  draft: "Draft", unpaid: "Unpaid", partially_paid: "Partially Paid",
  paid: "Paid", overdue: "Overdue", void: "Void",
  recorded: "Recorded", reversed: "Reversed",
  scheduled: "Scheduled",
  uploaded: "Uploaded", queued: "Queued", processing: "Processing",
  needs_review: "Needs Review", verified: "Verified",
  rejected: "Rejected", failed: "Failed",
};

export const STATUS_CLASS: Record<string, string> = {
  draft: "bg-black/5 text-muted",
  unpaid: "bg-highlight/25 text-primary",
  partially_paid: "bg-secondary/15 text-secondary",
  paid: "bg-accent/40 text-primary",
  overdue: "bg-red-100 text-red-700",
  void: "bg-black/10 text-muted line-through",
  recorded: "bg-accent/40 text-primary",
  reversed: "bg-red-100 text-red-700",
  scheduled: "bg-highlight/25 text-primary",
  uploaded: "bg-black/5 text-muted", queued: "bg-black/5 text-muted",
  processing: "bg-highlight/25 text-primary",
  needs_review: "bg-highlight/30 text-primary",
  verified: "bg-accent/40 text-primary",
  rejected: "bg-red-100 text-red-700", failed: "bg-red-100 text-red-700",
};

export const todayISO = () => new Date().toISOString().slice(0, 10);

/* ---- Phase 4 dashboard types (money = Decimal strings) ---- */
export interface FinanceSummary {
  total_invoiced: string; payments_collected: string;
  outstanding_receivables: string; overdue_amount: string;
  expected_collections: string; recorded_expenses: string;
  net_collected_minus_expenses: string; currency_code: string;
  timezone: string; period: { date_from: string; date_to: string };
  as_of: string; definitions: Record<string, string>;
}
export interface OverdueRow {
  invoice_id: string; invoice_number: string; customer_id: string;
  customer_name: string; due_date: string; days_overdue: number;
  total: string; outstanding_amount: string; currency_code: string;
}
export interface CollectionsRow {
  month: string; invoiced: string; collected: string; expenses: string;
}
export interface CustomerOutstanding {
  customer_id: string; customer_name: string; is_active: boolean;
  total_billed: string; total_collected: string;
  outstanding_balance: string; overdue_amount: string;
}
export interface RecentActivity {
  type: "invoice" | "payment" | "expense"; id: string; date: string;
  amount: string; status: string; title: string; subtitle: string;
  customer_id: string | null; invoice_id: string | null;
  outstanding_amount: string | null;
}
export interface CashFlowBucket {
  date_from: string; date_to: string; expected_inflows: string;
  expected_outflows: string; net_movement: string;
  cumulative_net_movement: string;
}
export interface CashFlow {
  days: number; date_from: string; date_to: string; is_estimate: boolean;
  label: string; opening_balance_known: boolean;
  opening_balance: string | null; currency_code: string; as_of: string;
  buckets: CashFlowBucket[]; expected_inflows_total: string;
  expected_outflows_total: string; projected_net_movement: string;
  expected_inflows: {
    invoice_id: string; invoice_number: string; customer_id: string;
    customer_name: string; due_date: string; outstanding_amount: string;
    is_overdue: boolean;
  }[];
  expected_outflows: {
    expense_id: string; category: string; vendor: string | null;
    expense_date: string; amount: string; status: string;
  }[];
  assumptions: string[];
  data_coverage: { invoices_considered: number; expenses_considered: number;
                   opening_balance_recorded: boolean };
}

/* ---- Phase 5 document types ---- */
export interface DocumentRecord {
  id: string; business_id: string; original_name: string; mime_type: string;
  size_bytes: number; document_type: string; status: string;
  failure_reason: string | null; invoice_id: string | null;
  duplicate_warning: boolean; duplicate_document_id: string | null;
  ocr_available: boolean; vision_ocr_available: boolean;
  created_at: string; processed_at: string | null;
  extraction?: Extraction;
}
export interface ExtractedField { value: string; confidence: number; corrected?: boolean }
export interface ExtractedItem {
  description: string; quantity: string; unit: string | null;
  unit_price: string; discount_amount: string | null; tax_amount: string | null;
  line_total: string | null; confidence?: number;
}
export interface Extraction {
  id: string; document_id: string; attempt_number: number; provider: string;
  fields: Record<string, ExtractedField>; line_items: ExtractedItem[];
  warnings: string[]; review_required: boolean; created_at: string;
}

/** Invoice form totals (display only; backend recomputes authoritatively). */
export function calculateInvoiceTotals(
  items: { quantity: string; unit_price: string }[],
  discount: string, tax: string,
): { subtotal: number; total: number } {
  const subtotal = items.reduce((sum, i) => sum + num(i.quantity) * num(i.unit_price), 0);
  return { subtotal, total: subtotal - num(discount) + num(tax) };
}
