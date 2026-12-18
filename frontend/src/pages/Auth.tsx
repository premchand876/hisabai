import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { CheckCircle2, Eye, EyeOff, Loader2 } from "lucide-react";
import Logo from "../components/Logo";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";

const inputCls = "mt-1.5 w-full rounded-xl border border-black/10 px-3.5 py-2.5 font-normal outline-none focus:border-secondary focus:ring-2 focus:ring-accent/50";
const btnCls = "flex w-full items-center justify-center gap-2 rounded-full bg-secondary py-3 font-semibold text-white transition hover:bg-primary disabled:opacity-60";

function Shell({ title, sub, children }: { title: string; sub: string; children: ReactNode }) {
  return (
    <div className="grid min-h-screen place-items-center bg-ivory px-4 py-10">
      <div className="w-full max-w-md rounded-3xl bg-card p-6 shadow-sm ring-1 ring-black/5 sm:p-8">
        <Logo />
        <h1 className="mt-6 text-2xl font-extrabold text-primary">{title}</h1>
        <p className="mt-1 text-sm text-muted">{sub}</p>
        {children}
      </div>
    </div>
  );
}

function ErrorBox({ msg }: { msg: string }) {
  return msg ? <p role="alert" className="rounded-xl bg-red-50 px-3.5 py-2.5 text-sm font-medium text-red-700">{msg}</p> : null;
}

function PasswordField({ label, error, ...props }: { label: string; error?: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  const [show, setShow] = useState(false);
  return (
    <label className="block text-sm font-semibold text-primary">{label}
      <span className="relative mt-1.5 block">
        <input {...props} type={show ? "text" : "password"} className={`${inputCls} mt-0 pr-11`} />
        <button type="button" aria-label={show ? "Hide password" : "Show password"}
          onClick={() => setShow(!show)} className="absolute right-3 top-1/2 -translate-y-1/2 text-muted hover:text-primary">
          {show ? <EyeOff size={18} /> : <Eye size={18} />}
        </button>
      </span>
      {error && <span className="mt-1 block text-xs font-medium text-red-600">{error}</span>}
    </label>
  );
}

function strength(pw: string): { label: string; pct: number } {
  let score = 0;
  if (pw.length >= 8) score++;
  if (pw.length >= 12) score++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) score++;
  if (/\d/.test(pw)) score++;
  if (/[^A-Za-z0-9]/.test(pw)) score++;
  return { label: ["Too weak", "Weak", "Okay", "Good", "Strong", "Excellent"][score], pct: score * 20 };
}

const loginSchema = z.object({
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(1, "Enter your password"),
});
const registerSchema = z.object({
  fullName: z.string().min(2, "Enter your full name"),
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(8, "At least 8 characters"),
});

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState("");
  const { register, handleSubmit, formState: { errors, isSubmitting } } =
    useForm<z.infer<typeof loginSchema>>({ resolver: zodResolver(loginSchema) });
  const onSubmit = async (v: z.infer<typeof loginSchema>) => {
    setError("");
    try { navigate(await login(v.email, v.password)); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Cannot reach the server. Is the backend running?"); }
  };
  return (
    <Shell title="Welcome back" sub="Log in to your HisabAI workspace.">
      <form className="mt-6 space-y-4" noValidate onSubmit={handleSubmit(onSubmit)}>
        <ErrorBox msg={error} />
        <label className="block text-sm font-semibold text-primary">Email
          <input {...register("email")} type="email" autoComplete="email" placeholder="you@business.pk" className={inputCls} />
          {errors.email && <span className="mt-1 block text-xs font-medium text-red-600">{errors.email.message}</span>}
        </label>
        <PasswordField label="Password" autoComplete="current-password" placeholder="••••••••"
          error={errors.password?.message} {...register("password")} />
        <div className="text-right">
          <Link to="/forgot-password" className="text-sm font-semibold text-secondary hover:text-primary">Forgot password?</Link>
        </div>
        <button type="submit" disabled={isSubmitting} className={btnCls}>
          {isSubmitting && <Loader2 size={18} className="animate-spin" />} Log in
        </button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">New to HisabAI?{" "}
        <Link to="/register" className="font-bold text-secondary hover:text-primary">Create an account</Link></p>
    </Shell>
  );
}

export function RegisterPage() {
  const { register: registerUser } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState("");
  const [devToken, setDevToken] = useState<string | null>(null);
  const [nextPath, setNextPath] = useState("");
  const { register, handleSubmit, watch, formState: { errors, isSubmitting } } =
    useForm<z.infer<typeof registerSchema>>({ resolver: zodResolver(registerSchema) });
  const pw = watch("password") ?? "";
  const s = strength(pw);
  const onSubmit = async (v: z.infer<typeof registerSchema>) => {
    setError("");
    try {
      const { path, devToken: dev } = await registerUser(v.fullName, v.email, v.password);
      if (dev) { setDevToken(dev); setNextPath(path); } else navigate(path);
    } catch (e) { setError(e instanceof ApiError ? e.message : "Cannot reach the server. Is the backend running?"); }
  };
  if (devToken) return (
    <Shell title="Account created" sub="One last step: verify your email.">
      <div className="mt-6 space-y-4">
        <p className="rounded-2xl bg-ivory p-4 text-sm leading-relaxed text-muted">
          <span className="font-bold text-primary">Development mode:</span> no real email
          provider is configured yet, so here is your verification link directly.
          In production this arrives by email.
        </p>
        <Link to={`/verify-email?token=${encodeURIComponent(devToken)}&next=${encodeURIComponent(nextPath)}`}
          className={btnCls}>Verify my email</Link>
        <button onClick={() => navigate(nextPath)} className="w-full text-sm font-semibold text-secondary hover:text-primary">
          Skip for now, continue to setup
        </button>
      </div>
    </Shell>
  );
  return (
    <Shell title="Create your account" sub="One account for all your businesses.">
      <form className="mt-6 space-y-4" noValidate onSubmit={handleSubmit(onSubmit)}>
        <ErrorBox msg={error} />
        <label className="block text-sm font-semibold text-primary">Full name
          <input {...register("fullName")} autoComplete="name" placeholder="Your name" className={inputCls} />
          {errors.fullName && <span className="mt-1 block text-xs font-medium text-red-600">{errors.fullName.message}</span>}
        </label>
        <label className="block text-sm font-semibold text-primary">Email
          <input {...register("email")} type="email" autoComplete="email" placeholder="you@business.pk" className={inputCls} />
          {errors.email && <span className="mt-1 block text-xs font-medium text-red-600">{errors.email.message}</span>}
        </label>
        <div>
          <PasswordField label="Password" autoComplete="new-password" placeholder="At least 8 characters"
            error={errors.password?.message} {...register("password")} />
          {pw && (
            <div className="mt-2">
              <div className="h-1.5 overflow-hidden rounded-full bg-black/10">
                <div className="h-full rounded-full bg-secondary transition-all" style={{ width: `${s.pct}%` }} />
              </div>
              <p className="mt-1 text-xs text-muted">{s.label} — mix letters, numbers and symbols for a stronger password.</p>
            </div>
          )}
        </div>
        <button type="submit" disabled={isSubmitting} className={btnCls}>
          {isSubmitting && <Loader2 size={18} className="animate-spin" />} Create account
        </button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">Already have an account?{" "}
        <Link to="/login" className="font-bold text-secondary hover:text-primary">Log in</Link></p>
    </Shell>
  );
}

export function VerifyEmailPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { routeAfterAuth, status } = useAuth();
  const [state, setState] = useState<"working" | "done" | "error">("working");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    const token = params.get("token") ?? "";
    if (!token) { setState("error"); setMsg("This verification link is missing its token."); return; }
    api("/auth/verify-email", { method: "POST", body: JSON.stringify({ token }) })
      .then(() => setState("done"))
      .catch((e) => { setState("error"); setMsg(e instanceof ApiError ? e.message : "Verification failed."); });
  }, [params]);
  const cont = async () => {
    const next = params.get("next");
    if (next) navigate(next);
    else if (status === "authenticated") navigate(await routeAfterAuth());
    else navigate("/login");
  };
  return (
    <Shell title="Email verification" sub="Confirming your email address.">
      <div className="mt-6 space-y-4 text-center">
        {state === "working" && <Loader2 className="mx-auto animate-spin text-secondary" size={32} />}
        {state === "done" && <><CheckCircle2 className="mx-auto text-secondary" size={40} />
          <p className="text-sm font-medium text-primary">Your email is verified.</p></>}
        {state === "error" && <ErrorBox msg={msg} />}
        {state !== "working" && <button onClick={cont} className={btnCls}>Continue</button>}
      </div>
    </Shell>
  );
}

export function ForgotPasswordPage() {
  const [error, setError] = useState("");
  const [sent, setSent] = useState("");
  const [devToken, setDevToken] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } =
    useForm<{ email: string }>({ resolver: zodResolver(z.object({ email: z.string().email("Enter a valid email address") })) });
  const onSubmit = async (v: { email: string }) => {
    setError("");
    try {
      const res = await api<{ message: string; dev_token: string | null }>(
        "/auth/forgot-password", { method: "POST", body: JSON.stringify(v) });
      setSent(res.message); setDevToken(res.dev_token);
    } catch (e) { setError(e instanceof ApiError ? e.message : "Cannot reach the server."); }
  };
  return (
    <Shell title="Forgot password" sub="We will send you a reset link.">
      {sent ? (
        <div className="mt-6 space-y-4">
          <p className="rounded-2xl bg-accent/30 p-4 text-sm font-medium text-primary">{sent}</p>
          {devToken && (
            <p className="rounded-2xl bg-ivory p-4 text-sm leading-relaxed text-muted">
              <span className="font-bold text-primary">Development mode:</span> no real email
              provider is configured, so use this reset link directly:{" "}
              <Link className="font-bold text-secondary" to={`/reset-password?token=${encodeURIComponent(devToken)}`}>
                Reset password</Link>
            </p>
          )}
          <Link to="/login" className={btnCls}>Back to log in</Link>
        </div>
      ) : (
        <form className="mt-6 space-y-4" noValidate onSubmit={handleSubmit(onSubmit)}>
          <ErrorBox msg={error} />
          <label className="block text-sm font-semibold text-primary">Email
            <input {...register("email")} type="email" autoComplete="email" placeholder="you@business.pk" className={inputCls} />
            {errors.email && <span className="mt-1 block text-xs font-medium text-red-600">{errors.email.message}</span>}
          </label>
          <button type="submit" disabled={isSubmitting} className={btnCls}>
            {isSubmitting && <Loader2 size={18} className="animate-spin" />} Send reset link
          </button>
        </form>
      )}
    </Shell>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const { register, handleSubmit, formState: { errors, isSubmitting } } =
    useForm<{ password: string }>({ resolver: zodResolver(z.object({ password: z.string().min(8, "At least 8 characters") })) });
  const onSubmit = async (v: { password: string }) => {
    setError("");
    try {
      await api("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token: params.get("token") ?? "", new_password: v.password }),
      });
      setDone(true);
    } catch (e) { setError(e instanceof ApiError ? e.message : "Cannot reach the server."); }
  };
  return (
    <Shell title="Reset password" sub="Choose a new password for your account.">
      {done ? (
        <div className="mt-6 space-y-4 text-center">
          <CheckCircle2 className="mx-auto text-secondary" size={40} />
          <p className="text-sm font-medium text-primary">Password updated. All old sessions were signed out.</p>
          <button onClick={() => navigate("/login")} className={btnCls}>Log in</button>
        </div>
      ) : (
        <form className="mt-6 space-y-4" noValidate onSubmit={handleSubmit(onSubmit)}>
          <ErrorBox msg={error} />
          <PasswordField label="New password" autoComplete="new-password" placeholder="At least 8 characters"
            error={errors.password?.message} {...register("password")} />
          <button type="submit" disabled={isSubmitting} className={btnCls}>
            {isSubmitting && <Loader2 size={18} className="animate-spin" />} Set new password
          </button>
        </form>
      )}
    </Shell>
  );
}
