import { useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Loader2, Plus, Printer, Search, Trash2 } from "lucide-react";
import { api, apiDownload, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  calculateInvoiceTotals, num, pkr, STATUS_CLASS, STATUS_LABEL, todayISO,
  type Customer, type Expense, type Invoice, type Page, type Payment,
} from "../lib/finance";

const input = "w-full rounded-xl border border-black/10 bg-card px-3.5 py-2.5 text-sm outline-none focus:border-secondary focus:ring-2 focus:ring-accent/50";
const label = "mb-1 block text-xs font-bold uppercase tracking-wider text-muted";
const btn = "inline-flex items-center gap-2 rounded-full bg-secondary px-4 py-2.5 text-sm font-bold text-white hover:bg-primary disabled:opacity-60";
const btnGhost = "inline-flex items-center gap-2 rounded-full bg-card px-4 py-2.5 text-sm font-bold text-primary ring-1 ring-black/10 hover:bg-ivory disabled:opacity-60";
const card = "rounded-3xl bg-card p-5 shadow-sm ring-1 ring-black/5";

function useBiz() {
  const { activeBusinessId, activeMembership } = useAuth();
  return { bizId: activeBusinessId ?? "", currency: activeMembership?.business.currency_code ?? "PKR",
           canWrite: (p: string) => activeMembership?.permissions.includes(p) ?? false };
}

export function Badge({ status }: { status: string }) {
  return <span className={`inline-block rounded-full px-2.5 py-0.5 text-[11px] font-bold ${STATUS_CLASS[status] ?? "bg-black/5 text-muted"}`}>
    {STATUS_LABEL[status] ?? status}</span>;
}

function Head({ title, sub, action }: { title: string; sub: string; action?: ReactNode }) {
  return <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
    <div><h1 className="text-2xl font-extrabold text-primary">{title}</h1>
    <p className="mt-1 text-sm text-muted">{sub}</p></div>{action}</div>;
}

function State({ q, empty }: { q: { isLoading: boolean; isError: boolean; error: unknown; refetch: () => void }; empty?: string }) {
  if (q.isLoading) return <div className={`${card} grid place-items-center py-14`}>
    <Loader2 className="animate-spin text-secondary" size={30} /></div>;
  if (q.isError) return <div className={`${card} py-10 text-center`}>
    <p className="font-bold text-red-700">{q.error instanceof Error ? q.error.message : "Could not load records."}</p>
    <button className={`${btnGhost} mt-4`} onClick={() => q.refetch()}>Retry</button></div>;
  if (empty) return <div className={`${card} py-12 text-center`}>
    <p className="font-bold text-primary">{empty}</p>
    <p className="mt-1 text-sm text-muted">Records you add will appear here — nothing is pre-filled.</p></div>;
  return null;
}

function Notice({ msg, error }: { msg?: string; error?: string }) {
  if (error) return <p className="mb-4 rounded-2xl bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">{error}</p>;
  if (msg) return <p className="mb-4 rounded-2xl bg-accent/30 px-4 py-3 text-sm font-semibold text-primary">{msg}</p>;
  return null;
}

const errMsg = (e: unknown) => e instanceof Error ? e.message : "Something went wrong.";

/* ---------------- Customers ---------------- */
export function CustomersPage() {
  const { bizId, currency, canWrite } = useBiz();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<Customer | null>(null);
  const [form, setForm] = useState({ name: "", phone: "", email: "", address: "", notes: "" });
  const [msg, setMsg] = useState(""); const [error, setError] = useState("");
  const q = useQuery({ queryKey: ["customers", bizId, search],
    queryFn: () => api<Page<Customer>>(`/customers?limit=100${search ? `&search=${encodeURIComponent(search)}` : ""}`) });
  const save = useMutation({
    mutationFn: () => editing
      ? api(`/customers/${editing.id}`, { method: "PATCH", body: JSON.stringify(form) })
      : api("/customers", { method: "POST", body: JSON.stringify(form) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["customers"] });
      setShowForm(false); setEditing(null); setMsg("Customer saved."); setError(""); },
    onError: (e) => setError(errMsg(e)),
  });
  const archive = useMutation({
    mutationFn: (id: string) => api(`/customers/${id}/archive`, { method: "POST" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["customers"] }); setMsg("Customer archived."); },
    onError: (e) => setError(errMsg(e)),
  });
  const openForm = (c?: Customer) => {
    setEditing(c ?? null);
    setForm(c ? { name: c.name, phone: c.phone ?? "", email: c.email ?? "",
                  address: c.address ?? "", notes: c.notes ?? "" }
              : { name: "", phone: "", email: "", address: "", notes: "" });
    setShowForm(true);
  };
  return <div>
    <Head title="Customers" sub="Balances are calculated from issued invoices and recorded payments."
      action={canWrite("customer:write") && <button className={btn} onClick={() => openForm()}><Plus size={16} /> Add customer</button>} />
    <Notice msg={msg} error={error} />
    <div className="relative mb-4 max-w-md"><Search size={16} className="absolute left-3.5 top-3.5 text-muted" />
      <input className={`${input} pl-10`} placeholder="Search name, phone or email"
        value={search} onChange={(e) => setSearch(e.target.value)} /></div>
    {showForm && <form className={`${card} mb-4 grid gap-4 sm:grid-cols-2`}
      onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(); }}>
      <h2 className="font-bold text-primary sm:col-span-2">{editing ? "Edit customer" : "New customer"}</h2>
      {(["name", "phone", "email", "address"] as const).map((f) => <div key={f}>
        <label className={label}>{f}{f === "name" ? " *" : ""}</label>
        <input className={input} required={f === "name"} value={form[f]}
          onChange={(e) => setForm({ ...form, [f]: e.target.value })} /></div>)}
      <div className="sm:col-span-2"><label className={label}>Notes</label>
        <textarea className={input} value={form.notes}
          onChange={(e) => setForm({ ...form, notes: e.target.value })} /></div>
      <div className="flex gap-2 sm:col-span-2">
        <button className={btn} disabled={save.isPending}>{save.isPending ? "Saving…" : "Save customer"}</button>
        <button type="button" className={btnGhost} onClick={() => setShowForm(false)}>Cancel</button></div>
    </form>}
    <State q={q} empty={q.data?.total === 0 ? "No customers yet" : undefined} />
    {q.data && q.data.total > 0 && <div className={`${card} overflow-x-auto p-0`}>
      <table className="w-full min-w-[720px] text-left text-sm">
        <thead><tr className="border-b border-black/5 text-xs uppercase tracking-wider text-muted">
          <th className="px-5 py-3">Customer</th><th className="px-5 py-3">Contact</th>
          <th className="px-5 py-3 text-right">Billed</th><th className="px-5 py-3 text-right">Outstanding</th>
          <th className="px-5 py-3 text-right">Overdue</th><th className="px-5 py-3" /></tr></thead>
        <tbody>{q.data.items.map((c) => <tr key={c.id} className="border-b border-black/5 last:border-0 hover:bg-ivory/60">
          <td className="px-5 py-3.5"><Link className="font-bold text-primary hover:text-secondary"
            to={`/app/customers/${c.id}`}>{c.name}</Link>
            {!c.is_active && <span className="ml-2 text-xs font-bold text-muted">(archived)</span>}</td>
          <td className="px-5 py-3.5 text-muted">{c.phone ?? c.email ?? "—"}</td>
          <td className="tnum px-5 py-3.5 text-right">{pkr(c.balance?.total_billed, currency)}</td>
          <td className="tnum px-5 py-3.5 text-right font-bold text-primary">{pkr(c.balance?.outstanding_balance, currency)}</td>
          <td className={`tnum px-5 py-3.5 text-right font-bold ${num(c.balance?.overdue_amount) > 0 ? "text-red-700" : "text-muted"}`}>
            {pkr(c.balance?.overdue_amount, currency)}</td>
          <td className="px-5 py-3.5 text-right whitespace-nowrap">
            {canWrite("customer:write") && <>
              <button className="mr-3 font-bold text-secondary" onClick={() => openForm(c)}>Edit</button>
              {c.is_active && <button className="font-bold text-muted hover:text-red-700"
                onClick={() => archive.mutate(c.id)}><Archive size={15} className="inline" /> Archive</button>}</>}
          </td></tr>)}</tbody></table></div>}
  </div>;
}

export function CustomerDetailPage() {
  const { id = "" } = useParams();
  const { bizId, currency } = useBiz();
  const cust = useQuery({ queryKey: ["customer", bizId, id],
    queryFn: () => api<Customer>(`/customers/${id}`) });
  const invoices = useQuery({ queryKey: ["customer-invoices", bizId, id],
    queryFn: () => api<Page<Invoice>>(`/customers/${id}/invoices?limit=100`) });
  const payments = useQuery({ queryKey: ["customer-payments", bizId, id],
    queryFn: () => api<Page<Payment>>(`/customers/${id}/payments?limit=100`) });
  const c = cust.data; const b = c?.balance;
  return <div>
    <Head title={c?.name ?? "Customer"} sub={c ? `${c.phone ?? ""} ${c.email ?? ""}`.trim() || "Customer ledger" : "Customer ledger"}
      action={<div className="flex gap-2">
        <Link className={btnGhost} to={`/app/invoices/new?customer=${id}`}>New invoice</Link>
        <Link className={btn} to={`/app/payments/new?customer=${id}`}>Record payment</Link></div>} />
    <State q={cust} />
    {c && <>
      <section className="mb-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[["Total billed", b?.total_billed], ["Collected", b?.total_collected],
          ["Outstanding", b?.outstanding_balance], ["Overdue", b?.overdue_amount]].map(([t, v]) =>
          <article key={t as string} className={card}>
            <p className="text-xs font-bold uppercase tracking-wider text-muted">{t}</p>
            <p className={`tnum mt-2 text-xl font-extrabold ${t === "Overdue" && num(v as string) > 0 ? "text-red-700" : "text-primary"}`}>
              {pkr(v as string, currency)}</p></article>)}
      </section>
      <div className="grid gap-4 lg:grid-cols-2">
        <section className={card}><h2 className="mb-3 font-bold text-primary">Invoices</h2>
          <State q={invoices} empty={invoices.data?.total === 0 ? "No invoices yet" : undefined} />
          <ul className="divide-y divide-black/5">{invoices.data?.items.map((i) =>
            <li key={i.id} className="flex items-center justify-between gap-3 py-3 text-sm">
              <Link className="font-bold text-primary hover:text-secondary" to={`/app/invoices/${i.id}`}>{i.invoice_number}</Link>
              <span className="text-muted">due {i.due_date}</span><Badge status={i.status} />
              <span className="tnum font-bold">{pkr(i.outstanding_amount, currency)}</span></li>)}</ul></section>
        <section className={card}><h2 className="mb-3 font-bold text-primary">Payment history</h2>
          <State q={payments} empty={payments.data?.total === 0 ? "No payments yet" : undefined} />
          <ul className="divide-y divide-black/5">{payments.data?.items.map((p) =>
            <li key={p.id} className="flex items-center justify-between gap-3 py-3 text-sm">
              <span className="font-semibold">{p.payment_date}</span>
              <span className="capitalize text-muted">{p.method.replace("_", " ")}</span>
              <Badge status={p.status} />
              <span className="tnum font-bold">{pkr(p.amount, currency)}</span></li>)}</ul></section>
      </div></>}
  </div>;
}

/* ---------------- Invoices ---------------- */
export function InvoicesPage() {
  const { bizId, currency } = useBiz();
  const [status, setStatus] = useState(""); const [search, setSearch] = useState("");
  const q = useQuery({ queryKey: ["invoices", bizId, status, search],
    queryFn: () => api<Page<Invoice>>(`/invoices?limit=100${status ? `&status=${status}` : ""}${search ? `&search=${encodeURIComponent(search)}` : ""}`) });
  return <div>
    <Head title="Invoices" sub="Status is derived from allocations and due date — overdue is never stored."
      action={<Link className={btn} to="/app/invoices/new"><Plus size={16} /> Create invoice</Link>} />
    <div className="mb-4 flex flex-wrap gap-3">
      <input className={`${input} max-w-xs`} placeholder="Search invoice number"
        value={search} onChange={(e) => setSearch(e.target.value)} />
      <select className={`${input} max-w-[200px]`} value={status} onChange={(e) => setStatus(e.target.value)}>
        <option value="">All statuses</option>
        {["draft", "unpaid", "partially_paid", "paid", "overdue", "void"].map((s) =>
          <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
      </select></div>
    <State q={q} empty={q.data?.total === 0 ? "No invoices found" : undefined} />
    {q.data && q.data.total > 0 && <div className={`${card} overflow-x-auto p-0`}>
      <table className="w-full min-w-[760px] text-left text-sm">
        <thead><tr className="border-b border-black/5 text-xs uppercase tracking-wider text-muted">
          <th className="px-5 py-3">Invoice</th><th className="px-5 py-3">Customer</th>
          <th className="px-5 py-3">Due</th><th className="px-5 py-3">Status</th>
          <th className="px-5 py-3 text-right">Total</th><th className="px-5 py-3 text-right">Outstanding</th></tr></thead>
        <tbody>{q.data.items.map((i) => <tr key={i.id} className="border-b border-black/5 last:border-0 hover:bg-ivory/60">
          <td className="px-5 py-3.5"><Link className="font-bold text-primary hover:text-secondary"
            to={`/app/invoices/${i.id}`}>{i.invoice_number}</Link></td>
          <td className="px-5 py-3.5">{i.customer_name}</td>
          <td className={`px-5 py-3.5 ${i.is_overdue ? "font-bold text-red-700" : "text-muted"}`}>{i.due_date}</td>
          <td className="px-5 py-3.5"><Badge status={i.status} /></td>
          <td className="tnum px-5 py-3.5 text-right">{pkr(i.total, currency)}</td>
          <td className="tnum px-5 py-3.5 text-right font-bold text-primary">{pkr(i.outstanding_amount, currency)}</td>
        </tr>)}</tbody></table></div>}
  </div>;
}

interface ItemRow { description: string; quantity: string; unit: string; unit_price: string }
const blankItem = (): ItemRow => ({ description: "", quantity: "1", unit: "", unit_price: "" });

export function InvoiceCreatePage() {
  const { bizId, currency } = useBiz();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const customers = useQuery({ queryKey: ["customers", bizId, ""],
    queryFn: () => api<Page<Customer>>("/customers?limit=200&is_active=true") });
  const [customerId, setCustomerId] = useState(params.get("customer") ?? "");
  const [number, setNumber] = useState("");
  const [issue, setIssue] = useState(todayISO());
  const [due, setDue] = useState(todayISO());
  const [items, setItems] = useState<ItemRow[]>([blankItem()]);
  const [discount, setDiscount] = useState("0"); const [tax, setTax] = useState("0");
  const [notes, setNotes] = useState(""); const [error, setError] = useState("");
  const [duplicate, setDuplicate] = useState(false);
  const { subtotal, total } = calculateInvoiceTotals(items, discount, tax);
  const create = useMutation({
    mutationFn: (v: { lifecycle: string; confirm: boolean }) => api<Invoice>("/invoices", {
      method: "POST", body: JSON.stringify({
        customer_id: customerId, invoice_number: number, issue_date: issue,
        due_date: due, currency_code: currency, lifecycle: v.lifecycle,
        discount_total: discount || "0", tax_total: tax || "0", notes: notes || null,
        confirm_duplicate: v.confirm,
        items: items.map((i) => ({ description: i.description, quantity: i.quantity,
          unit: i.unit || null, unit_price: i.unit_price || "0" })) }) }),
    onSuccess: (inv) => navigate(`/app/invoices/${inv.id}`),
    onError: (e) => { setError(errMsg(e));
      setDuplicate(e instanceof ApiError && e.code === "DUPLICATE_INVOICE"); },
  });
  const submit = (lifecycle: string, confirm = false) => {
    setError("");
    if (!customerId) return setError("Select a customer first.");
    if (items.some((i) => !i.description.trim())) return setError("Every item needs a description.");
    create.mutate({ lifecycle, confirm });
  };
  return <div className="mx-auto max-w-3xl">
    <Head title="Create invoice" sub="Totals are recalculated on the server from these items." />
    <Notice error={error} />
    {duplicate && <div className="mb-4 rounded-2xl bg-highlight/20 px-4 py-3 text-sm font-semibold text-primary">
      This invoice number already exists for the customer.
      <button className="ml-3 font-extrabold text-secondary underline"
        onClick={() => submit("issued", true)}>Create anyway</button></div>}
    <form className={`${card} grid gap-4 sm:grid-cols-2`} onSubmit={(e) => e.preventDefault()}>
      <div><label className={label}>Customer *</label>
        <select className={input} value={customerId} onChange={(e) => setCustomerId(e.target.value)}>
          <option value="">Select customer…</option>
          {customers.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        {customers.data?.total === 0 && <p className="mt-1 text-xs text-muted">
          No customers yet — <Link className="font-bold text-secondary" to="/app/customers">add one first</Link>.</p>}</div>
      <div><label className={label}>Invoice number *</label>
        <input className={input} required value={number} onChange={(e) => setNumber(e.target.value)} placeholder="INV-101" /></div>
      <div><label className={label}>Issue date</label>
        <input type="date" className={input} value={issue} onChange={(e) => setIssue(e.target.value)} /></div>
      <div><label className={label}>Due date</label>
        <input type="date" className={input} value={due} onChange={(e) => setDue(e.target.value)} /></div>
      <div className="sm:col-span-2">
        <label className={label}>Items</label>
        <div className="space-y-2">{items.map((item, idx) =>
          <div key={idx} className="grid grid-cols-[1fr_70px_70px_110px_90px_32px] items-center gap-2 max-sm:grid-cols-2">
            <input className={input} placeholder="Description" value={item.description}
              onChange={(e) => setItems(items.map((x, n) => n === idx ? { ...x, description: e.target.value } : x))} />
            <input className={input} type="number" min="0" step="any" aria-label="Quantity" value={item.quantity}
              onChange={(e) => setItems(items.map((x, n) => n === idx ? { ...x, quantity: e.target.value } : x))} />
            <input className={input} placeholder="Unit" value={item.unit}
              onChange={(e) => setItems(items.map((x, n) => n === idx ? { ...x, unit: e.target.value } : x))} />
            <input className={input} type="number" min="0" step="any" aria-label="Unit price" placeholder="Unit price" value={item.unit_price}
              onChange={(e) => setItems(items.map((x, n) => n === idx ? { ...x, unit_price: e.target.value } : x))} />
            <span className="tnum text-right text-sm font-bold">{pkr(num(item.quantity) * num(item.unit_price), currency)}</span>
            <button type="button" aria-label="Remove item" className="text-muted hover:text-red-700"
              disabled={items.length === 1}
              onClick={() => setItems(items.filter((_, n) => n !== idx))}><Trash2 size={16} /></button>
          </div>)}</div>
        <button type="button" className="mt-2 text-sm font-bold text-secondary"
          onClick={() => setItems([...items, blankItem()])}>+ Add item</button></div>
      <div><label className={label}>Discount ({currency})</label>
        <input type="number" min="0" step="any" className={input} value={discount} onChange={(e) => setDiscount(e.target.value)} /></div>
      <div><label className={label}>Tax ({currency})</label>
        <input type="number" min="0" step="any" className={input} value={tax} onChange={(e) => setTax(e.target.value)} /></div>
      <div className="sm:col-span-2"><label className={label}>Notes</label>
        <textarea className={input} value={notes} onChange={(e) => setNotes(e.target.value)} /></div>
      <div className="tnum space-y-1 text-right text-sm sm:col-span-2">
        <p className="text-muted">Subtotal {pkr(subtotal, currency)}</p>
        <p className="text-lg font-extrabold text-primary">Total {pkr(total, currency)}</p></div>
      <div className="flex flex-wrap gap-2 sm:col-span-2">
        <button type="button" className={btn} disabled={create.isPending} onClick={() => submit("issued")}>
          {create.isPending ? "Saving…" : "Create & issue"}</button>
        <button type="button" className={btnGhost} disabled={create.isPending} onClick={() => submit("draft")}>
          Save as draft</button>
        <Link className={btnGhost} to="/app/invoices">Cancel</Link></div>
    </form></div>;
}

export function InvoiceDetailPage() {
  const { id = "" } = useParams();
  const { bizId, currency, canWrite } = useBiz();
  const qc = useQueryClient();
  const [reason, setReason] = useState(""); const [showVoid, setShowVoid] = useState(false);
  const [msg, setMsg] = useState(""); const [error, setError] = useState("");
  const q = useQuery({ queryKey: ["invoice", bizId, id],
    queryFn: () => api<Invoice>(`/invoices/${id}`) });
  const payments = useQuery({ queryKey: ["invoice-payments", bizId, id],
    queryFn: () => api<Page<Payment>>(`/invoices/${id}/payments`) });
  const act = useMutation({
    mutationFn: (path: string) => api(`/invoices/${id}/${path}`, {
      method: "POST", body: path === "void" ? JSON.stringify({ reason }) : undefined }),
    onSuccess: (_d, path) => { qc.invalidateQueries(); setShowVoid(false);
      setMsg(path === "void" ? "Invoice voided. History is retained." : "Invoice issued."); setError(""); },
    onError: (e) => setError(errMsg(e)),
  });
  const inv = q.data;
  return <div>
    <Head title={inv ? `Invoice ${inv.invoice_number}` : "Invoice"}
      sub={inv ? `${inv.customer_name} · issued ${inv.issue_date} · due ${inv.due_date}` : ""}
      action={inv && <div className="flex flex-wrap gap-2">
        {inv.lifecycle === "draft" && canWrite("invoice:write") &&
          <button className={btn} disabled={act.isPending} onClick={() => act.mutate("issue")}>Issue invoice</button>}
        {inv.lifecycle === "issued" && num(inv.outstanding_amount) > 0 &&
          <Link className={btn} to={`/app/payments/new?customer=${inv.customer_id}&invoice=${inv.id}`}>Record payment</Link>}
        <button className={btnGhost} onClick={async () => {
          try { await apiDownload(`/invoices/${inv.id}/pdf`); setMsg("Invoice PDF downloaded."); setError(""); }
          catch (e) { setError(errMsg(e)); }
        }}><Printer size={16} /> Print / PDF</button>
        {inv.lifecycle !== "void" && canWrite("invoice:write") &&
          <button className={btnGhost} onClick={() => setShowVoid(!showVoid)}>Void</button>}
      </div>} />
    <Notice msg={msg} error={error} />
    {showVoid && <div className={`${card} mb-4 flex flex-wrap items-end gap-3`}>
      <div className="min-w-[240px] flex-1"><label className={label}>Void reason *</label>
        <input className={input} value={reason} onChange={(e) => setReason(e.target.value)} /></div>
      <button className="rounded-full bg-red-600 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-60"
        disabled={!reason.trim() || act.isPending} onClick={() => act.mutate("void")}>Confirm void</button></div>}
    <State q={q} />
    {inv && <div className="grid gap-4 lg:grid-cols-3">
      <section className={`${card} lg:col-span-2`}>
        <div className="mb-4 flex items-center gap-3"><Badge status={inv.status} />
          {inv.is_overdue && <span className="text-sm font-bold text-red-700">Past due date</span>}
          {inv.void_reason && <span className="text-sm text-muted">Void: {inv.void_reason}</span>}</div>
        <div className="overflow-x-auto"><table className="w-full min-w-[520px] text-left text-sm">
          <thead><tr className="border-b border-black/5 text-xs uppercase tracking-wider text-muted">
            <th className="py-2">Item</th><th className="py-2 text-right">Qty</th>
            <th className="py-2 text-right">Unit price</th><th className="py-2 text-right">Line total</th></tr></thead>
          <tbody>{inv.items.map((i) => <tr key={i.id} className="border-b border-black/5 last:border-0">
            <td className="py-2.5 font-semibold">{i.description}</td>
            <td className="tnum py-2.5 text-right">{num(i.quantity)}{i.unit ? ` ${i.unit}` : ""}</td>
            <td className="tnum py-2.5 text-right">{pkr(i.unit_price, currency)}</td>
            <td className="tnum py-2.5 text-right font-bold">{pkr(i.line_total, currency)}</td></tr>)}</tbody>
        </table></div>
        <dl className="tnum ml-auto mt-4 max-w-xs space-y-1.5 text-sm">
          <div className="flex justify-between"><dt className="text-muted">Subtotal</dt><dd>{pkr(inv.subtotal, currency)}</dd></div>
          <div className="flex justify-between"><dt className="text-muted">Discount</dt><dd>− {pkr(inv.discount_total, currency)}</dd></div>
          <div className="flex justify-between"><dt className="text-muted">Tax</dt><dd>+ {pkr(inv.tax_total, currency)}</dd></div>
          <div className="flex justify-between border-t border-black/10 pt-2 text-base font-extrabold text-primary">
            <dt>Total</dt><dd>{pkr(inv.total, currency)}</dd></div>
          <div className="flex justify-between"><dt className="text-muted">Allocated payments</dt><dd>{pkr(inv.allocated_amount, currency)}</dd></div>
          <div className="flex justify-between font-extrabold text-primary"><dt>Outstanding</dt><dd>{pkr(inv.outstanding_amount, currency)}</dd></div>
        </dl>
        {inv.notes && <p className="mt-4 text-sm text-muted">{inv.notes}</p>}
      </section>
      <section className={card}><h2 className="mb-3 font-bold text-primary">Payments</h2>
        <State q={payments} empty={payments.data?.total === 0 ? "No payments allocated yet" : undefined} />
        <ul className="divide-y divide-black/5">{payments.data?.items.map((p) =>
          <li key={p.id} className="py-3 text-sm">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold">{p.payment_date}</span><Badge status={p.status} />
              <span className="tnum font-bold">{pkr(p.amount, currency)}</span></div>
            <p className="mt-0.5 capitalize text-muted">{p.method.replace("_", " ")}{p.reference ? ` · ${p.reference}` : ""}</p>
          </li>)}</ul></section>
    </div>}
  </div>;
}

/* ---------------- Payments ---------------- */
export function PaymentsPage() {
  const { bizId, currency, canWrite } = useBiz();
  const qc = useQueryClient();
  const [msg, setMsg] = useState(""); const [error, setError] = useState("");
  const q = useQuery({ queryKey: ["payments", bizId],
    queryFn: () => api<Page<Payment>>("/payments?limit=100") });
  const reverse = useMutation({
    mutationFn: (v: { id: string; reason: string }) =>
      api(`/payments/${v.id}/reverse`, { method: "POST", body: JSON.stringify({ reason: v.reason }) }),
    onSuccess: () => { qc.invalidateQueries(); setMsg("Payment reversed. Balances recalculated."); setError(""); },
    onError: (e) => setError(errMsg(e)),
  });
  return <div>
    <Head title="Payments" sub="Full and partial payments, allocated to invoices. Reversals keep history."
      action={<Link className={btn} to="/app/payments/new"><Plus size={16} /> Record payment</Link>} />
    <Notice msg={msg} error={error} />
    <State q={q} empty={q.data?.total === 0 ? "No payments recorded yet" : undefined} />
    {q.data && q.data.total > 0 && <div className={`${card} overflow-x-auto p-0`}>
      <table className="w-full min-w-[780px] text-left text-sm">
        <thead><tr className="border-b border-black/5 text-xs uppercase tracking-wider text-muted">
          <th className="px-5 py-3">Date</th><th className="px-5 py-3">Customer</th>
          <th className="px-5 py-3">Method</th><th className="px-5 py-3">Allocated to</th>
          <th className="px-5 py-3">Status</th><th className="px-5 py-3 text-right">Amount</th><th className="px-5 py-3" /></tr></thead>
        <tbody>{q.data.items.map((p) => <tr key={p.id} className="border-b border-black/5 last:border-0 hover:bg-ivory/60">
          <td className="px-5 py-3.5 font-semibold">{p.payment_date}</td>
          <td className="px-5 py-3.5">{p.customer_name}</td>
          <td className="px-5 py-3.5 capitalize text-muted">{p.method.replace("_", " ")}{p.reference ? ` · ${p.reference}` : ""}</td>
          <td className="px-5 py-3.5 text-muted">{p.allocations.length
            ? p.allocations.map((a) => `${a.invoice_number} (${pkr(a.allocated_amount, currency)})`).join(", ")
            : "Unallocated"}</td>
          <td className="px-5 py-3.5"><Badge status={p.status} /></td>
          <td className="tnum px-5 py-3.5 text-right font-bold text-primary">{pkr(p.amount, currency)}</td>
          <td className="px-5 py-3.5 text-right">{p.status === "recorded" && canWrite("payment:record") &&
            <button className="font-bold text-muted hover:text-red-700" onClick={() => {
              const reason = window.prompt("Reason for reversing this payment?");
              if (reason?.trim()) reverse.mutate({ id: p.id, reason });
            }}>Reverse</button>}</td></tr>)}</tbody></table></div>}
  </div>;
}

export function PaymentCreatePage() {
  const { bizId, currency } = useBiz();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const idempotencyKey = useRef(crypto.randomUUID());
  const [customerId, setCustomerId] = useState(params.get("customer") ?? "");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(todayISO());
  const [method, setMethod] = useState("cash");
  const [reference, setReference] = useState("");
  const [alloc, setAlloc] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const customers = useQuery({ queryKey: ["customers", bizId, ""],
    queryFn: () => api<Page<Customer>>("/customers?limit=200&is_active=true") });
  const invoices = useQuery({ queryKey: ["customer-invoices", bizId, customerId],
    enabled: !!customerId,
    queryFn: () => api<Page<Invoice>>(`/customers/${customerId}/invoices?limit=100`) });
  const open = useMemo(() => (invoices.data?.items ?? []).filter(
    (i) => i.lifecycle === "issued" && num(i.outstanding_amount) > 0), [invoices.data]);
  const allocTotal = Object.values(alloc).reduce((s, v) => s + num(v), 0);
  const create = useMutation({
    mutationFn: () => api<Payment>("/payments", { method: "POST",
      headers: { "Idempotency-Key": idempotencyKey.current },
      body: JSON.stringify({ customer_id: customerId, amount,
        currency_code: currency, payment_date: date, method,
        reference: reference || null,
        allocations: Object.entries(alloc).filter(([, v]) => num(v) > 0)
          .map(([invoice_id, v]) => ({ invoice_id, amount: v })) }) }),
    onSuccess: () => navigate("/app/payments"),
    onError: (e) => setError(errMsg(e)),
  });
  const submit = () => {
    setError("");
    if (!customerId) return setError("Select a customer first.");
    if (num(amount) <= 0) return setError("Enter a payment amount above zero.");
    if (allocTotal > num(amount)) return setError("Allocations exceed the payment amount.");
    for (const inv of open) {
      if (num(alloc[inv.id]) > num(inv.outstanding_amount))
        return setError(`Allocation exceeds outstanding balance of ${inv.invoice_number}.`);
    }
    create.mutate();
  };
  return <div className="mx-auto max-w-3xl">
    <Head title="Record payment" sub="Allocate to open invoices — partial payments are supported." />
    <Notice error={error} />
    <form className={`${card} grid gap-4 sm:grid-cols-2`} onSubmit={(e) => e.preventDefault()}>
      <div><label className={label}>Customer *</label>
        <select className={input} value={customerId}
          onChange={(e) => { setCustomerId(e.target.value); setAlloc({}); }}>
          <option value="">Select customer…</option>
          {customers.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select></div>
      <div><label className={label}>Amount ({currency}) *</label>
        <input type="number" min="0" step="any" className={input} value={amount}
          onChange={(e) => setAmount(e.target.value)} /></div>
      <div><label className={label}>Payment date</label>
        <input type="date" className={input} value={date} onChange={(e) => setDate(e.target.value)} /></div>
      <div><label className={label}>Method</label>
        <select className={input} value={method} onChange={(e) => setMethod(e.target.value)}>
          {["cash", "bank_transfer", "cheque", "card", "mobile_wallet", "other"].map((m) =>
            <option key={m} value={m}>{m.replace("_", " ")}</option>)}
        </select></div>
      <div className="sm:col-span-2"><label className={label}>Reference</label>
        <input className={input} value={reference} onChange={(e) => setReference(e.target.value)}
          placeholder="Bank reference / cheque number" /></div>
      <div className="sm:col-span-2">
        <label className={label}>Allocate to open invoices</label>
        {!customerId && <p className="text-sm text-muted">Select a customer to see open invoices.</p>}
        {customerId && invoices.isLoading && <Loader2 className="animate-spin text-secondary" size={20} />}
        {customerId && !invoices.isLoading && open.length === 0 &&
          <p className="text-sm text-muted">No open invoices for this customer. The payment will be recorded unallocated.</p>}
        <div className="space-y-2">{open.map((inv) =>
          <div key={inv.id} className="flex flex-wrap items-center gap-3 rounded-2xl bg-ivory px-4 py-3 text-sm">
            <Link className="font-bold text-primary" to={`/app/invoices/${inv.id}`}>{inv.invoice_number}</Link>
            <Badge status={inv.status} />
            <span className="tnum text-muted">outstanding {pkr(inv.outstanding_amount, currency)} · due {inv.due_date}</span>
            <input type="number" min="0" step="any" aria-label={`Allocate to ${inv.invoice_number}`}
              className={`${input} ml-auto w-36`} placeholder="0.00"
              value={alloc[inv.id] ?? ""}
              onChange={(e) => setAlloc({ ...alloc, [inv.id]: e.target.value })} />
            <button type="button" className="text-xs font-bold text-secondary"
              onClick={() => setAlloc({ ...alloc, [inv.id]: inv.outstanding_amount })}>Full</button>
          </div>)}</div>
        <p className="tnum mt-3 text-right text-sm">
          Allocated <b>{pkr(allocTotal, currency)}</b> of <b>{pkr(amount || 0, currency)}</b>
          {allocTotal < num(amount) && <span className="text-muted"> · {pkr(num(amount) - allocTotal, currency)} unallocated</span>}
        </p></div>
      <div className="flex gap-2 sm:col-span-2">
        <button type="button" className={btn} disabled={create.isPending} onClick={submit}>
          {create.isPending ? "Recording…" : "Record payment"}</button>
        <Link className={btnGhost} to="/app/payments">Cancel</Link></div>
    </form></div>;
}

/* ---------------- Expenses ---------------- */
export function ExpensesPage() {
  const { bizId, currency, canWrite } = useBiz();
  const qc = useQueryClient();
  const now = new Date();
  const [category, setCategory] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<Expense | null>(null);
  const [form, setForm] = useState({ category: "Rent", vendor: "", description: "",
    amount: "", expense_date: todayISO(), payment_method: "cash", status: "recorded" });
  const [msg, setMsg] = useState(""); const [error, setError] = useState("");
  const q = useQuery({ queryKey: ["expenses", bizId, category],
    queryFn: () => api<Page<Expense>>(`/expenses?limit=100${category ? `&category=${encodeURIComponent(category)}` : ""}`) });
  const summary = useQuery({ queryKey: ["expense-summary", bizId, now.getFullYear(), now.getMonth() + 1],
    queryFn: () => api<{ total: string; count: number; by_category: Record<string, string> }>(
      `/expenses/summary/monthly?year=${now.getFullYear()}&month=${now.getMonth() + 1}`) });
  const categories = useQuery({ queryKey: ["expense-categories", bizId],
    queryFn: () => api<{ items: string[] }>("/expenses/categories") });
  const invalidate = () => { qc.invalidateQueries({ queryKey: ["expenses"] });
    qc.invalidateQueries({ queryKey: ["expense-summary"] }); };
  const save = useMutation({
    mutationFn: () => editing
      ? api(`/expenses/${editing.id}`, { method: "PATCH", body: JSON.stringify(form) })
      : api("/expenses", { method: "POST", body: JSON.stringify(form) }),
    onSuccess: () => { invalidate(); setShowForm(false); setEditing(null);
      setMsg("Expense saved."); setError(""); },
    onError: (e) => setError(errMsg(e)),
  });
  const voidExp = useMutation({
    mutationFn: (v: { id: string; reason: string }) =>
      api(`/expenses/${v.id}/void`, { method: "POST", body: JSON.stringify({ reason: v.reason }) }),
    onSuccess: () => { invalidate(); setMsg("Expense voided."); },
    onError: (e) => setError(errMsg(e)),
  });
  const openForm = (e?: Expense) => {
    setEditing(e ?? null);
    setForm(e ? { category: e.category, vendor: e.vendor ?? "",
      description: e.description ?? "", amount: e.amount,
      expense_date: e.expense_date, payment_method: e.payment_method ?? "cash",
      status: e.status === "void" ? "recorded" : e.status }
      : { category: "Rent", vendor: "", description: "", amount: "",
          expense_date: todayISO(), payment_method: "cash", status: "recorded" });
    setShowForm(true);
  };
  return <div>
    <Head title="Expenses" sub="Monthly summary counts recorded and paid expenses; voided ones are excluded."
      action={canWrite("expense:write") && <button className={btn} onClick={() => openForm()}><Plus size={16} /> Add expense</button>} />
    <Notice msg={msg} error={error} />
    <section className="mb-4 grid gap-4 sm:grid-cols-2">
      <article className={card}>
        <p className="text-xs font-bold uppercase tracking-wider text-muted">
          This month ({now.toLocaleString("en-PK", { month: "long", year: "numeric" })})</p>
        <p className="tnum mt-2 text-2xl font-extrabold text-primary">
          {summary.data ? pkr(summary.data.total, currency) : "—"}</p>
        <p className="text-xs text-muted">{summary.data ? `${summary.data.count} expense(s)` : "Loading…"}</p>
      </article>
      <article className={card}><p className="mb-2 text-xs font-bold uppercase tracking-wider text-muted">By category</p>
        {summary.data && Object.keys(summary.data.by_category).length === 0 &&
          <p className="text-sm text-muted">No expenses this month yet.</p>}
        <ul className="tnum space-y-1 text-sm">{summary.data &&
          Object.entries(summary.data.by_category).map(([c, v]) =>
            <li key={c} className="flex justify-between"><span>{c}</span><b>{pkr(v, currency)}</b></li>)}</ul>
      </article>
    </section>
    <div className="mb-4 max-w-xs"><select className={input} value={category}
      onChange={(e) => setCategory(e.target.value)}>
      <option value="">All categories</option>
      {categories.data?.items.map((c) => <option key={c} value={c}>{c}</option>)}
    </select></div>
    {showForm && <form className={`${card} mb-4 grid gap-4 sm:grid-cols-2`}
      onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(); }}>
      <h2 className="font-bold text-primary sm:col-span-2">{editing ? "Edit expense" : "New expense"}</h2>
      <div><label className={label}>Category *</label>
        <input className={input} list="expense-categories" required value={form.category}
          onChange={(e) => setForm({ ...form, category: e.target.value })} />
        <datalist id="expense-categories">
          {categories.data?.items.map((c) => <option key={c} value={c} />)}</datalist></div>
      <div><label className={label}>Amount ({currency}) *</label>
        <input type="number" min="0" step="any" required className={input} value={form.amount}
          onChange={(e) => setForm({ ...form, amount: e.target.value })} /></div>
      <div><label className={label}>Vendor</label>
        <input className={input} value={form.vendor}
          onChange={(e) => setForm({ ...form, vendor: e.target.value })} /></div>
      <div><label className={label}>Date</label>
        <input type="date" className={input} value={form.expense_date}
          onChange={(e) => setForm({ ...form, expense_date: e.target.value })} /></div>
      <div><label className={label}>Payment method</label>
        <select className={input} value={form.payment_method}
          onChange={(e) => setForm({ ...form, payment_method: e.target.value })}>
          {["cash", "bank_transfer", "cheque", "card", "mobile_wallet", "other"].map((m) =>
            <option key={m} value={m}>{m.replace("_", " ")}</option>)}</select></div>
      <div><label className={label}>Status</label>
        <select className={input} value={form.status}
          onChange={(e) => setForm({ ...form, status: e.target.value })}>
          <option value="recorded">Recorded</option><option value="paid">Paid</option>
          <option value="scheduled">Scheduled</option></select></div>
      <div className="sm:col-span-2"><label className={label}>Description</label>
        <textarea className={input} value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
      <div className="flex gap-2 sm:col-span-2">
        <button className={btn} disabled={save.isPending}>{save.isPending ? "Saving…" : "Save expense"}</button>
        <button type="button" className={btnGhost} onClick={() => setShowForm(false)}>Cancel</button></div>
    </form>}
    <State q={q} empty={q.data?.total === 0 ? "No expenses found" : undefined} />
    {q.data && q.data.total > 0 && <div className={`${card} overflow-x-auto p-0`}>
      <table className="w-full min-w-[720px] text-left text-sm">
        <thead><tr className="border-b border-black/5 text-xs uppercase tracking-wider text-muted">
          <th className="px-5 py-3">Date</th><th className="px-5 py-3">Category</th>
          <th className="px-5 py-3">Vendor / description</th><th className="px-5 py-3">Status</th>
          <th className="px-5 py-3 text-right">Amount</th><th className="px-5 py-3" /></tr></thead>
        <tbody>{q.data.items.map((e) => <tr key={e.id} className="border-b border-black/5 last:border-0 hover:bg-ivory/60">
          <td className="px-5 py-3.5 font-semibold">{e.expense_date}</td>
          <td className="px-5 py-3.5">{e.category}</td>
          <td className="px-5 py-3.5 text-muted">{[e.vendor, e.description].filter(Boolean).join(" · ") || "—"}</td>
          <td className="px-5 py-3.5"><Badge status={e.status} /></td>
          <td className="tnum px-5 py-3.5 text-right font-bold text-primary">{pkr(e.amount, currency)}</td>
          <td className="px-5 py-3.5 text-right whitespace-nowrap">
            {canWrite("expense:write") && e.status !== "void" && <>
              <button className="mr-3 font-bold text-secondary" onClick={() => openForm(e)}>Edit</button>
              <button className="font-bold text-muted hover:text-red-700" onClick={() => {
                const reason = window.prompt("Reason for voiding this expense?");
                if (reason?.trim()) voidExp.mutate({ id: e.id, reason });
              }}>Void</button></>}
          </td></tr>)}</tbody></table></div>}
  </div>;
}
