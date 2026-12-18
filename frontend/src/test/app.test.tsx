import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { workspaceRoute } from "../lib/workspaceRoute";
import { calculateInvoiceTotals } from "../lib/finance";

const loginMock = vi.fn();
vi.mock("../lib/auth", () => ({ useAuth: () => ({ login: loginMock }) }));

const apiMock = vi.fn();
vi.mock("../lib/api", async (importOriginal) => {
  const orig = await importOriginal<typeof import("../lib/api")>();
  return { ...orig, api: (...args: unknown[]) => apiMock(...args) };
});

import { LoginPage } from "../pages/Auth";
import { ApprovalCard, type Approval } from "../pages/Approvals";

describe("workspace routing (flowchart)", () => {
  it("0 businesses -> onboarding", () => {
    expect(workspaceRoute(0)).toBe("/onboarding/create-business");
  });
  it("1 business -> dashboard", () => {
    expect(workspaceRoute(1)).toBe("/app");
  });
  it("multiple businesses -> select workspace", () => {
    expect(workspaceRoute(2)).toBe("/select-workspace");
    expect(workspaceRoute(5)).toBe("/select-workspace");
  });
});

describe("invoice form totals", () => {
  it("sample invoice: 10x4500 + 5x6000 - 5000 discount = 70000", () => {
    const r = calculateInvoiceTotals(
      [{ quantity: "10", unit_price: "4500" },
       { quantity: "5", unit_price: "6000" }], "5000", "0");
    expect(r.subtotal).toBe(75000);
    expect(r.total).toBe(70000);
  });
  it("tax adds, blank values are zero", () => {
    const r = calculateInvoiceTotals(
      [{ quantity: "2", unit_price: "1000" }, { quantity: "", unit_price: "" }],
      "0", "360");
    expect(r).toEqual({ subtotal: 2000, total: 2360 });
  });
});

describe("login validation", () => {
  beforeEach(() => loginMock.mockReset());
  it("rejects invalid email and short password without calling login", async () => {
    render(<MemoryRouter><LoginPage /></MemoryRouter>);
    fireEvent.change(screen.getByPlaceholderText("you@business.pk"),
      { target: { value: "not-an-email" } });
    // password left empty
    fireEvent.click(screen.getByRole("button", { name: /log in/i }));
    expect(await screen.findByText("Enter a valid email address")).toBeTruthy();
    expect(await screen.findByText("Enter your password")).toBeTruthy();
    expect(loginMock).not.toHaveBeenCalled();
  });
  it("valid input calls login once", async () => {
    loginMock.mockResolvedValue("/app");
    render(<MemoryRouter><LoginPage /></MemoryRouter>);
    fireEvent.change(screen.getByPlaceholderText("you@business.pk"),
      { target: { value: "demo@hisabai.local" } });
    fireEvent.change(screen.getByPlaceholderText("••••••••"),
      { target: { value: "DemoPass123!" } });
    fireEvent.click(screen.getByRole("button", { name: /log in/i }));
    await waitFor(() => expect(loginMock).toHaveBeenCalledWith(
      "demo@hisabai.local", "DemoPass123!"));
  });
});

describe("approval card", () => {
  const approval: Approval = {
    id: "appr-1", action_type: "send_reminder", target_type: "reminder",
    target_id: "rem-1",
    proposed_payload: { customer_name: "Chenab Mart",
      invoice_number: "DEMO-INV-002", outstanding_amount: "50000.00",
      currency_code: "PKR" },
    status: "pending", decision_note: null, expires_at: null,
    decided_at: null, executed_at: null, execution_result: {},
    reminder: {
      id: "rem-1", customer_id: "c1", invoice_id: "i1",
      customer_name: "Chenab Mart", invoice_number: "DEMO-INV-002",
      outstanding_amount: "50000.00", currency_code: "PKR",
      language: "ur-roman", channel: "test", recipient: "0300-2222222",
      message_text: "Baqi raqam PKR 50,000.00 hai.", status: "pending_approval",
      provider: null, provider_message_id: null, simulated: false,
      delivery_label: "SIMULATED", failure_reason: null,
      approval_id: "appr-1", approval_status: "pending",
      sent_at: null, created_at: "2026-12-17T00:00:00Z",
    },
    created_at: "2026-12-17T00:00:00Z",
  };

  it("approve calls the API and shows the SIMULATED result", async () => {
    apiMock.mockReset();
    apiMock.mockResolvedValue({ ...approval, status: "executed",
      execution_result: { simulated: true, label: "SIMULATED" } });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter><ApprovalCard approval={approval} bizId="biz-1" /></MemoryRouter>
      </QueryClientProvider>);
    expect(screen.getByText(/Chenab Mart/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /approve & send/i }));
    await waitFor(() => expect(apiMock).toHaveBeenCalledWith(
      "/approvals/appr-1/approve",
      { method: "POST", body: JSON.stringify({}) }));
    expect(await screen.findByText(/SIMULATED send recorded/)).toBeTruthy();
  });
});
