import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Check, CheckCircle2, Loader2, Pencil, RotateCcw, X } from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { pkr, type Page } from "../lib/finance";

export interface Reminder {
  id: string; customer_id: string; invoice_id: string;
  customer_name: string; invoice_number: string;
  outstanding_amount: string | null; currency_code: string;
  language: string; channel: string; recipient: string | null;
  message_text: string; status: string; provider: string | null;
  provider_message_id: string | null; simulated: boolean;
  delivery_label: string; failure_reason: string | null;
  approval_id: string | null; approval_status: string | null;
  sent_at: string | null; created_at: string;
}
export interface Approval {
  id: string; action_type: string; target_type: string;
  target_id: string | null;
  proposed_payload: Record<string, string | boolean | null>;
  status: string; decision_note: string | null;
  expires_at: string | null; decided_at: string | null;
  executed_at: string | null;
  execution_result: Record<string, unknown>;
  reminder: Reminder | null; created_at: string;
}

const errMsg = (e: unknown) => e instanceof Error ? e.message : "Something went wrong.";
const STATUS_CLASS: Record<string, string> = {
  pending: "bg-highlight/30 text-primary",
  pending_approval: "bg-highlight/30 text-primary",
  approved: "bg-secondary/15 text-secondary",
  executed: "bg-accent/40 text-primary",
  sent: "bg-accent/40 text-primary",
  rejected: "bg-red-100 text-red-700",
  failed: "bg-red-100 text-red-700",
  cancelled: "bg-black/10 text-muted",
  draft: "bg-black/5 text-muted",
  sending: "bg-highlight/25 text-primary",
};
export const StatusBadge = ({ status }: { status: string }) => (
  <span className={`rounded-full px-2.5 py-1 text-[11px] font-bold capitalize ${STATUS_CLASS[status] ?? "bg-black/5 text-muted"}`}>
    {status.replaceAll("_", " ")}
  </span>
);
export const SimulatedBadge = () => (
  <span className="rounded-full bg-highlight px-2.5 py-1 text-[11px] font-extrabold tracking-wide text-primary">
    SIMULATED — test mode, not real delivery
  </span>
);

export function ApprovalCard({ approval, bizId }: { approval: Approval; bizId: string }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(approval.reminder?.message_text ?? "");
  const [recipient, setRecipient] = useState(approval.reminder?.recipient ?? "");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const p = approval.proposed_payload;
  const isReminder = approval.action_type === "send_reminder";
  const pending = approval.status === "pending";

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["approvals", bizId] });
    qc.invalidateQueries({ queryKey: ["approvals-pending-count", bizId] });
    qc.invalidateQueries({ queryKey: ["reminders", bizId] });
  };
  const decide = useMutation({
    mutationFn: (verb: "approve" | "reject") =>
      api<Approval>(`/approvals/${approval.id}/${verb}`,
        { method: "POST", body: JSON.stringify({}) }),
    onSuccess: (res) => {
      setError("");
      const r = res.execution_result as { simulated?: boolean; label?: string };
      setNotice(res.status === "executed"
        ? r.simulated
          ? "Approved and SIMULATED send recorded (test mode — nothing was really delivered)."
          : "Approved and executed."
        : `Approval ${res.status}.`);
      invalidate();
    },
    onError: (e) => { setNotice(""); setError(errMsg(e)); invalidate(); },
  });
  const saveEdit = useMutation({
    mutationFn: () => api<Reminder>(`/reminders/${approval.reminder!.id}`, {
      method: "PATCH",
      body: JSON.stringify({ message_text: text, recipient: recipient || null }),
    }),
    onSuccess: () => { setEditing(false); setError(""); setNotice("Draft updated."); invalidate(); },
    onError: (e) => setError(errMsg(e)),
  });

  return (
    <article className="rounded-3xl bg-card p-5 shadow-sm ring-1 ring-black/5">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-base font-extrabold text-primary">
          {isReminder
            ? <>Payment reminder — {String(p.customer_name ?? "")}</>
            : <>Record payment — {String(p.customer_name ?? "")}</>}
        </h3>
        <StatusBadge status={approval.status} />
        {isReminder && <SimulatedBadge />}
        <span className="ml-auto text-xs text-muted">
          {new Date(approval.created_at).toLocaleString()}
        </span>
      </div>
      <p className="mt-2 text-sm text-ink">
        {isReminder ? (
          <>Invoice{" "}
            <Link className="font-bold text-secondary hover:underline"
              to={`/app/invoices/${String(p.invoice_id)}`}>{String(p.invoice_number)}</Link>
            {" "}· outstanding{" "}
            <strong className="tabular-nums">
              {pkr(String(p.outstanding_amount ?? "0"), String(p.currency_code ?? "PKR"))}
            </strong>
            {" "}· {String(p.language)} · channel {String(p.channel)}
            {p.recipient ? <> · to {String(p.recipient)}</> : null}
          </>
        ) : (
          <>Amount{" "}
            <strong className="tabular-nums">
              {pkr(String(p.amount ?? "0"), String(p.currency_code ?? "PKR"))}
            </strong>
            {" "}· allocated oldest open invoice first on approval
          </>
        )}
      </p>

      {isReminder && !editing && (
        <p className="mt-3 whitespace-pre-wrap rounded-2xl bg-ivory p-4 text-sm text-ink ring-1 ring-black/5">
          {approval.reminder?.message_text ?? String(p.message_text ?? "")}
        </p>
      )}
      {isReminder && editing && (
        <div className="mt-3 space-y-2">
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={5}
            className="w-full rounded-2xl border border-black/10 bg-card p-3 text-sm outline-none focus:border-secondary" />
          <input value={recipient} onChange={(e) => setRecipient(e.target.value)}
            placeholder="Recipient (phone or email)"
            className="w-full rounded-full border border-black/10 bg-card px-4 py-2.5 text-sm outline-none focus:border-secondary" />
        </div>
      )}

      {approval.reminder?.failure_reason && (
        <p className="mt-3 rounded-2xl bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">
          {approval.reminder.failure_reason}
        </p>
      )}
      {notice && (
        <p className="mt-3 rounded-2xl bg-accent/30 px-4 py-3 text-sm font-semibold text-primary">{notice}</p>
      )}
      {error && (
        <p className="mt-3 rounded-2xl bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">{error}</p>
      )}

      {pending && (
        <div className="mt-4 flex flex-wrap gap-2">
          {editing ? (
            <>
              <button type="button" disabled={saveEdit.isPending}
                onClick={() => saveEdit.mutate()}
                className="inline-flex items-center gap-2 rounded-full bg-secondary px-4 py-2 text-sm font-bold text-white hover:bg-primary disabled:opacity-60">
                {saveEdit.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />}
                Save draft
              </button>
              <button type="button" onClick={() => setEditing(false)}
                className="rounded-full bg-ivory px-4 py-2 text-sm font-bold text-primary ring-1 ring-black/5">
                Cancel
              </button>
            </>
          ) : (
            <>
              <button type="button" disabled={decide.isPending}
                onClick={() => {
                  if (window.confirm(isReminder
                    ? "Approve this reminder? It will be sent via the configured provider (test mode = SIMULATED)."
                    : "Approve and record this payment?"))
                    decide.mutate("approve");
                }}
                className="inline-flex items-center gap-2 rounded-full bg-secondary px-5 py-2.5 text-sm font-bold text-white hover:bg-primary disabled:opacity-60">
                {decide.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />}
                Approve{isReminder ? " & send" : " & record"}
              </button>
              <button type="button" disabled={decide.isPending}
                onClick={() => {
                  if (window.confirm("Reject this proposal? Nothing will be sent or recorded."))
                    decide.mutate("reject");
                }}
                className="inline-flex items-center gap-2 rounded-full bg-red-50 px-4 py-2.5 text-sm font-bold text-red-700 hover:bg-red-100 disabled:opacity-60">
                <X size={15} /> Reject
              </button>
              {isReminder && (
                <button type="button" onClick={() => setEditing(true)}
                  className="inline-flex items-center gap-2 rounded-full bg-ivory px-4 py-2.5 text-sm font-bold text-primary ring-1 ring-black/5 hover:bg-accent/30">
                  <Pencil size={15} /> Edit draft
                </button>
              )}
            </>
          )}
        </div>
      )}
      {!pending && (
        <p className="mt-3 text-xs text-muted">
          {approval.decided_at && <>Decided {new Date(approval.decided_at).toLocaleString()}. </>}
          {approval.executed_at && <>Executed {new Date(approval.executed_at).toLocaleString()}. </>}
          {approval.reminder?.provider_message_id &&
            <>Reference {approval.reminder.provider_message_id}.</>}
        </p>
      )}
    </article>
  );
}

export function ApprovalsPage() {
  const { activeBusinessId } = useAuth();
  const bizId = activeBusinessId ?? "";
  const [tab, setTab] = useState<"pending" | "all">("pending");
  const query = useQuery({
    queryKey: ["approvals", bizId, tab],
    queryFn: () => api<Page<Approval>>(
      `/approvals?limit=100${tab === "pending" ? "&status=pending" : ""}`),
  });
  return (
    <div>
      <h1 className="mb-2 flex items-center gap-2 text-2xl font-extrabold text-primary">
        <CheckCircle2 className="text-secondary" /> Approvals
      </h1>
      <p className="mb-5 max-w-3xl text-sm text-muted">
        Nothing the AI proposes is sent or recorded until you approve it here.
        At approval the invoice balance is re-checked — if it was paid or the
        amount changed, the send is blocked as stale. Test-mode sends are
        labelled <strong>SIMULATED</strong> and are not real delivery.{" "}
        <Link className="font-bold text-secondary hover:underline" to="/app/reminders">
          View reminder history
        </Link>
      </p>
      <div className="mb-5 flex gap-2">
        {(["pending", "all"] as const).map((t) => (
          <button key={t} type="button" onClick={() => setTab(t)}
            className={`rounded-full px-4 py-2 text-sm font-bold ${tab === t
              ? "bg-primary text-white" : "bg-card text-primary ring-1 ring-black/5 hover:bg-ivory"}`}>
            {t === "pending" ? "Pending" : "History (all)"}
          </button>
        ))}
      </div>
      {query.isLoading && (
        <p className="flex items-center gap-2 text-sm font-semibold text-muted">
          <Loader2 size={16} className="animate-spin" /> Loading approvals…
        </p>
      )}
      {query.isError && (
        <div className="rounded-3xl bg-card p-5 ring-1 ring-black/5">
          <p className="text-sm font-semibold text-red-700">{errMsg(query.error)}</p>
          <button type="button" onClick={() => query.refetch()}
            className="mt-3 rounded-full bg-secondary px-4 py-2 text-sm font-bold text-white">
            Retry
          </button>
        </div>
      )}
      {query.data?.items.length === 0 && (
        <div className="rounded-3xl bg-card p-8 text-center shadow-sm ring-1 ring-black/5">
          <p className="font-bold text-primary">
            {tab === "pending" ? "No pending approvals." : "No approvals yet."}
          </p>
          <p className="mt-1 text-sm text-muted">
            Ask the AI assistant to draft a payment reminder and it will appear here.
          </p>
          <Link to="/app/ai-assistant"
            className="mt-4 inline-block rounded-full bg-secondary px-5 py-2.5 text-sm font-bold text-white hover:bg-primary">
            Open AI Assistant
          </Link>
        </div>
      )}
      <div className="space-y-4">
        {query.data?.items.map((a) => <ApprovalCard key={a.id} approval={a} bizId={bizId} />)}
      </div>
    </div>
  );
}

export function RemindersPage() {
  const { activeBusinessId } = useAuth();
  const bizId = activeBusinessId ?? "";
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const query = useQuery({
    queryKey: ["reminders", bizId, status],
    queryFn: () => api<Page<Reminder>>(
      `/reminders?limit=100${status ? `&status=${status}` : ""}`),
  });
  const retry = useMutation({
    mutationFn: (id: string) => api<Reminder>(`/reminders/${id}/retry`, { method: "POST" }),
    onSuccess: () => {
      setError("");
      qc.invalidateQueries({ queryKey: ["reminders", bizId] });
      qc.invalidateQueries({ queryKey: ["approvals", bizId] });
    },
    onError: (e) => setError(errMsg(e)),
  });
  return (
    <div>
      <h1 className="mb-2 flex items-center gap-2 text-2xl font-extrabold text-primary">
        <BellRing className="text-secondary" /> Reminders
      </h1>
      <p className="mb-5 max-w-3xl text-sm text-muted">
        Reminder drafts and send history. <strong>SIMULATED</strong> means the
        test adapter recorded the send — no real message was delivered.
      </p>
      <div className="mb-5 flex flex-wrap gap-2">
        {["", "pending_approval", "sent", "failed", "rejected"].map((s) => (
          <button key={s || "all"} type="button" onClick={() => setStatus(s)}
            className={`rounded-full px-4 py-2 text-sm font-bold capitalize ${status === s
              ? "bg-primary text-white" : "bg-card text-primary ring-1 ring-black/5 hover:bg-ivory"}`}>
            {s ? s.replaceAll("_", " ") : "All"}
          </button>
        ))}
      </div>
      {error && (
        <p className="mb-4 rounded-2xl bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">{error}</p>
      )}
      {query.isLoading && (
        <p className="flex items-center gap-2 text-sm font-semibold text-muted">
          <Loader2 size={16} className="animate-spin" /> Loading reminders…
        </p>
      )}
      {query.isError && (
        <p className="text-sm font-semibold text-red-700">{errMsg(query.error)}</p>
      )}
      {query.data?.items.length === 0 && (
        <div className="rounded-3xl bg-card p-8 text-center shadow-sm ring-1 ring-black/5">
          <p className="font-bold text-primary">No reminders yet.</p>
          <p className="mt-1 text-sm text-muted">
            Draft one from the AI Assistant, then approve it in Approvals.
          </p>
        </div>
      )}
      <div className="space-y-4">
        {query.data?.items.map((r) => (
          <article key={r.id} className="rounded-3xl bg-card p-5 shadow-sm ring-1 ring-black/5">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-extrabold text-primary">
                {r.customer_name} · {r.invoice_number}
              </h3>
              <StatusBadge status={r.status} />
              {(r.simulated || r.delivery_label.includes("SIMULATED")) && <SimulatedBadge />}
              <span className="ml-auto text-xs text-muted">
                {new Date(r.created_at).toLocaleString()}
              </span>
            </div>
            <p className="mt-2 text-sm text-ink">
              Outstanding{" "}
              <strong className="tabular-nums">{pkr(r.outstanding_amount, r.currency_code)}</strong>
              {" "}· {r.language} · channel {r.channel}
              {r.recipient ? <> · to {r.recipient}</> : null}
              {r.provider_message_id ? <> · ref {r.provider_message_id}</> : null}
              {r.sent_at ? <> · sent {new Date(r.sent_at).toLocaleString()}</> : null}
            </p>
            <p className="mt-3 whitespace-pre-wrap rounded-2xl bg-ivory p-4 text-sm text-ink ring-1 ring-black/5">
              {r.message_text}
            </p>
            {r.failure_reason && (
              <p className="mt-3 rounded-2xl bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">
                {r.failure_reason}
              </p>
            )}
            {r.status === "failed" && (
              <button type="button" disabled={retry.isPending}
                onClick={() => retry.mutate(r.id)}
                className="mt-3 inline-flex items-center gap-2 rounded-full bg-secondary px-4 py-2 text-sm font-bold text-white hover:bg-primary disabled:opacity-60">
                <RotateCcw size={15} /> Retry send
              </button>
            )}
          </article>
        ))}
      </div>
    </div>
  );
}
