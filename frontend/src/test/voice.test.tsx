import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiMock = vi.fn();
vi.mock("../lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("../lib/api")>();
  return { ...original, api: (...args: unknown[]) => apiMock(...args) };
});
vi.mock("../lib/auth", () => ({
  useAuth: () => ({ activeBusinessId: "biz-1", activeMembership: null }),
}));

import { AgentPage } from "../pages/Agent";

interface RecognitionEventMock {
  resultIndex: number;
  results: Array<{ isFinal: boolean; 0: { transcript: string } }>;
}

class FakeSpeechRecognition {
  static latest: FakeSpeechRecognition | null = null;
  lang = "";
  interimResults = false;
  continuous = false;
  onresult: ((event: RecognitionEventMock) => void) | null = null;
  onerror: ((event: { error: string }) => void) | null = null;
  onend: (() => void) | null = null;
  start = vi.fn();
  stop = vi.fn(() => this.onend?.());
  abort = vi.fn();

  constructor() {
    FakeSpeechRecognition.latest = this;
  }
}

class FakeUtterance {
  lang = "";
  voice: SpeechSynthesisVoice | null = null;
  onend: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly text: string) {}
}

function renderAgent() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter><AgentPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

function setRecognitionSupport(supported: boolean) {
  Object.defineProperty(window, "SpeechRecognition", {
    configurable: true,
    value: supported ? FakeSpeechRecognition : undefined,
  });
  Object.defineProperty(window, "webkitSpeechRecognition", {
    configurable: true,
    value: undefined,
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(window, "SpeechRecognition");
  Reflect.deleteProperty(window, "webkitSpeechRecognition");
  Reflect.deleteProperty(window, "speechSynthesis");
  FakeSpeechRecognition.latest = null;
});

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
  apiMock.mockReset();
  apiMock.mockImplementation((path: string) => {
    if (path === "/agent/conversations") {
      return Promise.resolve({ items: [], total: 0 });
    }
    return Promise.resolve({});
  });
});

describe("AI assistant voice controls", () => {
  it("keeps text chat available and explains unsupported voice input", () => {
    setRecognitionSupport(false);
    renderAgent();

    expect(screen.getByPlaceholderText(
      "Ask about overdue payments, balances, revenue…")).toBeEnabled();
    expect(screen.getByRole("button", { name: "Start voice input" }))
      .toBeDisabled();
    expect(screen.getByRole("button", { name: "Start voice input" }))
      .toHaveAttribute("title",
        "Voice input is not supported in this browser. Please use Chrome or Edge.");
  });

  it("appends a stable transcript for review and sends only on Ask", async () => {
    setRecognitionSupport(true);
    renderAgent();
    const input = screen.getByPlaceholderText(
      "Ask about overdue payments, balances, revenue…");
    const language = screen.getByRole("combobox", { name: "Voice language" });
    expect(language).toHaveValue("ur-roman");
    fireEvent.change(language, { target: { value: "en" } });
    fireEvent.change(input, { target: { value: "Please check" } });
    fireEvent.click(screen.getByRole("button", { name: "Start voice input" }));

    const recognition = FakeSpeechRecognition.latest;
    expect(recognition?.lang).toBe("en-US");
    expect(await screen.findByText("Listening… speak now")).toBeInTheDocument();

    const event: RecognitionEventMock = {
      resultIndex: 0,
      results: [{ isFinal: true, 0: { transcript: "overdue payments" } }],
    };
    act(() => recognition?.onresult?.(event));
    act(() => recognition?.onresult?.(event));
    expect(input).toHaveValue("Please check overdue payments");
    expect(apiMock).not.toHaveBeenCalledWith(
      "/agent/chat", expect.anything());

    apiMock.mockImplementation((path: string) => {
      if (path === "/agent/conversations") {
        return Promise.resolve({ items: [], total: 0 });
      }
      if (path === "/agent/chat") {
        return Promise.resolve({
          run_id: "run-1", conversation_id: "conv-1", status: "completed",
          answer: "Two invoices are overdue.", language: "en", mode: "llm",
          intent: "overdue", sources: [], proposed_actions: [], tools_called: [],
        });
      }
      return Promise.resolve({});
    });
    fireEvent.click(screen.getByRole("button", { name: /ask/i }));
    await waitFor(() => expect(apiMock).toHaveBeenCalledWith(
      "/agent/chat", expect.objectContaining({ method: "POST" })));
    expect(apiMock.mock.calls.find(([path]) => path === "/agent/chat")?.[1])
      .toMatchObject({
        body: JSON.stringify({
          message: "Please check overdue payments",
          conversation_id: null,
        }),
      });
  });

  it("explains microphone permission errors", async () => {
    setRecognitionSupport(true);
    renderAgent();
    fireEvent.click(screen.getByRole("button", { name: "Start voice input" }));
    act(() => FakeSpeechRecognition.latest?.onerror?.({ error: "not-allowed" }));

    expect(await screen.findByText(
      "Microphone permission was denied. Allow microphone access and try again.",
    )).toBeInTheDocument();
  });

  it("reads one assistant answer in the selected voice language and can stop", async () => {
    setRecognitionSupport(false);
    vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance);
    const speech = {
      cancel: vi.fn(),
      getVoices: vi.fn(() => []),
      speak: vi.fn(),
    };
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: speech,
    });
    apiMock.mockImplementation((path: string) => {
      if (path === "/agent/conversations") {
        return Promise.resolve({
          items: [{ id: "conv-1", title: "Overdue", language: "en", status: "active" }],
          total: 1,
        });
      }
      if (path === "/agent/conversations/conv-1") {
        return Promise.resolve({
          id: "conv-1", title: "Overdue", language: "en", status: "active",
          messages: [{
            id: "answer-1", role: "assistant",
            content: "# Overdue **PKR 90,000!!**", sources: [], mode: "llm",
            tools_called: [], proposed_actions: [], intent: "overdue",
            created_at: null,
          }],
        });
      }
      return Promise.resolve({});
    });
    renderAgent();

    fireEvent.click(await screen.findByRole("button", { name: "Overdue" }));
    const playButton = await screen.findByRole("button", {
      name: "Read this answer aloud",
    });
    fireEvent.click(playButton);

    await waitFor(() => expect(speech.speak).toHaveBeenCalledOnce());
    const utterance = speech.speak.mock.calls[0][0] as FakeUtterance;
    expect(utterance.text).toBe("Overdue PKR 90,000!");
    expect(utterance.lang).toBe("ur-PK");
    act(() => utterance.onend?.());
    expect(screen.getByRole("button", { name: "Read this answer aloud" }))
      .toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Read this answer aloud" }));
    fireEvent.click(screen.getByRole("button", {
      name: "Stop speaking this answer",
    }));
    expect(speech.cancel).toHaveBeenCalled();
  });
});
