import { useEffect, useRef, useState, type DragEvent, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileScan, Loader2, RefreshCw, Trash2, UploadCloud, XCircle } from "lucide-react";
import { api, apiUpload } from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  pkr, STATUS_CLASS, STATUS_LABEL,
  type Customer, type DocumentRecord, type Extraction, type Page,
} from "../lib/finance";

const input = "w-full rounded-xl border border-black/10 bg-card px-3.5 py-2.5 text-sm outline-none focus:border-secondary focus:ring-2 focus:ring-accent/50";
const label = "mb-1 block text-xs font-bold uppercase tracking-wider text-muted";
const btn = "inline-flex items-center gap-2 rounded-full bg-secondary px-4 py-2.5 text-sm font-bold text-white hover:bg-primary disabled:opacity-60";
const btnGhost = "inline-flex items-center gap-2 rounded-full bg-card px-4 py-2.5 text-sm font-bold text-primary ring-1 ring-black/10 hover:bg-ivory disabled:opacity-60";
const card = "rounded-3xl bg-card p-5 shadow-sm ring-1 ring-black/5";
const errMsg = (e: unknown) => e instanceof Error ? e.message : "Something went wrong.";

function useBiz() {
  const { activeBusinessId, activeMembership } = useAuth();
  return { bizId: activeBusinessId ?? "",
           currency: activeMembership?.business.currency_code ?? "PKR",
           can: (p: string) => activeMembership?.permissions.includes(p) ?? false };
}

export function DocBadge({ status }: { status: string }) {
  return <span className={`inline-block rounded-full px-2.5 py-0.5 text-[11px] font-bold ${STATUS_CLASS[status] ?? "bg-black/5 text-muted"}`}>
    {STATUS_LABEL[status] ?? status}</span>;
}

function Notice({ msg, error }: { msg?: string; error?: string }) {
  if (error) return <p className="mb-4 rounded-2xl bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">{error}</p>;
  if (msg) return <p className="mb-4 rounded-2xl bg-accent/30 px-4 py-3 text-sm font-semibold text-primary">{msg}</p>;
  return null;
}

const ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp";
const MAX_MB = 10;

function validateFile(file: File): string | null {
  if (!/\.(pdf|jpe?g|png|webp)$/i.test(file.name)) return "Only PDF, JPG, PNG and WebP files are supported.";
  if (file.size > MAX_MB * 1024 * 1024) return `File is larger than the ${MAX_MB} MB limit.`;
  if (file.size === 0) return "That file is empty.";
  return null;
}

/* ---------------- List + upload ---------------- */
export function DocumentsPage() {
  const { bizId, can } = useBiz();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const fileRef = useRef<HTMLInputElement>(null);
  const [status, setStatus] = useState("");
  const [drag, setDrag] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [msg, setMsg] = useState(""); const [error, setError] = useState("");
  const q = useQuery({ queryKey: ["documents", bizId, status],
    queryFn: () => api<Page<DocumentRecord> & {
      ocr_available: boolean; vision_ocr_available: boolean;
    }>(
      `/documents?limit=100${status ? `&status=${status}` : ""}`) });

  const upload = useMutation({
    mutationFn: (file: File) => apiUpload<DocumentRecord>(
      "/documents/upload", file, setProgress),
    onSuccess: (doc) => {
      setProgress(null); setError("");
      qc.invalidateQueries({ queryKey: ["documents"] });
      setMsg(doc.duplicate_warning
        ? "Uploaded — note: an identical file was already uploaded in this workspace (duplicate warning)."
        : "Uploaded. Review the extracted fields before verifying.");
      navigate(`/app/documents/${doc.id}`);
    },
    onError: (e) => { setProgress(null); setError(errMsg(e)); },
  });

  const pick = (file: File | undefined) => {
    if (!file) return;
    const problem = validateFile(file);
    if (problem) { setError(problem); return; }
    setError(""); setMsg(""); setProgress(0);
    upload.mutate(file);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault(); setDrag(false);
    pick(e.dataTransfer.files?.[0]);
  };

  return <div>
    <div className="mb-6">
      <h1 className="text-2xl font-extrabold text-primary">Documents</h1>
      <p className="mt-1 text-sm text-muted">
        Upload an invoice PDF or image. Extraction is a draft — an invoice is
        created only after you review and verify it.
      </p>
    </div>
    <Notice msg={msg} error={error} />
    {q.data && !q.data.ocr_available && (
      <p className="mb-4 flex gap-2 rounded-2xl bg-highlight/20 px-4 py-3 text-sm font-medium text-primary">
        <AlertTriangle size={18} className="mt-0.5 shrink-0" />
        <span>No OCR provider is configured, so <b>image</b> uploads (JPG/PNG/WebP and
        scanned PDFs) cannot be read automatically — they open for manual entry.
        Digital invoice PDFs are read from their text layer. You can also{" "}
        <Link className="font-bold text-secondary underline" to="/app/invoices/new">
          create an invoice manually</Link>.</span>
      </p>)}
    {q.data?.vision_ocr_available && (
      <p className="mb-4 flex gap-2 rounded-2xl bg-accent/30 px-4 py-3 text-sm font-medium text-primary">
        <AlertTriangle size={18} className="mt-0.5 shrink-0" />
        <span>Privacy notice: invoice images (including the first image on scanned PDFs)
          are sent to Google Gemini for extraction. No invoice or customer record is
          created until you review and verify the extracted details.</span>
      </p>)}
    {can("document:upload") && (
      <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)} onDrop={onDrop}
        className={`${card} mb-5 border-2 border-dashed text-center ${drag ? "border-secondary bg-accent/15" : "border-black/10"}`}>
        <UploadCloud className="mx-auto text-secondary" size={36} />
        <p className="mt-2 font-bold text-primary">Drag &amp; drop an invoice here</p>
        <p className="mt-1 text-sm text-muted">PDF, JPG, PNG or WebP · up to {MAX_MB} MB · stored privately in this workspace</p>
        <button className={`${btn} mt-4`} disabled={upload.isPending}
          onClick={() => fileRef.current?.click()}>
          {upload.isPending ? <Loader2 className="animate-spin" size={16} /> : <FileScan size={16} />}
          {upload.isPending ? "Uploading & extracting…" : "Choose file"}
        </button>
        <input ref={fileRef} type="file" accept={ACCEPT} className="hidden"
          onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
        {progress !== null && (
          <div className="mx-auto mt-4 max-w-sm">
            <div className="h-2 overflow-hidden rounded-full bg-black/10">
              <div className="h-full bg-secondary transition-all" style={{ width: `${progress}%` }} />
            </div>
            <p className="tnum mt-1 text-xs font-bold text-muted">{progress}%</p>
          </div>)}
      </div>)}
    <div className="mb-4 flex flex-wrap gap-2">
      {["", "needs_review", "verified", "rejected", "failed"].map((s) => (
        <button key={s || "all"} onClick={() => setStatus(s)}
          className={`rounded-full px-3.5 py-1.5 text-sm font-bold ${status === s ? "bg-primary text-white" : "bg-card text-primary ring-1 ring-black/10"}`}>
          {s ? STATUS_LABEL[s] : "All"}
        </button>))}
    </div>
    {q.isLoading && <div className={`${card} grid place-items-center py-14`}>
      <Loader2 className="animate-spin text-secondary" size={30} /></div>}
    {q.isError && <div className={`${card} py-10 text-center`}>
      <p className="font-bold text-red-700">{errMsg(q.error)}</p>
      <button className={`${btnGhost} mt-4`} onClick={() => q.refetch()}>Retry</button></div>}
    {q.data && q.data.total === 0 && <div className={`${card} py-12 text-center`}>
      <p className="font-bold text-primary">No documents yet</p>
      <p className="mt-1 text-sm text-muted">Upload your first invoice above — nothing is pre-filled.</p></div>}
    {q.data && q.data.total > 0 && <div className={`${card} overflow-x-auto p-0`}>
      <table className="w-full min-w-[680px] text-left text-sm">
        <thead><tr className="border-b border-black/5 text-xs uppercase tracking-wider text-muted">
          <th className="px-5 py-3">Document</th><th className="px-5 py-3">Status</th>
          <th className="px-5 py-3">Size</th><th className="px-5 py-3">Uploaded</th><th className="px-5 py-3" /></tr></thead>
        <tbody>{q.data.items.map((d) => <tr key={d.id} className="border-b border-black/5 last:border-0 hover:bg-ivory/60">
          <td className="px-5 py-3.5">
            <Link className="font-bold text-primary hover:text-secondary" to={`/app/documents/${d.id}`}>
              {d.original_name}</Link>
            {d.failure_reason && <span className="block max-w-md truncate text-xs text-muted">{d.failure_reason}</span>}
          </td>
          <td className="px-5 py-3.5"><DocBadge status={d.status} /></td>
          <td className="tnum px-5 py-3.5 text-muted">{(d.size_bytes / 1024).toFixed(1)} KB</td>
          <td className="px-5 py-3.5 text-muted">{new Date(d.created_at).toLocaleDateString("en-PK")}</td>
          <td className="px-5 py-3.5 text-right">
            {d.invoice_id
              ? <Link className="font-bold text-secondary" to={`/app/invoices/${d.invoice_id}`}>View invoice</Link>
              : <Link className="font-bold text-secondary" to={`/app/documents/${d.id}`}>Review</Link>}
          </td></tr>)}</tbody>
      </table></div>}
  </div>;
}

/* ---------------- Detail / review ---------------- */
const FIELD_DEFS: { key: string; label: string; type?: string }[] = [
  { key: "invoice_number", label: "Invoice number *" },
  { key: "customer_name", label: "Customer name (extracted)" },
  { key: "issue_date", label: "Issue date *", type: "date" },
  { key: "due_date", label: "Due date", type: "date" },
  { key: "currency_code", label: "Currency *" },
  { key: "subtotal", label: "Subtotal", type: "number" },
  { key: "discount_total", label: "Discount", type: "number" },
  { key: "tax_total", label: "Tax", type: "number" },
  { key: "total", label: "Total *", type: "number" },
];

export function DocumentDetailPage() {
  const { id = "" } = useParams();
  const { bizId, currency, can } = useBiz();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [msg, setMsg] = useState(""); const [error, setError] = useState("");
  const [form, setForm] = useState<Record<string, string>>({});
  const [items, setItems] = useState<{ description: string; quantity: string; unit_price: string }[]>([]);
  const [customerChoice, setCustomerChoice] = useState<"existing" | "create">("create");
  const [customerId, setCustomerId] = useState("");
  const [confirmDup, setConfirmDup] = useState(false);

  const doc = useQuery({ queryKey: ["document", bizId, id],
    queryFn: () => api<DocumentRecord>(`/documents/${id}`) });
  const ext = useQuery({ queryKey: ["extraction", bizId, id],
    queryFn: () => api<Extraction>(`/documents/${id}/extraction`) });
  const customers = useQuery({ queryKey: ["customers", bizId, ""],
    queryFn: () => api<Page<Customer>>("/customers?limit=100") });

  useEffect(() => {
    if (!ext.data) return;
    const next: Record<string, string> = {};
    for (const { key } of FIELD_DEFS) next[key] = ext.data.fields[key]?.value ?? "";
    setForm(next);
    setItems(ext.data.line_items.map((i) => ({
      description: i.description, quantity: i.quantity, unit_price: i.unit_price })));
    const name = ext.data.fields.customer_name?.value?.trim().toLowerCase();
    const match = customers.data?.items.find((c) => c.name.trim().toLowerCase() === name);
    if (match) { setCustomerChoice("existing"); setCustomerId(match.id); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ext.data?.id, customers.data?.total]);

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["document", bizId, id] });
    qc.invalidateQueries({ queryKey: ["extraction", bizId, id] });
    qc.invalidateQueries({ queryKey: ["documents"] });
  };
  const saveCorrections = useMutation({
    mutationFn: () => api<Extraction>(`/documents/${id}/extraction`, {
      method: "PATCH",
      body: JSON.stringify({ fields: form,
        line_items: items.filter((i) => i.description.trim()).map((i) => ({
          description: i.description, quantity: i.quantity || "1",
          unit_price: i.unit_price || "0" })) }),
    }),
    onSuccess: () => { invalidate(); setMsg("Corrections saved."); setError(""); },
    onError: (e) => setError(errMsg(e)),
  });
  const verify = useMutation({
    mutationFn: async () => {
      await saveCorrections.mutateAsync();
      return api<{ document: DocumentRecord; invoice: { id: string } }>(
        `/documents/${id}/verify`, { method: "POST", body: JSON.stringify({
          customer_id: customerChoice === "existing" ? customerId || null : null,
          create_customer: customerChoice === "create",
          confirm_duplicate: confirmDup }) });
    },
    onSuccess: (out) => {
      qc.invalidateQueries();
      navigate(`/app/invoices/${out.invoice.id}`);
    },
    onError: (e) => setError(errMsg(e)),
  });
  const act = useMutation({
    mutationFn: (action: "retry" | "reject") =>
      api<DocumentRecord>(`/documents/${id}/${action}`, { method: "POST" }),
    onSuccess: (_d, action) => { invalidate();
      setMsg(action === "retry" ? "Extraction re-run." : "Document rejected."); setError(""); },
    onError: (e) => setError(errMsg(e)),
  });

  if (doc.isLoading || ext.isLoading) return <div className={`${card} grid place-items-center py-14`}>
    <Loader2 className="animate-spin text-secondary" size={30} /></div>;
  if (doc.isError) return <div className={`${card} py-10 text-center`}>
    <p className="font-bold text-red-700">{errMsg(doc.error)}</p>
    <Link className={`${btnGhost} mt-4`} to="/app/documents">Back to documents</Link></div>;
  const d = doc.data!;
  const e = ext.data;
  const done = d.status === "verified" || d.status === "rejected";

  return <div>
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="break-all text-2xl font-extrabold text-primary">{d.original_name}</h1>
        <p className="mt-1 flex items-center gap-2 text-sm text-muted">
          <DocBadge status={d.status} />
          {e && <span>Extraction attempt {e.attempt_number} · provider: {e.provider}</span>}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        {d.invoice_id && <Link className={btn} to={`/app/invoices/${d.invoice_id}`}>
          <CheckCircle2 size={16} /> View invoice</Link>}
        {!done && can("document:upload") && <>
          <button className={btnGhost} disabled={act.isPending} onClick={() => act.mutate("retry")}>
            <RefreshCw size={16} /> Retry extraction</button>
          <button className={btnGhost} disabled={act.isPending} onClick={() => act.mutate("reject")}>
            <XCircle size={16} /> Reject</button>
        </>}
      </div>
    </div>
    <Notice msg={msg} error={error} />
    {d.failure_reason && !done && (
      <p className="mb-4 flex gap-2 rounded-2xl bg-highlight/20 px-4 py-3 text-sm font-medium text-primary">
        <AlertTriangle size={18} className="mt-0.5 shrink-0" />
        <span>{d.failure_reason} Fill the fields below manually, or{" "}
          <Link className="font-bold text-secondary underline" to="/app/invoices/new">
            create the invoice manually</Link>.</span>
      </p>)}
    {e && e.warnings.length > 0 && !done && (
      <div className="mb-4 rounded-2xl bg-highlight/15 px-4 py-3 text-sm text-primary">
        <p className="font-bold">Review warnings</p>
        <ul className="mt-1 list-disc pl-5">{e.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
      </div>)}

    <form className={`${card} mb-5`} onSubmit={(ev: FormEvent) => {
      ev.preventDefault(); if (!done) verify.mutate(); }}>
      <h2 className="mb-4 font-bold text-primary">Extracted fields — correct anything wrong</h2>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {FIELD_DEFS.map(({ key, label: text, type }) => {
          const field = e?.fields[key];
          return <div key={key}>
            <label className={label}>{text}
              {field && <span className={`ml-2 rounded-full px-2 py-0.5 text-[10px] font-bold normal-case tracking-normal ${
                field.corrected ? "bg-accent/40 text-primary"
                : field.confidence >= 0.85 ? "bg-accent/40 text-primary"
                : "bg-highlight/30 text-primary"}`}>
                {field.corrected ? "corrected by you"
                  : `${Math.round(field.confidence * 100)}% confidence`}
              </span>}
            </label>
            <input className={input} type={type ?? "text"} disabled={done}
              step={type === "number" ? "0.01" : undefined} min={type === "number" ? "0" : undefined}
              value={form[key] ?? ""}
              onChange={(ev) => setForm({ ...form, [key]: ev.target.value })} />
          </div>;
        })}
      </div>

      <h3 className="mb-2 mt-6 font-bold text-primary">Line items</h3>
      {items.length === 0 && <p className="mb-2 text-sm text-muted">
        No line items extracted — add them, or verify with the total only.</p>}
      <div className="space-y-2">
        {items.map((item, i) => <div key={i} className="grid grid-cols-[1fr_90px_130px_36px] items-end gap-2">
          <div>{i === 0 && <label className={label}>Description</label>}
            <input className={input} disabled={done} value={item.description}
              onChange={(ev) => setItems(items.map((x, n) => n === i ? { ...x, description: ev.target.value } : x))} /></div>
          <div>{i === 0 && <label className={label}>Qty</label>}
            <input className={input} type="number" step="0.001" min="0" disabled={done} value={item.quantity}
              onChange={(ev) => setItems(items.map((x, n) => n === i ? { ...x, quantity: ev.target.value } : x))} /></div>
          <div>{i === 0 && <label className={label}>Unit price ({currency})</label>}
            <input className={input} type="number" step="0.01" min="0" disabled={done} value={item.unit_price}
              onChange={(ev) => setItems(items.map((x, n) => n === i ? { ...x, unit_price: ev.target.value } : x))} /></div>
          <button type="button" aria-label="Remove item" disabled={done}
            className="grid h-10 w-9 place-items-center rounded-xl text-muted hover:bg-red-50 hover:text-red-700 disabled:opacity-40"
            onClick={() => setItems(items.filter((_, n) => n !== i))}><Trash2 size={16} /></button>
        </div>)}
      </div>
      {!done && <button type="button" className={`${btnGhost} mt-3`}
        onClick={() => setItems([...items, { description: "", quantity: "1", unit_price: "" }])}>
        Add item</button>}
      {items.length > 0 && <p className="tnum mt-3 text-sm font-bold text-primary">
        Items subtotal: {pkr(items.reduce((s, i) =>
          s + (Number(i.quantity) || 0) * (Number(i.unit_price) || 0), 0), currency)}
      </p>}

      {!done && <>
        <h3 className="mb-2 mt-6 font-bold text-primary">Customer — your explicit choice</h3>
        <div className="flex flex-wrap items-center gap-4 text-sm font-semibold text-primary">
          <label className="flex items-center gap-2">
            <input type="radio" checked={customerChoice === "create"}
              onChange={() => setCustomerChoice("create")} />
            Create new customer{form.customer_name ? ` “${form.customer_name}”` : ""}
          </label>
          <label className="flex items-center gap-2">
            <input type="radio" checked={customerChoice === "existing"}
              onChange={() => setCustomerChoice("existing")} />
            Use existing customer
          </label>
          {customerChoice === "existing" && (
            <select className={`${input} max-w-xs`} value={customerId}
              onChange={(ev) => setCustomerId(ev.target.value)} required>
              <option value="">Select customer…</option>
              {customers.data?.items.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>))}
            </select>)}
        </div>
        <label className="mt-4 flex items-center gap-2 text-sm font-medium text-muted">
          <input type="checkbox" checked={confirmDup}
            onChange={(ev) => setConfirmDup(ev.target.checked)} />
          Create even if this invoice number already exists for the customer
        </label>
        <div className="mt-5 flex flex-wrap gap-2">
          {can("invoice:write")
            ? <button className={btn} disabled={verify.isPending}>
                {verify.isPending ? <Loader2 className="animate-spin" size={16} /> : <CheckCircle2 size={16} />}
                Verify &amp; create invoice</button>
            : <p className="text-sm font-semibold text-muted">
                Your role cannot create invoices — ask an owner/admin to verify.</p>}
          <button type="button" className={btnGhost} disabled={saveCorrections.isPending}
            onClick={() => saveCorrections.mutate()}>
            {saveCorrections.isPending ? "Saving…" : "Save corrections only"}</button>
        </div>
        <p className="mt-3 text-xs text-muted">
          Nothing is saved as an invoice until you verify. Totals are checked:
          subtotal − discount + tax must match the total.
        </p>
      </>}
    </form>
  </div>;
}
