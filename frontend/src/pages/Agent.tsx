import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Loader2, MessageSquarePlus, Send, Sparkles, Wrench } from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { pkr } from "../lib/finance";

interface Source { type: string; id: string; name?: string; invoice_number?: string }
interface ProposedAction {
  type: string; status: string; requires_approval: boolean;
  reminder_id?: string; approval_id?: string; simulated?: boolean;
  invoice_id?: string; invoice_number?: string;
  customer_id?: string; customer_name?: string;
  outstanding_amount?: string; amount?: string; currency_code?: string;
  language?: string; message_text?: string; note?: string;
}
interface ChatMessage {
  id: string; role: string; content: string; sources: Source[];
  mode: string | null; tools_called: string[];
  proposed_actions: ProposedAction[]; intent: string | null;
  created_at: string | null;
}
interface Conversation { id: string; title: string; language: string; status: string }
interface ChatResponse {
  run_id: string; conversation_id: string; status: string; answer: string;
  language: string; mode: string; intent: string; sources: Source[];
  proposed_actions: ProposedAction[]; tools_called: string[];
}

const SUGGESTIONS = [
  "Which customers have overdue payments?",
  "Kin customers ki payment overdue hai?",
  "Is mahine ki revenue kitni hai?",
  "Show the 30-day cash-flow forecast",
  "Bilal Stores ke liye reminder draft banao",
];

const errMsg = (e: unknown) => e instanceof Error ? e.message : "Something went wrong.";

function ModeBadge({ mode }: { mode: string | null }) {
  if (!mode) return null;
  return mode === "llm"
    ? <span className="rounded-full bg-secondary/15 px-2 py-0.5 text-[11px] font-bold text-secondary">LLM mode</span>
    : <span className="rounded-full bg-highlight/25 px-2 py-0.5 text-[11px] font-bold text-primary">
        Grounded mode — answers from your records</span>;
}

function SourceChips({ sources }: { sources: Source[] }) {
  if (!sources.length) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {sources.map((s) => (
        <Link key={`${s.type}-${s.id}`}
          to={s.type === "invoice" ? `/app/invoices/${s.id}` : `/app/customers/${s.id}`}
          className="rounded-full bg-ivory px-2.5 py-1 text-[11px] font-bold text-secondary ring-1 ring-black/5 hover:bg-accent/30">
          {s.type === "invoice" ? `Invoice ${s.invoice_number}` : s.name}
        </Link>
      ))}
    </div>
  );
}

function ActionCard({ action }: { action: ProposedAction }) {
  const { activeBusinessId } = useAuth();
  const qc = useQueryClient();
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  const decide = useMutation({
    mutationFn: (verb: "approve" | "reject") =>
      api<{ status: string; execution_result: { simulated?: boolean } }>(
        `/approvals/${action.approval_id}/${verb}`,
        { method: "POST", body: JSON.stringify({}) }),
    onSuccess: (res) => {
      setError("");
      setResult(res.status === "executed"
        ? res.execution_result?.simulated
          ? "Approved — SIMULATED send recorded (test mode, not real delivery)."
          : "Approved and executed."
        : `Approval ${res.status}.`);
      qc.invalidateQueries({ queryKey: ["approvals", activeBusinessId ?? ""] });
      qc.invalidateQueries({ queryKey: ["approvals-pending-count", activeBusinessId ?? ""] });
      qc.invalidateQueries({ queryKey: ["reminders", activeBusinessId ?? ""] });
    },
    onError: (e) => { setResult(""); setError(errMsg(e)); },
  });
  const done = !!result;
  return (
    <div className="mt-3 rounded-2xl bg-ivory p-4 ring-1 ring-black/5">
      <p className="flex flex-wrap items-center gap-2 text-xs font-bold uppercase tracking-wider text-muted">
        <CheckCircle2 size={14} className="text-secondary" />
        Proposed action — requires your approval
        {action.type === "send_payment_reminder" && (
          <span className="rounded-full bg-highlight px-2 py-0.5 text-[10px] font-extrabold text-primary">
            SIMULATED send (test mode)
          </span>
        )}
      </p>
      <p className="mt-2 text-sm font-semibold text-primary">
        {action.type === "send_payment_reminder"
          ? <>Payment reminder for {action.customer_name} · {action.invoice_number} ·{" "}
              {pkr(action.outstanding_amount, action.currency_code)}</>
          : <>Record payment of {pkr(action.amount, action.currency_code)} from {action.customer_name}</>}
      </p>
      {action.message_text && (
        <p className="mt-2 whitespace-pre-wrap rounded-xl bg-card p-3 text-sm text-ink ring-1 ring-black/5">
          {action.message_text}
        </p>
      )}
      {action.note && <p className="mt-2 text-xs text-muted">{action.note}</p>}
      {result && (
        <p className="mt-2 rounded-xl bg-accent/30 px-3 py-2 text-sm font-semibold text-primary">{result}</p>
      )}
      {error && (
        <p className="mt-2 rounded-xl bg-red-50 px-3 py-2 text-sm font-semibold text-red-700">{error}</p>
      )}
      {action.approval_id && !done ? (
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" disabled={decide.isPending}
            onClick={() => decide.mutate("approve")}
            className="inline-flex items-center gap-2 rounded-full bg-secondary px-4 py-2 text-sm font-bold text-white hover:bg-primary disabled:opacity-60">
            {decide.isPending && <Loader2 size={14} className="animate-spin" />}
            Approve{action.type === "send_payment_reminder" ? " & send (SIMULATED)" : " & record"}
          </button>
          <button type="button" disabled={decide.isPending}
            onClick={() => decide.mutate("reject")}
            className="rounded-full bg-red-50 px-4 py-2 text-sm font-bold text-red-700 hover:bg-red-100 disabled:opacity-60">
            Reject
          </button>
          <Link to="/app/approvals"
            className="rounded-full bg-card px-4 py-2 text-sm font-bold text-secondary ring-1 ring-black/5 hover:bg-accent/30">
            Open Approvals
          </Link>
        </div>
      ) : !action.approval_id ? (
        <p className="mt-2 text-xs text-muted">
          This proposal was created before approvals existed — draft a fresh one.
        </p>
      ) : null}
    </div>
  );
}

export function AgentPage() {
  const { activeBusinessId } = useAuth();
  const bizId = activeBusinessId ?? "";
  const qc = useQueryClient();
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [error, setError] = useState("");
  const [localMessages, setLocalMessages] = useState<ChatMessage[]>([]);
  const bottomRef = useRef<HTMLDivElement>(null);

  const conversations = useQuery({
    queryKey: ["agent-conversations", bizId],
    queryFn: () => api<{ items: Conversation[]; total: number }>("/agent/conversations"),
  });
  const detail = useQuery({
    queryKey: ["agent-conversation", bizId, conversationId],
    queryFn: () => api<Conversation & { messages: ChatMessage[] }>(
      `/agent/conversations/${conversationId}`),
    enabled: !!conversationId,
  });

  const messages: ChatMessage[] = conversationId
    ? (detail.data?.messages ?? localMessages)
    : localMessages;
  const lastMode = [...messages].reverse().find((m) => m.mode)?.mode ?? null;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length]);

  const send = useMutation({
    mutationFn: (message: string) => api<ChatResponse>("/agent/chat", {
      method: "POST",
      body: JSON.stringify({ message, conversation_id: conversationId }),
    }),
    onMutate: (message) => {
      setError("");
      setLocalMessages((prev) => [...(conversationId ? (detail.data?.messages ?? prev) : prev),
        { id: `local-${Date.now()}`, role: "user", content: message, sources: [],
          mode: null, tools_called: [], proposed_actions: [], intent: null,
          created_at: null }]);
    },
    onSuccess: (res) => {
      setConversationId(res.conversation_id);
      qc.invalidateQueries({ queryKey: ["agent-conversations", bizId] });
      qc.invalidateQueries({ queryKey: ["agent-conversation", bizId, res.conversation_id] });
    },
    onError: (e) => setError(errMsg(e)),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const message = input.trim();
    if (!message || send.isPending) return;
    setInput("");
    send.mutate(message);
  };

  const newChat = () => {
    setConversationId(null);
    setLocalMessages([]);
    setError("");
  };

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <h1 className="flex items-center gap-2 text-2xl font-extrabold text-primary">
          <Sparkles className="text-secondary" /> AI Finance Assistant
        </h1>
        <ModeBadge mode={lastMode} />
      </div>
      <p className="mb-5 max-w-3xl text-sm text-muted">
        Ask in English, Urdu or Roman Urdu. Answers come only from your verified
        HisabAI records through finance tools — amounts are calculated by the
        backend, never invented. Draft actions need your approval before
        anything is sent or recorded.
      </p>

      <div className="grid min-w-0 gap-5 lg:grid-cols-[260px_1fr]">
        <aside className="min-w-0 rounded-3xl bg-card p-4 shadow-sm ring-1 ring-black/5">
          <button type="button" onClick={newChat}
            className="mb-3 inline-flex w-full items-center justify-center gap-2 rounded-full bg-secondary px-4 py-2.5 text-sm font-bold text-white hover:bg-primary">
            <MessageSquarePlus size={16} /> New chat
          </button>
          {conversations.isLoading && <p className="text-sm text-muted">Loading…</p>}
          {conversations.data?.items.length === 0 && (
            <p className="text-sm text-muted">No conversations yet.</p>)}
          <div className="flex flex-col gap-1">
            {conversations.data?.items.map((c) => (
              <button key={c.id} type="button"
                onClick={() => { setConversationId(c.id); setLocalMessages([]); }}
                className={`truncate rounded-xl px-3 py-2 text-left text-sm font-semibold ${
                  c.id === conversationId ? "bg-accent/30 text-primary" : "text-ink hover:bg-ivory"}`}>
                {c.title}
              </button>
            ))}
          </div>
        </aside>

        <section className="flex min-h-[480px] min-w-0 flex-col rounded-3xl bg-card p-5 shadow-sm ring-1 ring-black/5">
          <div className="flex-1 space-y-4 overflow-y-auto">
            {messages.length === 0 && (
              <div>
                <p className="mb-3 text-sm font-semibold text-primary">Try asking:</p>
                <div className="flex flex-wrap gap-2">
                  {SUGGESTIONS.map((s) => (
                    <button key={s} type="button" disabled={send.isPending}
                      onClick={() => send.mutate(s)}
                      className="rounded-full bg-ivory px-3.5 py-2 text-sm font-semibold text-primary ring-1 ring-black/5 hover:bg-accent/30 disabled:opacity-60">
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m) => (
              <div key={m.id} className={m.role === "user" ? "flex justify-end" : "flex justify-start"}>
                <div className={`max-w-[85%] rounded-3xl px-4 py-3 text-sm leading-relaxed ${
                  m.role === "user" ? "bg-primary text-white" : "bg-ivory text-ink"}`}>
                  <p className="break-words whitespace-pre-wrap">{m.content}</p>
                  {m.role === "assistant" && (
                    <>
                      {m.tools_called.length > 0 && (
                        <p className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px] font-bold text-muted">
                          <Wrench size={12} /> {m.tools_called.join(", ")}
                        </p>
                      )}
                      <SourceChips sources={m.sources} />
                      {m.proposed_actions.map((a, i) => <ActionCard key={i} action={a} />)}
                      <p className="mt-2"><ModeBadge mode={m.mode} /></p>
                    </>
                  )}
                </div>
              </div>
            ))}
            {send.isPending && (
              <p className="flex items-center gap-2 text-sm font-semibold text-muted">
                <Loader2 size={16} className="animate-spin" /> Checking your records…
              </p>
            )}
            <div ref={bottomRef} />
          </div>

          {error && (
            <p className="mt-3 rounded-2xl bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">
              {error}
            </p>
          )}
          <form onSubmit={submit} className="mt-4 flex gap-2">
            <input value={input} onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about overdue payments, balances, revenue…"
              className="min-w-0 flex-1 rounded-full border border-black/10 bg-card px-4 py-3 text-sm outline-none focus:border-secondary focus:ring-2 focus:ring-accent/50" />
            <button type="submit" disabled={send.isPending || !input.trim()}
              className="inline-flex shrink-0 items-center gap-2 rounded-full bg-secondary px-5 py-3 text-sm font-bold text-white hover:bg-primary disabled:opacity-60">
              <Send size={16} /> Ask
            </button>
          </form>
        </section>
      </div>
    </div>
  );
}
