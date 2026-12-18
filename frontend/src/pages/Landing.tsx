import { Link } from "react-router-dom";
import {
  ArrowRight, Building2, FileScan, HandCoins, Languages,
  ShieldCheck, Sparkles, TrendingUp, Users,
} from "lucide-react";
import Logo from "../components/Logo";

const features = [
  { icon: FileScan, title: "Invoice intelligence",
    text: "Upload a PDF or photo invoice, review the extracted fields, and save a verified record — never an unverified guess." },
  { icon: HandCoins, title: "Payments & overdue, clear",
    text: "Full and partial payments allocated to invoices, so every customer's outstanding and overdue balance is exact." },
  { icon: Sparkles, title: "Agentic finance assistant",
    text: "Ask who owes what. The agent answers from your real records with deterministic calculations — and prepares reminders for your approval." },
  { icon: Building2, title: "Multi-business workspaces",
    text: "Own one business and work in another. Each workspace has its own records, roles and permissions." },
  { icon: Languages, title: "English, Urdu, Roman Urdu",
    text: "Ask questions and send payment reminders in the language your customers actually read." },
  { icon: TrendingUp, title: "Cash-flow visibility",
    text: "Collected, outstanding, overdue and expected — separated honestly, with forecasts labelled as estimates." },
];

export default function Landing() {
  return (
    <div className="min-h-screen bg-ivory">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-4 py-5 sm:px-6">
        <Logo />
        <nav className="flex items-center gap-2 sm:gap-3">
          <Link to="/login" className="rounded-full px-4 py-2 text-sm font-semibold text-primary hover:bg-white">Log in</Link>
          <Link to="/register" className="rounded-full bg-primary px-4 py-2 text-sm font-semibold text-white hover:bg-secondary">Get started</Link>
        </nav>
      </header>

      <main className="mx-auto max-w-6xl px-4 sm:px-6">
        <section className="py-14 text-center sm:py-20">
          <p className="mx-auto mb-5 inline-flex items-center gap-2 rounded-full bg-white px-4 py-1.5 text-xs font-bold uppercase tracking-wider text-secondary shadow-sm">
            <ShieldCheck size={14} /> Human-approved AI · Built for Pakistani SMEs
          </p>
          <h1 className="mx-auto max-w-3xl text-4xl font-extrabold leading-tight text-primary sm:text-5xl">
            Turning Business Records into Financial Intelligence
          </h1>
          <p className="mx-auto mt-5 max-w-2xl text-base text-muted sm:text-lg">
            HisabAI turns invoices and payment records into verified customer balances,
            overdue tracking and owner-approved actions — for wholesalers, distributors,
            retailers and service businesses.
          </p>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <Link to="/login" className="inline-flex items-center gap-2 rounded-full bg-secondary px-6 py-3 font-semibold text-white shadow-sm hover:bg-primary">
              Open HisabAI <ArrowRight size={18} />
            </Link>
            <Link to="/app" className="inline-flex items-center gap-2 rounded-full bg-white px-6 py-3 font-semibold text-primary shadow-sm ring-1 ring-black/5 hover:ring-secondary">
              <Users size={18} /> Go to dashboard
            </Link>
          </div>
          <p className="tnum mt-6 text-sm text-muted">PKR · Asia/Karachi · English / اردو / Roman Urdu</p>
        </section>

        <section className="grid gap-4 pb-16 sm:grid-cols-2 lg:grid-cols-3">
          {features.map((f) => (
            <article key={f.title} className="rounded-3xl bg-card p-6 shadow-sm ring-1 ring-black/5">
              <span className="mb-4 grid h-11 w-11 place-items-center rounded-2xl bg-primary text-accent">
                <f.icon size={20} />
              </span>
              <h2 className="font-bold text-primary">{f.title}</h2>
              <p className="mt-2 text-sm leading-relaxed text-muted">{f.text}</p>
            </article>
          ))}
        </section>
      </main>

      <footer className="bg-primary py-8 text-center text-sm text-white/80">
        <p className="font-semibold text-white">HisabAI</p>
        <p className="mt-1">Turning Business Records into Financial Intelligence.</p>
      </footer>
    </div>
  );
}
