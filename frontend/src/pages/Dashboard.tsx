import { useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  AlertTriangle, ArrowDownCircle, ArrowUpCircle, Clock3, FileText, HandCoins,
  Loader2, Plus, Receipt, TrendingUp, Users, Wallet,
} from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  num, pkr, STATUS_LABEL,
  type CashFlow, type CollectionsRow, type CustomerOutstanding,
  type FinanceSummary, type OverdueRow, type RecentActivity,
} from "../lib/finance";

const card = "rounded-3xl border border-white/80 bg-white/90 p-5 shadow-sm ring-1 ring-primary/5 2xl:p-7";
const metricCard = "group relative overflow-hidden rounded-3xl border border-white bg-white p-5 shadow-sm ring-1 ring-primary/5 transition duration-200 hover:-translate-y-0.5 hover:shadow-lg 2xl:p-7";
const btn = "inline-flex items-center gap-2 rounded-full bg-secondary px-4 py-2.5 text-sm font-bold text-white hover:bg-primary 2xl:px-5 2xl:py-3 2xl:text-base";
const btnGhost = "inline-flex items-center gap-2 rounded-full bg-card px-4 py-2.5 text-sm font-bold text-primary ring-1 ring-black/10 hover:bg-ivory 2xl:px-5 2xl:py-3 2xl:text-base";
const input = "rounded-xl border border-black/10 bg-card px-3 py-2 text-sm outline-none focus:border-secondary focus:ring-2 focus:ring-accent/50";

type Preset = "current" | "previous" | "last30" | "custom";
const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function periodFor(preset: Preset, custom: { from: string; to: string }) {
  const now = new Date();
  if (preset === "custom") return { from: custom.from, to: custom.to };
  if (preset === "previous") {
    const first = new Date(now.getFullYear(), now.getMonth() - 1, 1);
    const last = new Date(now.getFullYear(), now.getMonth(), 0);
    return { from: iso(first), to: iso(last) };
  }
  if (preset === "last30") {
    const from = new Date(now); from.setDate(from.getDate() - 29);
    return { from: iso(from), to: iso(now) };
  }
  return { from: iso(new Date(now.getFullYear(), now.getMonth(), 1)),
           to: iso(new Date(now.getFullYear(), now.getMonth() + 1, 0)) };
}

const monthLabel = (m: string) => {
  const [y, mo] = m.split("-").map(Number);
  return new Date(y, mo - 1, 1).toLocaleDateString("en-PK",
    { month: "short", year: "2-digit" });
};
const shortMoney = (v: number) =>
  v >= 100000 ? `${(v / 100000).toFixed(1)}L` : v >= 1000 ? `${(v / 1000).toFixed(0)}k` : `${v}`;

function Skeleton() {
  return (
    <div aria-label="Loading dashboard" className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {[0, 1, 2, 3, 4, 5].map((i) => (
          <div key={i} className={`${card} animate-pulse`}>
            <div className="h-3 w-28 rounded bg-black/10" />
            <div className="mt-4 h-7 w-36 rounded bg-black/10" />
            <div className="mt-2 h-3 w-44 rounded bg-black/5" />
          </div>
        ))}
      </div>
      <div className={`${card} grid place-items-center py-16`}>
        <Loader2 className="animate-spin text-secondary" size={30} />
      </div>
    </div>
  );
}

export function DashboardPage() {
  const { user, activeBusinessId, activeMembership } = useAuth();
  const bizId = activeBusinessId ?? "";
  const biz = activeMembership?.business;
  const firstName = user?.full_name.trim().split(/\s+/)[0] || "there";
  const currency = biz?.currency_code ?? "PKR";
  const [preset, setPreset] = useState<Preset>("current");
  const [custom, setCustom] = useState(() => periodFor("current", { from: "", to: "" }));
  const [days, setDays] = useState<7 | 30>(30);
  const period = useMemo(() => periodFor(preset, custom), [preset, custom]);

  const summary = useQuery({
    queryKey: ["finance-summary", bizId, period.from, period.to],
    queryFn: () => api<FinanceSummary>(
      `/finance/summary?date_from=${period.from}&date_to=${period.to}`),
  });
  const collections = useQuery({
    queryKey: ["finance-collections", bizId],
    queryFn: () => api<{ items: CollectionsRow[] }>("/finance/collections?months=6"),
  });
  const overdue = useQuery({
    queryKey: ["finance-overdue", bizId],
    queryFn: () => api<{ items: OverdueRow[]; total_outstanding: string }>("/finance/overdue"),
  });
  const customers = useQuery({
    queryKey: ["finance-customer-outstanding", bizId],
    queryFn: () => api<{ items: CustomerOutstanding[] }>("/finance/customer-outstanding"),
  });
  const recent = useQuery({
    queryKey: ["finance-recent", bizId],
    queryFn: () => api<{ items: RecentActivity[] }>("/finance/recent-activity?limit=10"),
  });
  const cashflow = useQuery({
    queryKey: ["finance-cash-flow", bizId, days],
    queryFn: () => api<CashFlow>(`/finance/cash-flow?days=${days}`),
  });

  const location = useLocation();
  useEffect(() => {
    if (location.pathname.endsWith("/cash-flow")) {
      document.getElementById("cash-flow")?.scrollIntoView({ behavior: "smooth" });
    }
  }, [location.pathname, summary.data]);
  const s = summary.data;
  const chartData = (collections.data?.items ?? []).map((r) => ({
    month: monthLabel(r.month), Invoiced: num(r.invoiced),
    Collected: num(r.collected), Expenses: num(r.expenses),
  }));
  const isEmpty = !!s && num(s.total_invoiced) === 0 && num(s.outstanding_receivables) === 0
    && num(s.payments_collected) === 0 && (recent.data?.items.length ?? 0) === 0
    && (customers.data?.items.length ?? 0) === 0;

  const kpis = s ? [
    { label: "Total Invoiced", value: s.total_invoiced, note: s.definitions.total_invoiced, icon: FileText, tone: "bg-sky/10 text-sky", rule: "from-sky/70" },
    { label: "Payments Collected", value: s.payments_collected, note: s.definitions.payments_collected, icon: HandCoins, tone: "bg-secondary/10 text-secondary", rule: "from-secondary/70" },
    { label: "Outstanding Receivables", value: s.outstanding_receivables, note: s.definitions.outstanding_receivables, icon: Wallet, tone: "bg-lavender/10 text-lavender", rule: "from-lavender/70" },
    { label: "Overdue Amount", value: s.overdue_amount, note: s.definitions.overdue_amount, icon: AlertTriangle, tone: num(s.overdue_amount) > 0 ? "bg-coral/10 text-coral" : "bg-highlight/15 text-highlight", rule: num(s.overdue_amount) > 0 ? "from-coral/70" : "from-highlight/70", danger: num(s.overdue_amount) > 0 },
    { label: "Expected Collections", value: s.expected_collections, note: s.definitions.expected_collections, icon: Clock3, tone: "bg-highlight/15 text-highlight", rule: "from-highlight/70" },
    { label: "Recorded Expenses", value: s.recorded_expenses, note: s.definitions.recorded_expenses, icon: TrendingUp, tone: "bg-primary/10 text-primary", rule: "from-primary/60" },
  ] : [];

  const quickActions = (
    <div className="flex flex-wrap gap-2">
      <Link className={btn} to="/app/invoices/new"><Plus size={16} /> New Invoice</Link>
      <Link className={btnGhost} to="/app/payments/new"><HandCoins size={16} /> Record Payment</Link>
      <Link className={btnGhost} to="/app/customers"><Users size={16} /> Add Customer</Link>
      <Link className={btnGhost} to="/app/expenses"><Receipt size={16} /> Add Expense</Link>
    </div>
  );

  return (
    <div>
      <section className="relative isolate mb-6 overflow-hidden rounded-[2rem] bg-gradient-to-br from-primary via-[#0F806B] to-[#0d302d] p-6 text-white shadow-xl shadow-primary/15 sm:p-8 2xl:rounded-[2.5rem] 2xl:p-10">
        <div aria-hidden="true" className="absolute -right-16 -top-24 -z-10 h-72 w-72 rounded-full border-[44px] border-white/5" />
        <div aria-hidden="true" className="absolute -bottom-28 right-40 -z-10 h-56 w-56 rounded-full bg-highlight/15 blur-2xl" />
        <div className="relative flex flex-col gap-6 2xl:flex-row 2xl:items-end 2xl:justify-between">
          <div className="min-w-0">
            <p className="text-xs font-extrabold uppercase tracking-[0.2em] text-accent">Financial overview</p>
            <h1 className="mt-3 text-[clamp(2rem,2.5vw,3rem)] font-extrabold tracking-tight">
              Welcome back, {firstName}
            </h1>
            <p className="mt-2 text-sm text-white/70 2xl:text-base">
              {biz ? `${biz.name} · ${currency} · ${biz.timezone}` : "Your business at a glance"}
            </p>
            {s && (
              <p className="mt-4 inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/10 px-3 py-1.5 text-xs font-semibold text-white/85">
                <span className="h-1.5 w-1.5 rounded-full bg-accent" />
                {s.period.date_from} to {s.period.date_to}
              </p>
            )}
          </div>
          <div className="shrink-0">{quickActions}</div>
        </div>
      </section>

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3 2xl:mb-6">
        <div>
          <p className="text-sm font-extrabold text-primary">Reporting period</p>
          <p className="mt-0.5 text-xs text-muted">Choose a range to update your totals</p>
        </div>
        <div className="flex flex-wrap items-center gap-1 rounded-2xl bg-white p-1 shadow-sm ring-1 ring-primary/5 2xl:gap-1.5 2xl:p-1.5" role="group" aria-label="Date filter">
          {([["current", "This month"], ["previous", "Last month"],
             ["last30", "Last 30 days"], ["custom", "Custom"]] as [Preset, string][]).map(([key, label]) => (
            <button key={key} onClick={() => setPreset(key)}
              className={`rounded-xl px-3 py-2 text-xs font-bold transition-colors sm:text-sm 2xl:px-4 2xl:py-2.5 ${preset === key
                ? "bg-primary text-white shadow-sm" : "text-muted hover:bg-ivory hover:text-primary"}`}>
              {label}
            </button>
          ))}
          {preset === "custom" && (
            <span className="flex flex-wrap items-center gap-2 p-1">
              <input type="date" aria-label="From date" className={input} value={custom.from}
                onChange={(e) => setCustom({ ...custom, from: e.target.value })} />
              <span className="text-sm text-muted">to</span>
              <input type="date" aria-label="To date" className={input} value={custom.to}
                onChange={(e) => setCustom({ ...custom, to: e.target.value })} />
            </span>
          )}
        </div>
      </div>

      <div className="mt-5">
        {summary.isLoading ? <Skeleton /> : summary.isError ? (
          <div className={`${card} py-10 text-center`}>
            <p className="font-bold text-red-700">
              {summary.error instanceof Error ? summary.error.message : "Could not load dashboard."}
            </p>
            <button className={`${btnGhost} mt-4`} onClick={() => summary.refetch()}>Retry</button>
          </div>
        ) : s && (
          <>
            {isEmpty && (
              <section className={`${card} mb-4 py-10 text-center`}>
                <FileText className="mx-auto text-secondary" size={36} />
                <h2 className="mt-3 text-lg font-extrabold text-primary">No records yet</h2>
                <p className="mx-auto mt-1 max-w-md text-sm text-muted">
                  HisabAI never shows invented figures. Add your first customer and
                  invoice, and this dashboard will calculate from your real records.
                </p>
                <div className="mt-5 flex justify-center">{quickActions}</div>
              </section>
            )}

            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:gap-6">
              {kpis.map((kpi) => (
                <article key={kpi.label} className={metricCard}>
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-xs font-bold uppercase tracking-wider text-muted 2xl:text-sm">{kpi.label}</p>
                      <p className={`tnum mt-3 text-[clamp(1.5rem,1.8vw,1.875rem)] font-extrabold tracking-tight 2xl:mt-4 ${kpi.danger ? "text-coral" : "text-primary"}`}>
                        {pkr(kpi.value, currency)}
                      </p>
                    </div>
                    <span className={`grid h-11 w-11 shrink-0 place-items-center rounded-2xl 2xl:h-12 2xl:w-12 ${kpi.tone}`}>
                      <kpi.icon size={20} className="2xl:h-[22px] 2xl:w-[22px]" />
                    </span>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-muted 2xl:text-sm">{kpi.note}</p>
                  <div aria-hidden="true" className={`absolute inset-x-5 bottom-0 h-px bg-gradient-to-r ${kpi.rule} via-accent/30 to-transparent`} />
                </article>
              ))}
            </section>

            <section className="mt-4 grid gap-4 xl:grid-cols-2 2xl:mt-6 2xl:gap-6">
              <article className={card}>
                <h2 className="font-extrabold text-primary">Collection trend</h2>
                <p className="text-xs text-muted">Invoiced vs collected, last 6 months ({currency})</p>
                <div className="mt-3 h-64 2xl:mt-5 2xl:h-80">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#00000014" />
                      <XAxis dataKey="month" tick={{ fontSize: 12 }} />
                      <YAxis tickFormatter={shortMoney} tick={{ fontSize: 12 }} width={44} />
                      <Tooltip formatter={(v) => pkr(Number(v), currency)} />
                      <Legend />
                      <Bar dataKey="Invoiced" fill="#123B35" radius={[6, 6, 0, 0]} />
                      <Bar dataKey="Collected" fill="#0F806B" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </article>
              <article className={card}>
                <h2 className="font-extrabold text-primary">Income vs expenses</h2>
                <p className="text-xs text-muted">Cash collected vs recorded expenses ({currency})</p>
                <div className="mt-3 h-64 2xl:mt-5 2xl:h-80">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#00000014" />
                      <XAxis dataKey="month" tick={{ fontSize: 12 }} />
                      <YAxis tickFormatter={shortMoney} tick={{ fontSize: 12 }} width={44} />
                      <Tooltip formatter={(v) => pkr(Number(v), currency)} />
                      <Legend />
                      <Line type="monotone" dataKey="Collected" stroke="#0F806B" strokeWidth={2.5} />
                      <Line type="monotone" dataKey="Expenses" stroke="#B87919" strokeWidth={2.5} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </article>
            </section>

            <section className="mt-4 grid gap-4 xl:grid-cols-2">
              <article className={`${card} overflow-x-auto`}>
                <h2 className="font-extrabold text-primary">Customer-wise outstanding</h2>
                {(customers.data?.items.length ?? 0) === 0 ? (
                  <p className="mt-3 text-sm text-muted">No customers yet.</p>
                ) : (
                  <table className="mt-3 w-full min-w-[420px] text-sm">
                    <thead><tr className="text-left text-xs uppercase tracking-wider text-muted">
                      <th className="py-2">Customer</th><th>Billed</th><th>Collected</th>
                      <th>Outstanding</th><th>Overdue</th></tr></thead>
                    <tbody>
                      {customers.data!.items.slice(0, 8).map((c) => (
                        <tr key={c.customer_id} className="border-t border-black/5">
                          <td className="py-2.5 font-semibold">
                            <Link className="text-secondary hover:underline"
                              to={`/app/customers/${c.customer_id}`}>{c.customer_name}</Link>
                          </td>
                          <td className="tnum">{pkr(c.total_billed, currency)}</td>
                          <td className="tnum">{pkr(c.total_collected, currency)}</td>
                          <td className="tnum font-bold text-primary">{pkr(c.outstanding_balance, currency)}</td>
                          <td className={`tnum ${num(c.overdue_amount) > 0 ? "font-bold text-red-700" : ""}`}>
                            {pkr(c.overdue_amount, currency)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </article>

              <article className={`${card} overflow-x-auto`}>
                <h2 className="flex items-center gap-2 font-extrabold text-primary">
                  <AlertTriangle size={18} className="text-highlight" /> Overdue invoices
                </h2>
                {(overdue.data?.items.length ?? 0) === 0 ? (
                  <p className="mt-3 text-sm text-muted">Nothing overdue. </p>
                ) : (
                  <table className="mt-3 w-full min-w-[420px] text-sm">
                    <thead><tr className="text-left text-xs uppercase tracking-wider text-muted">
                      <th className="py-2">Invoice</th><th>Customer</th><th>Due</th>
                      <th>Days</th><th>Outstanding</th></tr></thead>
                    <tbody>
                      {overdue.data!.items.slice(0, 8).map((o) => (
                        <tr key={o.invoice_id} className="border-t border-black/5">
                          <td className="py-2.5 font-semibold">
                            <Link className="text-secondary hover:underline"
                              to={`/app/invoices/${o.invoice_id}`}>{o.invoice_number}</Link>
                          </td>
                          <td>{o.customer_name}</td><td>{o.due_date}</td>
                          <td className="tnum font-bold text-red-700">{o.days_overdue}</td>
                          <td className="tnum font-bold">{pkr(o.outstanding_amount, currency)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
                {overdue.data && num(overdue.data.total_outstanding) > 0 && (
                  <p className="mt-3 text-sm font-bold text-red-700">
                    Total overdue: {pkr(overdue.data.total_outstanding, currency)}
                  </p>
                )}
              </article>
            </section>

            <section id="cash-flow" className={`${card} mt-4`}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="font-extrabold text-primary">Cash-flow projection</h2>
                  <p className="text-xs text-muted">
                    {cashflow.data
                      ? `${cashflow.data.label} · ${cashflow.data.date_from} to ${cashflow.data.date_to}`
                      : "Projected net movement (estimate)"}
                  </p>
                </div>
                <div className="flex gap-2" role="group" aria-label="Projection days">
                  {([7, 30] as const).map((d) => (
                    <button key={d} onClick={() => setDays(d)}
                      className={`rounded-full px-3.5 py-2 text-sm font-bold ${days === d
                        ? "bg-primary text-white" : "bg-ivory text-primary ring-1 ring-black/10"}`}>
                      {d} days
                    </button>
                  ))}
                </div>
              </div>
              {cashflow.isLoading ? (
                <div className="grid place-items-center py-10">
                  <Loader2 className="animate-spin text-secondary" size={26} /></div>
              ) : cashflow.isError ? (
                <p className="mt-4 text-sm font-semibold text-red-700">
                  Could not load projection.{" "}
                  <button className="underline" onClick={() => cashflow.refetch()}>Retry</button>
                </p>
              ) : cashflow.data && (
                <>
                  <div className="mt-4 grid gap-4 sm:grid-cols-3">
                    <div className="rounded-2xl bg-ivory p-4">
                      <p className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-muted">
                        <ArrowDownCircle size={14} className="text-secondary" /> Expected inflows</p>
                      <p className="tnum mt-2 text-xl font-extrabold text-primary">
                        {pkr(cashflow.data.expected_inflows_total, currency)}</p>
                    </div>
                    <div className="rounded-2xl bg-ivory p-4">
                      <p className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-muted">
                        <ArrowUpCircle size={14} className="text-highlight" /> Expected outflows</p>
                      <p className="tnum mt-2 text-xl font-extrabold text-primary">
                        {pkr(cashflow.data.expected_outflows_total, currency)}</p>
                    </div>
                    <div className="rounded-2xl bg-accent/25 p-4">
                      <p className="text-xs font-bold uppercase tracking-wider text-muted">
                        Projected net movement (estimate)</p>
                      <p className="tnum mt-2 text-xl font-extrabold text-primary">
                        {pkr(cashflow.data.projected_net_movement, currency)}</p>
                    </div>
                  </div>
                  <div className="mt-4 h-56">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={cashflow.data.buckets.map((b) => ({
                        period: b.date_from.slice(5),
                        Inflows: num(b.expected_inflows),
                        Outflows: num(b.expected_outflows),
                      }))}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#00000014" />
                        <XAxis dataKey="period" tick={{ fontSize: 12 }} />
                        <YAxis tickFormatter={shortMoney} tick={{ fontSize: 12 }} width={44} />
                        <Tooltip formatter={(v) => pkr(Number(v), currency)} />
                        <Legend />
                        <Bar dataKey="Inflows" fill="#0F806B" radius={[6, 6, 0, 0]} />
                        <Bar dataKey="Outflows" fill="#B87919" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="mt-4 grid gap-4 lg:grid-cols-2">
                    <div>
                      <h3 className="text-sm font-extrabold text-primary">Expected incoming payments</h3>
                      {cashflow.data.expected_inflows.length === 0 ? (
                        <p className="mt-2 text-sm text-muted">No outstanding invoices due in this window.</p>
                      ) : (
                        <ul className="mt-2 space-y-2 text-sm">
                          {cashflow.data.expected_inflows.slice(0, 8).map((i) => (
                            <li key={i.invoice_id} className="flex flex-wrap justify-between gap-2 border-b border-black/5 pb-2">
                              <span>
                                <Link className="font-semibold text-secondary hover:underline"
                                  to={`/app/invoices/${i.invoice_id}`}>{i.invoice_number}</Link>
                                {" · "}{i.customer_name} · due {i.due_date}
                                {i.is_overdue && <span className="ml-1 font-bold text-red-700">overdue</span>}
                              </span>
                              <span className="tnum font-bold">{pkr(i.outstanding_amount, currency)}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    <div>
                      <h3 className="text-sm font-extrabold text-primary">Assumptions</h3>
                      <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-muted">
                        {cashflow.data.assumptions.map((a) => <li key={a}>{a}</li>)}
                      </ul>
                    </div>
                  </div>
                </>
              )}
            </section>

            <section className={`${card} mt-4`}>
              <h2 className="font-extrabold text-primary">Recent activity</h2>
              {(recent.data?.items.length ?? 0) === 0 ? (
                <p className="mt-3 text-sm text-muted">No activity yet.</p>
              ) : (
                <ul className="mt-3 divide-y divide-black/5 text-sm">
                  {recent.data!.items.map((r) => (
                    <li key={`${r.type}-${r.id}`} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                      <span>
                        {r.invoice_id ? (
                          <Link className="font-semibold text-secondary hover:underline"
                            to={`/app/invoices/${r.invoice_id}`}>{r.title}</Link>
                        ) : <span className="font-semibold text-primary">{r.title}</span>}
                        {r.subtitle && <span className="text-muted"> · {r.subtitle}</span>}
                        <span className="block text-xs text-muted">
                          {r.date} · {STATUS_LABEL[r.status] ?? r.status}</span>
                      </span>
                      <span className={`tnum font-bold ${r.type === "expense" ? "text-highlight" : "text-primary"}`}>
                        {r.type === "expense" ? "−" : ""}{pkr(r.amount, currency)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </>
        )}
      </div>
    </div>
  );
}
