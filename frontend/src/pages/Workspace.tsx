import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ArrowRight, Building2, Loader2, LogOut, Plus } from "lucide-react";
import Logo from "../components/Logo";
import { ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";

const inputCls = "mt-1.5 w-full rounded-xl border border-black/10 px-3.5 py-2.5 font-normal outline-none focus:border-secondary focus:ring-2 focus:ring-accent/50";

export function SelectWorkspacePage() {
  const { user, memberships, selectWorkspace, logout } = useAuth();
  const navigate = useNavigate();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const choose = async (id: string) => {
    setBusyId(id); setError("");
    try { await selectWorkspace(id); navigate("/app"); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Could not open this workspace."); setBusyId(null); }
  };
  return (
    <div className="min-h-screen bg-ivory px-4 py-10">
      <div className="mx-auto w-full max-w-3xl">
        <div className="flex items-center justify-between">
          <Logo />
          <button onClick={async () => { await logout(); navigate("/login"); }}
            className="flex items-center gap-2 rounded-full bg-card px-4 py-2 text-sm font-semibold text-primary ring-1 ring-black/5 hover:bg-white">
            <LogOut size={16} /> Log out
          </button>
        </div>
        <h1 className="mt-10 text-3xl font-extrabold text-primary">
          Welcome{user ? `, ${user.full_name.split(" ")[0]}` : ""}
        </h1>
        <p className="mt-2 text-muted">Choose a workspace to continue. You can switch anytime from the header.</p>
        {error && <p role="alert" className="mt-4 rounded-xl bg-red-50 px-3.5 py-2.5 text-sm font-medium text-red-700">{error}</p>}
        <div className="mt-8 grid gap-4 sm:grid-cols-2">
          {memberships.map((m) => (
            <button key={m.membership_id} onClick={() => choose(m.business.id)} disabled={busyId !== null}
              className="group rounded-3xl bg-card p-6 text-left shadow-sm ring-1 ring-black/5 transition hover:ring-2 hover:ring-secondary disabled:opacity-60">
              <span className="grid h-12 w-12 place-items-center rounded-2xl bg-primary text-accent">
                <Building2 size={22} />
              </span>
              <span className="mt-4 block text-lg font-extrabold text-primary">{m.business.name}</span>
              <span className="mt-1 block text-sm capitalize text-muted">
                {m.business.business_type} · {m.business.currency_code}
              </span>
              <span className="mt-3 inline-block rounded-full bg-accent/40 px-3 py-1 text-xs font-bold capitalize text-primary">
                {m.role}
              </span>
              <span className="mt-4 flex items-center gap-1 text-sm font-bold text-secondary">
                {busyId === m.business.id
                  ? <><Loader2 size={16} className="animate-spin" /> Opening…</>
                  : <>Open workspace <ArrowRight size={16} className="transition group-hover:translate-x-0.5" /></>}
              </span>
            </button>
          ))}
          <Link to="/onboarding/create-business"
            className="grid place-items-center rounded-3xl border-2 border-dashed border-secondary/40 p-6 text-center transition hover:border-secondary hover:bg-card">
            <span>
              <Plus className="mx-auto text-secondary" size={28} />
              <span className="mt-2 block font-extrabold text-primary">Create new business</span>
              <span className="mt-1 block text-sm text-muted">Add another workspace to your account</span>
            </span>
          </Link>
        </div>
      </div>
    </div>
  );
}

const createSchema = z.object({
  name: z.string().min(2, "Enter your business name"),
  business_type: z.string().min(1),
  email: z.string().email("Enter a valid email").optional().or(z.literal("")),
  phone: z.string().optional(),
  currency_code: z.string().length(3),
  timezone: z.string().min(1),
});

export function CreateBusinessPage() {
  const { createBusiness, memberships } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState("");
  const { register, handleSubmit, formState: { errors, isSubmitting } } =
    useForm<z.infer<typeof createSchema>>({
      resolver: zodResolver(createSchema),
      defaultValues: { business_type: "wholesaler", currency_code: "PKR", timezone: "Asia/Karachi" },
    });
  const onSubmit = async (v: z.infer<typeof createSchema>) => {
    setError("");
    try {
      await createBusiness({
        name: v.name, business_type: v.business_type,
        ...(v.email ? { email: v.email } : {}),
        ...(v.phone ? { phone: v.phone } : {}),
        currency_code: v.currency_code, timezone: v.timezone,
      });
      navigate("/app");
    } catch (e) { setError(e instanceof ApiError ? e.message : "Cannot reach the server."); }
  };
  return (
    <div className="grid min-h-screen place-items-center bg-ivory px-4 py-10">
      <div className="w-full max-w-lg rounded-3xl bg-card p-6 shadow-sm ring-1 ring-black/5 sm:p-8">
        <Logo />
        <h1 className="mt-6 text-2xl font-extrabold text-primary">
          {memberships.length === 0 ? "Create your business" : "Create a new business"}
        </h1>
        <p className="mt-1 text-sm text-muted">
          This becomes your workspace. You will be its owner, and you can invite your team later.
        </p>
        <form className="mt-6 space-y-4" noValidate onSubmit={handleSubmit(onSubmit)}>
          {error && <p role="alert" className="rounded-xl bg-red-50 px-3.5 py-2.5 text-sm font-medium text-red-700">{error}</p>}
          <label className="block text-sm font-semibold text-primary">Business name
            <input {...register("name")} placeholder="e.g. Ali Traders" className={inputCls} />
            {errors.name && <span className="mt-1 block text-xs font-medium text-red-600">{errors.name.message}</span>}
          </label>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block text-sm font-semibold text-primary">Business type
              <select {...register("business_type")} className={inputCls}>
                <option value="wholesaler">Wholesaler</option>
                <option value="distributor">Distributor</option>
                <option value="retailer">Retailer</option>
                <option value="manufacturer">Manufacturer</option>
                <option value="services">Services</option>
                <option value="other">Other</option>
              </select>
            </label>
            <label className="block text-sm font-semibold text-primary">Currency
              <select {...register("currency_code")} className={inputCls}>
                <option value="PKR">PKR — Pakistani Rupee</option>
                <option value="USD">USD — US Dollar</option>
                <option value="AED">AED — UAE Dirham</option>
                <option value="GBP">GBP — British Pound</option>
              </select>
            </label>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block text-sm font-semibold text-primary">Business email (optional)
              <input {...register("email")} type="email" placeholder="accounts@business.pk" className={inputCls} />
              {errors.email && <span className="mt-1 block text-xs font-medium text-red-600">{errors.email.message}</span>}
            </label>
            <label className="block text-sm font-semibold text-primary">Phone (optional)
              <input {...register("phone")} placeholder="03XX-XXXXXXX" className={inputCls} />
            </label>
          </div>
          <label className="block text-sm font-semibold text-primary">Timezone
            <select {...register("timezone")} className={inputCls}>
              <option value="Asia/Karachi">Asia/Karachi (Pakistan)</option>
              <option value="Asia/Dubai">Asia/Dubai</option>
              <option value="Europe/London">Europe/London</option>
              <option value="UTC">UTC</option>
            </select>
          </label>
          <button type="submit" disabled={isSubmitting}
            className="flex w-full items-center justify-center gap-2 rounded-full bg-secondary py-3 font-semibold text-white transition hover:bg-primary disabled:opacity-60">
            {isSubmitting && <Loader2 size={18} className="animate-spin" />} Create workspace
          </button>
          {memberships.length > 0 && (
            <Link to="/select-workspace" className="block text-center text-sm font-semibold text-secondary hover:text-primary">
              Back to workspace selection
            </Link>
          )}
        </form>
      </div>
    </div>
  );
}
