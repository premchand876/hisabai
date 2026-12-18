import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import {
  BarChart3, Bell, Building2, CheckCircle2, ChevronDown, CircleHelp,
  BellRing, FileScan, FileText, HandCoins, LayoutDashboard, Menu, Receipt,
  LogOut, Plus, Search, Settings, Sparkles, TrendingUp, Users, X,
} from "lucide-react";
import Logo from "../components/Logo";
import { pkr, type Customer, type Invoice, type OverdueRow, type Page } from "../lib/finance";

const navGroups: { label: string; items: { icon: typeof LayoutDashboard; label: string; to: string }[] }[] = [
  { label: "Overview", items: [
    { icon: LayoutDashboard, label: "Dashboard", to: "/app" },
  ] },
  { label: "Business", items: [
    { icon: Users, label: "Customers", to: "/app/customers" },
    { icon: FileText, label: "Invoices", to: "/app/invoices" },
    { icon: FileScan, label: "Documents", to: "/app/documents" },
    { icon: HandCoins, label: "Payments", to: "/app/payments" },
    { icon: Receipt, label: "Expenses", to: "/app/expenses" },
  ] },
  { label: "Insights", items: [
    { icon: TrendingUp, label: "Cash Flow", to: "/app/cash-flow" },
    { icon: Sparkles, label: "AI Finance Assistant", to: "/app/ai-assistant" },
    { icon: BarChart3, label: "Reports", to: "/app/reports" },
  ] },
  { label: "Workflow", items: [
    { icon: CheckCircle2, label: "Approvals", to: "/app/approvals" },
    { icon: BellRing, label: "Reminders", to: "/app/reminders" },
  ] },
  { label: "Workspace", items: [
    { icon: Settings, label: "Settings", to: "/app/settings" },
  ] },
];


/** App shell with real workspace switcher; dashboard lives in Dashboard.tsx. */
export default function AppShell() {
  const [open, setOpen] = useState(false);
  const [switcher, setSwitcher] = useState(false);
  const [switching, setSwitching] = useState(false);
  const { user, memberships, activeMembership, activeBusinessId, selectWorkspace, logout } = useAuth();
  const pendingApprovals = useQuery({
    queryKey: ["approvals-pending-count", activeBusinessId ?? ""],
    queryFn: () => api<{ total: number }>("/approvals?status=pending&limit=1"),
    enabled: !!activeBusinessId,
    refetchInterval: 30000,
  });
  const navigate = useNavigate();
  const [panel, setPanel] = useState<null | "search" | "bell" | "help" | "avatar">(null);
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const headerRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 250);
    return () => clearTimeout(t);
  }, [query]);
  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (headerRef.current && !headerRef.current.contains(e.target as Node)) { setPanel(null); setSwitcher(false); }
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { setPanel(null); setSwitcher(false); } };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, []);
  const searchCustomers = useQuery({
    queryKey: ["header-search-customers", activeBusinessId ?? "", debounced],
    queryFn: () => api<Page<Customer>>(`/customers?limit=5&search=${encodeURIComponent(debounced)}`),
    enabled: !!activeBusinessId && debounced.length >= 2,
  });
  const searchInvoices = useQuery({
    queryKey: ["header-search-invoices", activeBusinessId ?? "", debounced],
    queryFn: () => api<Page<Invoice>>(`/invoices?limit=5&search=${encodeURIComponent(debounced)}`),
    enabled: !!activeBusinessId && debounced.length >= 2,
  });
  const overdue = useQuery({
    queryKey: ["finance-overdue", activeBusinessId ?? ""],
    queryFn: () => api<{ items: OverdueRow[]; total_outstanding: string }>("/finance/overdue"),
    enabled: !!activeBusinessId,
    refetchInterval: 60000,
  });
  const go = (to: string) => { setPanel(null); setQuery(""); navigate(to); };
  const toggle = (name: typeof panel) => { setSwitcher(false); setPanel(panel === name ? null : name); };
  const pendingCount = pendingApprovals.data?.total ?? 0;
  const overdueItems = overdue.data?.items ?? [];
  const badge = pendingCount + overdueItems.length;
  const searchLoading = searchCustomers.isFetching || searchInvoices.isFetching;
  const noResults = debounced.length >= 2 && !searchLoading
    && (searchCustomers.data?.items.length ?? 0) === 0
    && (searchInvoices.data?.items.length ?? 0) === 0;

  const biz = activeMembership?.business;
  const switchTo = async (id: string) => {
    setSwitching(true);
    try { await selectWorkspace(id); setSwitcher(false); }
    finally { setSwitching(false); }
  };
  const sidebar = (
    <nav className="flex h-full flex-col gap-3 overflow-y-auto p-4">
      <div className="px-2 pb-4 pt-1"><Logo dark /></div>
      {navGroups.map((group) => (
        <section key={group.label}>
          <p className="px-3 pb-1.5 pt-1 text-[10px] font-extrabold uppercase tracking-[0.18em] text-white/40">
            {group.label}
          </p>
          <div className="space-y-1">
            {group.items.map((item) => (
              <NavLink key={item.label} to={item.to} end={item.to === "/app"}
                onClick={() => setOpen(false)}
                className={({ isActive }) => `group flex items-center gap-3 rounded-2xl px-3 py-2 text-sm font-semibold transition-colors ${
                  isActive ? "bg-white/10 text-white ring-1 ring-white/10" : "text-white/65 hover:bg-white/5 hover:text-white"
                }`}>
                {({ isActive }) => (
                  <>
                    <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-xl transition-colors ${
                      isActive ? "bg-accent text-primary" : "bg-white/5 text-white/65 group-hover:bg-white/10 group-hover:text-white"
                    }`}>
                      <item.icon size={16} />
                    </span>
                    <span className="min-w-0 flex-1 truncate">{item.label}</span>
                    {item.label === "Approvals" && (pendingApprovals.data?.total ?? 0) > 0 && (
                      <span className="grid h-5 min-w-5 place-items-center rounded-full bg-highlight px-1 text-[11px] font-extrabold text-primary">
                        {pendingApprovals.data!.total}
                      </span>
                    )}
                  </>
                )}
              </NavLink>
            ))}
          </div>
        </section>
      ))}
      <div className="mt-auto rounded-2xl border border-white/10 bg-white/5 p-3.5">
        <p className="flex items-center gap-2 text-xs font-bold text-white">
          <Sparkles size={15} className="text-accent" /> You stay in control
        </p>
        <p className="mt-1.5 text-xs leading-relaxed text-white/55">
          AI proposes. You approve.
        </p>
      </div>
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-ivory">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 bg-gradient-to-b from-primary via-[#174b43] to-[#0d302d] lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 bg-gradient-to-b from-primary via-[#174b43] to-[#0d302d]">{sidebar}</aside>
        </div>
      )}

      <div className="min-w-0 flex-1">
        <header ref={headerRef} className="sticky top-0 z-30 flex items-center gap-2 border-b border-primary/5 bg-white/90 px-4 py-3 shadow-[0_4px_20px_rgba(21,61,53,0.04)] backdrop-blur-xl sm:gap-3 sm:px-6">
          <button className="rounded-lg p-2 text-primary lg:hidden" aria-label="Open menu" onClick={() => setOpen(true)}>
            {open ? <X size={20} /> : <Menu size={20} />}
          </button>
          <div className="relative min-w-0">
            <button type="button" onClick={() => { setPanel(null); setSwitcher(!switcher); }}
              aria-label={biz?.name ? `Current workspace: ${biz.name}` : "Select workspace"} aria-haspopup="menu"
              className="flex max-w-full items-center gap-2 rounded-full bg-ivory px-3.5 py-2 text-sm font-bold text-primary ring-1 ring-black/5">
              <Building2 size={16} className="shrink-0 text-secondary" />
              <span className="hidden max-w-40 truncate sm:inline">{biz?.name ?? "Select workspace"}</span>
              {activeMembership && <span className="hidden shrink-0 rounded-full bg-accent/40 px-2 py-0.5 text-[11px] font-bold capitalize sm:inline">{activeMembership.role}</span>}
              <ChevronDown size={16} className="shrink-0 text-muted" />
            </button>
            {switcher && (
              <div role="menu" className="absolute left-0 top-full z-40 mt-2 w-72 max-w-[85vw] rounded-2xl bg-card p-2 shadow-lg ring-1 ring-black/10">
                <p className="px-3 pb-1 pt-2 text-xs font-bold uppercase tracking-wider text-muted">Switch workspace</p>
                {memberships.map((m) => (
                  <button key={m.membership_id} role="menuitem" disabled={switching}
                    onClick={() => switchTo(m.business.id)}
                    className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm hover:bg-ivory disabled:opacity-60 ${m.business.id === biz?.id ? "bg-accent/25 font-bold text-primary" : "text-ink"}`}>
                    <Building2 size={16} className="shrink-0 text-secondary" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-semibold">{m.business.name}</span>
                      <span className="block text-xs capitalize text-muted">{m.role} · {m.business.currency_code}</span>
                    </span>
                  </button>
                ))}
                <Link to="/onboarding/create-business" role="menuitem"
                  className="mt-1 flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold text-secondary hover:bg-ivory">
                  <Plus size={16} /> Create new business
                </Link>
              </div>
            )}
          </div>
          <div className="relative ml-auto flex items-center gap-1 sm:gap-2">
            <div className="relative">
              <label className="hidden items-center gap-2 rounded-full bg-ivory px-3.5 py-2 text-sm text-muted ring-1 ring-black/5 focus-within:ring-secondary md:flex">
                <Search size={16} className="shrink-0" />
                <input value={query} aria-label="Search customers and invoices"
                  onChange={(e) => { setQuery(e.target.value); setPanel("search"); }}
                  onFocus={() => setPanel("search")}
                  placeholder="Search"
                  className="w-32 bg-transparent text-ink outline-none placeholder:text-muted focus:w-48" />
              </label>
              <button type="button" aria-label="Search" aria-haspopup="dialog" aria-expanded={panel === "search"}
                onClick={() => toggle("search")}
                className="rounded-full p-2 text-muted hover:bg-ivory hover:text-primary md:hidden">
                <Search size={19} />
              </button>
              {panel === "search" && (
                <div role="dialog" aria-label="Search results"
                  className="absolute right-0 top-full z-40 mt-2 w-80 max-w-[85vw] rounded-2xl bg-card p-2 shadow-lg ring-1 ring-black/10">
                  <label className="mb-1 flex items-center gap-2 rounded-xl bg-ivory px-3 py-2 text-sm text-muted md:hidden">
                    <Search size={16} className="shrink-0" />
                    <input autoFocus value={query} aria-label="Search customers and invoices"
                      onChange={(e) => setQuery(e.target.value)} placeholder="Search customers, invoices"
                      className="w-full bg-transparent text-ink outline-none placeholder:text-muted" />
                  </label>
                  {debounced.length < 2 ? (
                    <p className="px-3 py-3 text-sm text-muted">Type at least 2 characters to search customers and invoices.</p>
                  ) : searchLoading ? (
                    <p className="px-3 py-3 text-sm text-muted">Searching…</p>
                  ) : noResults ? (
                    <p className="px-3 py-3 text-sm text-muted">No results for “{debounced}”.</p>
                  ) : (
                    <>
                      {(searchCustomers.data?.items.length ?? 0) > 0 && (
                        <>
                          <p className="px-3 pb-1 pt-2 text-xs font-bold uppercase tracking-wider text-muted">Customers</p>
                          {searchCustomers.data!.items.map((c) => (
                            <button key={c.id} onClick={() => go(`/app/customers/${c.id}`)}
                              className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm hover:bg-ivory">
                              <Users size={16} className="shrink-0 text-secondary" />
                              <span className="min-w-0 flex-1">
                                <span className="block truncate font-semibold text-ink">{c.name}</span>
                                {c.phone && <span className="block truncate text-xs text-muted">{c.phone}</span>}
                              </span>
                            </button>
                          ))}
                        </>
                      )}
                      {(searchInvoices.data?.items.length ?? 0) > 0 && (
                        <>
                          <p className="px-3 pb-1 pt-2 text-xs font-bold uppercase tracking-wider text-muted">Invoices</p>
                          {searchInvoices.data!.items.map((i) => (
                            <button key={i.id} onClick={() => go(`/app/invoices/${i.id}`)}
                              className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm hover:bg-ivory">
                              <FileText size={16} className="shrink-0 text-secondary" />
                              <span className="min-w-0 flex-1">
                                <span className="block truncate font-semibold text-ink">{i.invoice_number} · {i.customer_name}</span>
                                <span className="tnum block text-xs text-muted">{pkr(i.outstanding_amount, i.currency_code)} outstanding · {i.payment_status.replace("_", " ")}</span>
                              </span>
                            </button>
                          ))}
                        </>
                      )}
                    </>
                  )}
                </div>
              )}
            </div>
            <div className="relative">
              <button type="button" aria-label="Notifications" aria-haspopup="dialog" aria-expanded={panel === "bell"}
                onClick={() => toggle("bell")}
                className="relative rounded-full p-2 text-muted hover:bg-ivory hover:text-primary">
                <Bell size={19} />
                {badge > 0 && (
                  <span className="absolute -right-0.5 -top-0.5 grid h-5 min-w-5 place-items-center rounded-full bg-highlight px-1 text-[11px] font-extrabold text-primary">
                    {badge}
                  </span>
                )}
              </button>
              {panel === "bell" && (
                <div role="dialog" aria-label="Notifications"
                  className="absolute right-0 top-full z-40 mt-2 w-80 max-w-[85vw] rounded-2xl bg-card p-2 shadow-lg ring-1 ring-black/10">
                  <p className="px-3 pb-1 pt-2 text-xs font-bold uppercase tracking-wider text-muted">Notifications</p>
                  {badge === 0 ? (
                    <p className="flex items-center gap-2 px-3 py-3 text-sm text-muted">
                      <CheckCircle2 size={16} className="text-secondary" /> All clear — no pending approvals or overdue invoices.
                    </p>
                  ) : (
                    <>
                      {pendingCount > 0 && (
                        <button onClick={() => go("/app/approvals")}
                          className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm hover:bg-ivory">
                          <CheckCircle2 size={16} className="shrink-0 text-secondary" />
                          <span className="min-w-0 flex-1">
                            <span className="block font-semibold text-ink">{pendingCount} pending approval{pendingCount === 1 ? "" : "s"}</span>
                            <span className="block text-xs text-muted">AI proposals waiting for your decision</span>
                          </span>
                        </button>
                      )}
                      {overdueItems.slice(0, 5).map((o) => (
                        <button key={o.invoice_id} onClick={() => go(`/app/invoices/${o.invoice_id}`)}
                          className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm hover:bg-ivory">
                          <BellRing size={16} className="shrink-0 text-red-700" />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate font-semibold text-ink">{o.invoice_number} · {o.customer_name}</span>
                            <span className="tnum block text-xs text-muted">{pkr(o.outstanding_amount, o.currency_code)} · {o.days_overdue} day{o.days_overdue === 1 ? "" : "s"} overdue</span>
                          </span>
                        </button>
                      ))}
                      {overdueItems.length > 5 && (
                        <button onClick={() => go("/app/invoices")}
                          className="w-full rounded-xl px-3 py-2.5 text-left text-sm font-semibold text-secondary hover:bg-ivory">
                          View all {overdueItems.length} overdue invoices
                        </button>
                      )}
                    </>
                  )}
                </div>
              )}
            </div>
            <div className="relative">
              <button type="button" aria-label="Help" aria-haspopup="dialog" aria-expanded={panel === "help"}
                onClick={() => toggle("help")}
                className="rounded-full p-2 text-muted hover:bg-ivory hover:text-primary">
                <CircleHelp size={19} />
              </button>
              {panel === "help" && (
                <div role="dialog" aria-label="Help"
                  className="absolute right-0 top-full z-40 mt-2 w-80 max-w-[85vw] rounded-2xl bg-card p-4 shadow-lg ring-1 ring-black/10">
                  <p className="text-sm font-bold text-primary">Quick guide</p>
                  <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-sm text-ink">
                    <li>Select your workspace from the business switcher.</li>
                    <li>Create an invoice from Invoices, or upload one in Documents and verify it.</li>
                    <li>Ask the AI Assistant about overdue payments or balances.</li>
                    <li>Review and approve AI proposals in Approvals — nothing sends without you.</li>
                  </ol>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button onClick={() => go("/app/ai-assistant")}
                      className="inline-flex items-center gap-1.5 rounded-full bg-secondary px-3.5 py-2 text-sm font-bold text-white hover:bg-primary">
                      <Sparkles size={15} /> AI Assistant
                    </button>
                    <button onClick={() => go("/app/approvals")}
                      className="inline-flex items-center gap-1.5 rounded-full bg-card px-3.5 py-2 text-sm font-bold text-primary ring-1 ring-black/10 hover:bg-ivory">
                      <CheckCircle2 size={15} /> Approvals
                    </button>
                  </div>
                </div>
              )}
            </div>
            <div className="relative">
              <button type="button" aria-label="Account menu" aria-haspopup="menu" aria-expanded={panel === "avatar"}
                onClick={() => toggle("avatar")} title={user?.email}
                className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-secondary text-sm font-bold text-white hover:bg-primary">
                {(user?.full_name ?? "U").charAt(0).toUpperCase()}
              </button>
              {panel === "avatar" && (
                <div role="menu" aria-label="Account"
                  className="absolute right-0 top-full z-40 mt-2 w-64 max-w-[85vw] rounded-2xl bg-card p-2 shadow-lg ring-1 ring-black/10">
                  <div className="px-3 pb-2 pt-2">
                    <p className="truncate text-sm font-bold text-ink">{user?.full_name}</p>
                    <p className="truncate text-xs text-muted">{user?.email}</p>
                    {activeMembership && <p className="mt-1 text-xs capitalize text-muted">{activeMembership.role} · {biz?.name}</p>}
                  </div>
                  <button role="menuitem" onClick={() => go("/app/settings")}
                    className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm font-semibold text-ink hover:bg-ivory">
                    <Settings size={16} className="text-secondary" /> Settings
                  </button>
                  <button role="menuitem" onClick={async () => { setPanel(null); await logout(); navigate("/login"); }}
                    className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm font-semibold text-ink hover:bg-ivory">
                    <LogOut size={16} className="text-secondary" /> Log out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:py-8 2xl:px-8 2xl:py-10">
          {user && !user.email_verified_at && (
            <p className="mb-4 rounded-2xl bg-highlight/20 px-4 py-3 text-sm font-medium text-primary">
              Your email is not verified yet. Check the verification link from registration.
            </p>
          )}
          <Outlet />
        </main>
      </div>
    </div>
  );
}
