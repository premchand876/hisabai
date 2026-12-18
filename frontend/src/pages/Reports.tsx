import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, FileSpreadsheet, FileText, Loader2 } from "lucide-react";
import { api, apiDownload } from "../lib/api";
import { useAuth } from "../lib/auth";
import { num, pkr } from "../lib/finance";

const input = "w-full rounded-xl border border-black/10 bg-card px-3.5 py-2.5 text-sm outline-none focus:border-secondary focus:ring-2 focus:ring-accent/50";
const label = "mb-1 block text-xs font-bold uppercase tracking-wider text-muted";
const btn = "inline-flex items-center gap-2 rounded-full bg-secondary px-4 py-2.5 text-sm font-bold text-white hover:bg-primary disabled:opacity-60";
const btnGhost = "inline-flex items-center gap-2 rounded-full bg-card px-4 py-2.5 text-sm font-bold text-primary ring-1 ring-black/10 hover:bg-ivory disabled:opacity-60";
const card = "rounded-3xl bg-card p-5 shadow-sm ring-1 ring-black/5";

interface Column { key: string; label: string; numeric: boolean }
interface ReportData {
  report_type: string; title: string; business_name: string;
  currency_code: string; period: { label: string };
  as_of: string; generated_at: string;
  columns: Column[]; rows: Record<string, string | number | null>[];
  total: number; totals: Record<string, string>;
  definitions: string[]; extra: Record<string, Record<string, string>>;
}

const TYPES = [
  { id: "customers", label: "Customer receivables" },
  { id: "invoices", label: "Invoices" },
  { id: "payments", label: "Payments" },
  { id: "expenses", label: "Expenses" },
  { id: "overdue", label: "Overdue accounts" },
  { id: "monthly-summary", label: "Monthly summary" },
] as const;

const errMsg = (e: unknown) => e instanceof Error ? e.message : "Something went wrong.";

export function ReportsPage() {
  const { activeBusinessId, activeMembership } = useAuth();
  const bizId = activeBusinessId ?? "";
  const canExport = activeMembership?.permissions.includes("report:export") ?? false;
  const [type, setType] = useState<string>("customers");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [status, setStatus] = useState("");
  const [method, setMethod] = useState("");
  const [category, setCategory] = useState("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState("");

  const dated = !["customers", "overdue"].includes(type);
  const params = new URLSearchParams();
  if (dated && from) params.set("date_from", from);
  if (dated && to) params.set("date_to", to);
  if (type === "invoices" && status) params.set("status", status);
  if (type === "expenses" && status) params.set("status", status);
  if (type === "payments" && method) params.set("method", method);
  if (type === "expenses" && category) params.set("category", category);
  const qs = params.toString();

  const q = useQuery({
    queryKey: ["report", bizId, type, qs],
    queryFn: () => api<ReportData>(`/reports/${type}${qs ? `?${qs}` : ""}`),
    enabled: !!bizId,
  });
  const report = q.data;

  const exportAs = async (format: "csv" | "xlsx" | "pdf") => {
    setDownloading(format); setMsg(""); setError("");
    try {
      const filters: Record<string, string> = {};
      if ((type === "invoices" || type === "expenses") && status) filters.status = status;
      if (type === "payments" && method) filters.method = method;
      if (type === "expenses" && category) filters.category = category;
      const filename = await apiDownload("/reports/export", {
        method: "POST",
        body: JSON.stringify({
          report_type: type, format,
          date_from: dated && from ? from : null,
          date_to: dated && to ? to : null,
          filters,
        }),
      });
      setMsg(`Downloaded ${filename}. Totals match the preview below.`);
    } catch (e) { setError(errMsg(e)); }
    finally { setDownloading(""); }
  };

  return <div>
    <div className="mb-6">
      <h1 className="text-2xl font-extrabold text-primary">Reports</h1>
      <p className="mt-1 text-sm text-muted">
        Every total is calculated from your records — the same numbers as the dashboard.
      </p>
    </div>
    {error && <p className="mb-4 rounded-2xl bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">{error}</p>}
    {msg && <p className="mb-4 rounded-2xl bg-accent/30 px-4 py-3 text-sm font-semibold text-primary">{msg}</p>}

    <section className={`${card} mb-4`}>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div><label className={label}>Report</label>
          <select className={input} value={type} onChange={(e) => setType(e.target.value)}>
            {TYPES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
          </select></div>
        {dated && <>
          <div><label className={label}>From</label>
            <input type="date" className={input} value={from} onChange={(e) => setFrom(e.target.value)} /></div>
          <div><label className={label}>To</label>
            <input type="date" className={input} value={to} onChange={(e) => setTo(e.target.value)} /></div>
        </>}
        {type === "invoices" && <div><label className={label}>Status</label>
          <select className={input} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {["draft", "unpaid", "partially_paid", "paid", "overdue", "void"].map((s) =>
              <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}
          </select></div>}
        {type === "payments" && <div><label className={label}>Method</label>
          <select className={input} value={method} onChange={(e) => setMethod(e.target.value)}>
            <option value="">All methods</option>
            {["cash", "bank_transfer", "cheque", "card", "other"].map((s) =>
              <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}
          </select></div>}
        {type === "expenses" && <>
          <div><label className={label}>Category</label>
            <input className={input} value={category} placeholder="e.g. Rent"
              onChange={(e) => setCategory(e.target.value)} /></div>
          <div><label className={label}>Status</label>
            <select className={input} value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All statuses</option>
              {["recorded", "paid", "scheduled", "void"].map((s) =>
                <option key={s} value={s}>{s}</option>)}
            </select></div>
        </>}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        {canExport ? <>
          <button className={btn} disabled={!!downloading || q.isLoading}
            onClick={() => exportAs("csv")}>
            <Download size={16} /> CSV</button>
          <button className={btnGhost} disabled={!!downloading || q.isLoading}
            onClick={() => exportAs("xlsx")}>
            <FileSpreadsheet size={16} /> Excel</button>
          <button className={btnGhost} disabled={!!downloading || q.isLoading}
            onClick={() => exportAs("pdf")}>
            <FileText size={16} /> PDF</button>
          {downloading && <Loader2 className="animate-spin text-secondary" size={18} />}
        </> : <p className="text-sm font-medium text-muted">
          You can view reports, but exporting needs the report:export permission —
          ask the workspace owner to grant it in Settings.
        </p>}
      </div>
    </section>

    {q.isLoading && <div className={`${card} grid place-items-center py-14`}>
      <Loader2 className="animate-spin text-secondary" size={30} /></div>}
    {q.isError && <div className={`${card} py-10 text-center`}>
      <p className="font-bold text-red-700">{errMsg(q.error)}</p>
      <button className={`${btnGhost} mt-4`} onClick={() => q.refetch()}>Retry</button></div>}

    {report && <section className={card}>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-lg font-extrabold text-primary">{report.title}</h2>
          <p className="text-sm text-muted">
            {report.business_name} · {report.period.label} · {report.currency_code}
            {" "}· generated {report.generated_at}
          </p>
        </div>
        <span className="text-sm font-semibold text-muted">{report.total} row(s)</span>
      </div>

      {report.rows.length === 0
        ? <div className="py-10 text-center">
            <p className="font-bold text-primary">No records in this period.</p>
            <p className="mt-1 text-sm text-muted">
              Totals below are zero — nothing is pre-filled.</p>
          </div>
        : <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead><tr className="border-b border-black/5 text-xs uppercase tracking-wider text-muted">
                {report.columns.map((c) =>
                  <th key={c.key} className={`py-2 pr-3 ${c.numeric ? "text-right" : ""}`}>{c.label}</th>)}
              </tr></thead>
              <tbody>
                {report.rows.map((row, i) =>
                  <tr key={i} className="border-b border-black/5 last:border-0">
                    {report.columns.map((c) =>
                      <td key={c.key}
                        className={`py-2.5 pr-3 ${c.numeric ? "tnum text-right font-semibold" : ""}`}>
                        {c.numeric && row[c.key] !== null && row[c.key] !== ""
                          ? num(row[c.key] as string).toLocaleString("en-PK",
                              { minimumFractionDigits: 2, maximumFractionDigits: 2 })
                          : String(row[c.key] ?? "")}
                      </td>)}
                  </tr>)}
              </tbody>
            </table>
          </div>}

      <dl className="tnum mt-5 space-y-1.5 border-t border-black/10 pt-4 text-sm">
        {Object.entries(report.totals).map(([k, v]) =>
          <div key={k} className="flex justify-between gap-4">
            <dt className="font-semibold text-muted">{k}</dt>
            <dd className="font-extrabold text-primary">{pkr(v, report.currency_code)}</dd>
          </div>)}
      </dl>

      {report.extra?.by_category && Object.keys(report.extra.by_category).length > 0 &&
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          {(["by_category", "by_month"] as const).map((key) =>
            report.extra[key] && <div key={key}>
              <h3 className="mb-2 text-xs font-bold uppercase tracking-wider text-muted">
                {key === "by_category" ? "By category" : "By month"}</h3>
              <dl className="tnum space-y-1 text-sm">
                {Object.entries(report.extra[key]).map(([k, v]) =>
                  <div key={k} className="flex justify-between">
                    <dt>{k}</dt><dd className="font-bold">{pkr(v, report.currency_code)}</dd>
                  </div>)}
              </dl>
            </div>)}
        </div>}

      <div className="mt-5 space-y-1">
        {report.definitions.map((d) =>
          <p key={d} className="text-xs leading-relaxed text-muted">{d}</p>)}
      </div>
    </section>}
  </div>;
}
