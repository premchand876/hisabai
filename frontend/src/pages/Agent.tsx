import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2, Loader2, MessageSquarePlus, Mic, MicOff, Send, Sparkles,
  Square, Volume2, Wrench,
} from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { pkr } from "../lib/finance";

interface BrowserRecognitionAlternative {
  readonly transcript: string;
}

interface BrowserRecognitionResult {
  readonly isFinal: boolean;
  readonly length: number;
  readonly [index: number]: BrowserRecognitionAlternative;
}

interface BrowserRecognitionResultList {
  readonly length: number;
  readonly [index: number]: BrowserRecognitionResult;
}

interface BrowserRecognitionEvent extends Event {
  readonly resultIndex: number;
  readonly results: BrowserRecognitionResultList;
}

interface BrowserRecognitionErrorEvent extends Event {
  readonly error: string;
}

interface BrowserSpeechRecognition extends EventTarget {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: BrowserRecognitionEvent) => void) | null;
  onerror: ((event: BrowserRecognitionErrorEvent) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

interface BrowserSpeechRecognitionConstructor {
  new (): BrowserSpeechRecognition;
}

type VoiceLanguage = "ur-roman" | "ur" | "en";

const VOICE_LANGUAGES: Record<VoiceLanguage, string> = {
  "ur-roman": "ur-PK",
  ur: "ur-PK",
  en: "en-US",
};
const VOICE_INPUT_UNSUPPORTED =
  "Voice input is not supported in this browser. Please use Chrome or Edge.";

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

function recognitionConstructor(): BrowserSpeechRecognitionConstructor | undefined {
  const browser = window as Window & {
    SpeechRecognition?: BrowserSpeechRecognitionConstructor;
    webkitSpeechRecognition?: BrowserSpeechRecognitionConstructor;
  };
  return browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
}

function appendTranscript(base: string, transcript: string): string {
  if (!base.trim()) return transcript;
  if (!transcript) return base;
  const separator = /\s$/.test(base) ? "" : " ";
  return `${base}${separator}${transcript}`;
}

function cleanSpeechText(text: string): string {
  return text
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/[*#`_~]/g, "")
    .replace(/^\s*[-•]\s+/gm, "")
    .replace(/([!?.,])\1+/g, "$1")
    .replace(/[ \t]{2,}/g, " ")
    .trim();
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
  const [voiceLanguage, setVoiceLanguage] = useState<VoiceLanguage>("ur-roman");
  const [isListening, setIsListening] = useState(false);
  const [voiceStatus, setVoiceStatus] = useState("");
  const [voiceError, setVoiceError] = useState("");
  const [speakingMessageId, setSpeakingMessageId] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const recognitionBaseRef = useRef("");
  const finalTranscriptRef = useRef<Map<number, string>>(new Map());
  const recognizedTranscriptRef = useRef("");
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null);
  const recognitionAvailable = typeof window !== "undefined"
    && Boolean(recognitionConstructor());
  const speechAvailable = typeof window !== "undefined"
    && "speechSynthesis" in window
    && typeof SpeechSynthesisUtterance !== "undefined";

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

  const stopSpeaking = () => {
    if (!speechAvailable) return;
    window.speechSynthesis.cancel();
    utteranceRef.current = null;
    setSpeakingMessageId(null);
  };

  const stopListening = () => {
    const recognition = recognitionRef.current;
    if (!recognition) return;
    try {
      recognition.stop();
    } catch {
      try {
        recognition.abort();
      } catch {
        setVoiceError("Could not stop voice recognition. Please try again.");
      }
      recognitionRef.current = null;
      setIsListening(false);
    }
  };

  useEffect(() => () => {
    const recognition = recognitionRef.current;
    if (recognition) {
      recognition.onresult = null;
      recognition.onerror = null;
      recognition.onend = null;
      recognition.abort();
      recognitionRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
  }, []);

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

  const toggleListening = () => {
    if (isListening) {
      stopListening();
      return;
    }
    const Recognition = recognitionConstructor();
    if (!Recognition) {
      setVoiceError(VOICE_INPUT_UNSUPPORTED);
      return;
    }

    const recognition = new Recognition();
    recognition.lang = VOICE_LANGUAGES[voiceLanguage];
    recognition.interimResults = true;
    recognition.continuous = true;
    recognitionBaseRef.current = input;
    finalTranscriptRef.current.clear();
    recognizedTranscriptRef.current = "";
    recognitionRef.current = recognition;
    setVoiceError("");
    setVoiceStatus("Listening… speak now");
    setIsListening(true);

    recognition.onresult = (event) => {
      const interim: string[] = [];
      for (let index = 0; index < event.results.length; index += 1) {
        const result = event.results[index];
        const transcript = result[0]?.transcript.trim();
        if (!transcript) continue;
        if (result.isFinal) {
          finalTranscriptRef.current.set(index, transcript);
        } else {
          interim.push(transcript);
        }
      }
      const completed = [...finalTranscriptRef.current.entries()]
        .sort(([left], [right]) => left - right)
        .map(([, transcript]) => transcript);
      const transcript = [...completed, ...interim].join(" ").trim();
      if (transcript) {
        recognizedTranscriptRef.current = transcript;
        setInput(appendTranscript(recognitionBaseRef.current, transcript));
        setVoiceStatus("Listening… speak now");
      }
    };
    recognition.onerror = (event) => {
      const messages: Record<string, string> = {
        "not-allowed": "Microphone permission was denied. Allow microphone access and try again.",
        "service-not-allowed": "Microphone permission was denied. Allow microphone access and try again.",
        "audio-capture": "No microphone was found. Connect a microphone and try again.",
        "no-speech": "No speech was detected. Try speaking closer to the microphone.",
        network: "Voice recognition had a network error. Check your connection and try again.",
      };
      setVoiceError(messages[event.error]
        ?? "Voice recognition failed. Please try again or type your message.");
      setVoiceStatus("");
      setIsListening(false);
      recognitionRef.current = null;
    };
    recognition.onend = () => {
      if (recognitionRef.current !== recognition) return;
      recognitionRef.current = null;
      setIsListening(false);
      setVoiceStatus(recognizedTranscriptRef.current
        ? "Transcript ready — review it, then press Ask."
        : "");
    };
    try {
      recognition.start();
    } catch (startError) {
      recognitionRef.current = null;
      setIsListening(false);
      setVoiceStatus("");
      const permissionDenied = startError instanceof DOMException
        && startError.name === "NotAllowedError";
      setVoiceError(permissionDenied
        ? "Microphone permission was denied. Allow microphone access and try again."
        : "Could not start voice recognition. Check microphone access and try again.");
    }
  };

  const toggleSpeaking = (message: ChatMessage) => {
    if (!speechAvailable) return;
    if (speakingMessageId === message.id) {
      stopSpeaking();
      return;
    }
    window.speechSynthesis.cancel();
    utteranceRef.current = null;
    setSpeakingMessageId(null);
    const text = cleanSpeechText(message.content);
    if (!text) return;
    const utterance = new SpeechSynthesisUtterance(text);
    const lang = VOICE_LANGUAGES[voiceLanguage];
    utterance.lang = lang;
    const voices = window.speechSynthesis.getVoices();
    utterance.voice = voices.find((voice) =>
      voice.lang.toLowerCase() === lang.toLowerCase())
      ?? voices.find((voice) =>
        voice.lang.toLowerCase().startsWith(lang.slice(0, 2).toLowerCase()))
      ?? null;
    utterance.onend = () => {
      if (utteranceRef.current !== utterance) return;
      utteranceRef.current = null;
      setSpeakingMessageId(null);
    };
    utterance.onerror = () => {
      if (utteranceRef.current !== utterance) return;
      utteranceRef.current = null;
      setSpeakingMessageId(null);
      setVoiceError("Speech playback failed. Please try again.");
    };
    utteranceRef.current = utterance;
    setVoiceError("");
    setSpeakingMessageId(message.id);
    try {
      window.speechSynthesis.speak(utterance);
    } catch {
      utteranceRef.current = null;
      setSpeakingMessageId(null);
      setVoiceError("Speech playback failed. Please try again.");
    }
  };

  const newChat = () => {
    stopSpeaking();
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
                onClick={() => {
                  stopSpeaking();
                  setConversationId(c.id);
                  setLocalMessages([]);
                }}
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
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <ModeBadge mode={m.mode} />
                        <button type="button" disabled={!speechAvailable}
                          onClick={() => toggleSpeaking(m)}
                          aria-pressed={speakingMessageId === m.id}
                          aria-label={speakingMessageId === m.id
                            ? "Stop speaking this answer" : "Read this answer aloud"}
                          title={speechAvailable
                            ? speakingMessageId === m.id ? "Stop speaking" : "Read aloud"
                            : "Speech playback is not supported in this browser."}
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-bold transition ${
                            speakingMessageId === m.id
                              ? "bg-secondary text-white"
                              : "bg-card text-secondary ring-1 ring-black/10 hover:bg-accent/30"
                          } disabled:cursor-not-allowed disabled:opacity-50`}>
                          {speakingMessageId === m.id
                            ? <Square size={12} fill="currentColor" />
                            : <Volume2 size={14} />}
                          {speakingMessageId === m.id ? "Stop" : "Listen"}
                        </button>
                      </div>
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
          <form onSubmit={submit} className="mt-4 space-y-2">
            <label className="flex w-fit items-center gap-2 text-xs font-bold text-muted">
              Voice language
              <select aria-label="Voice language"
                value={voiceLanguage}
                onChange={(event) => setVoiceLanguage(event.target.value as VoiceLanguage)}
                className="rounded-full border border-black/10 bg-card px-3 py-1.5 text-xs font-semibold text-primary outline-none focus:border-secondary focus:ring-2 focus:ring-accent/50">
                <option value="ur-roman">Roman Urdu</option>
                <option value="ur">Urdu</option>
                <option value="en">English</option>
              </select>
            </label>
            <div className="flex min-w-0 gap-2">
              <input value={input} onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about overdue payments, balances, revenue…"
              className="min-w-0 flex-1 rounded-full border border-black/10 bg-card px-4 py-3 text-sm outline-none focus:border-secondary focus:ring-2 focus:ring-accent/50" />
              <button type="button" disabled={!recognitionAvailable || send.isPending}
                onClick={toggleListening}
                aria-pressed={isListening}
                aria-label={isListening ? "Stop voice input" : "Start voice input"}
                title={recognitionAvailable
                  ? isListening ? "Stop voice input" : "Start voice input"
                  : VOICE_INPUT_UNSUPPORTED}
                className={`grid h-11 w-11 shrink-0 place-items-center rounded-full transition disabled:cursor-not-allowed disabled:opacity-50 ${
                  isListening
                    ? "animate-pulse bg-red-600 text-white"
                    : "bg-card text-secondary ring-1 ring-black/10 hover:bg-accent/30"
                }`}>
                {isListening ? <MicOff size={18} /> : <Mic size={18} />}
              </button>
              <button type="submit" disabled={send.isPending || !input.trim()}
                className="inline-flex shrink-0 items-center gap-2 rounded-full bg-secondary px-4 py-3 text-sm font-bold text-white hover:bg-primary disabled:opacity-60 sm:px-5">
                <Send size={16} /> Ask
              </button>
            </div>
            <p aria-live="polite" className={`min-h-4 text-xs font-semibold ${
              voiceError ? "text-red-700" : isListening ? "text-red-600" : "text-muted"
            }`}>
              {voiceError || voiceStatus || (isListening ? "Listening… speak now" : "")}
            </p>
          </form>
        </section>
      </div>
    </div>
  );
}
