import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ApprovalCard } from "../src/components/approvals/ApprovalCard";
import { SpendLimitGroup } from "../src/components/settings/SpendLimitGroup";
import { ApprovalModeCard } from "../src/components/profile/ApprovalModeCard";
import { MessageRow } from "../src/components/MessageRow";
import { ApiError } from "../src/api/client";
import { currencyOf, readUpTo } from "../src/components/approvals/PurchaseFields";
import { makeApprovalCard, makeBot, makeMessage, makeStep } from "./fixtures";

const answerMock = vi.fn();
vi.mock("../src/api/approvals", () => ({
  answerApproval: (id: string, answer: string, extra?: unknown) => answerMock(id, answer, extra),
  getApproval: () => new Promise(() => undefined),   // the button's picture never loads here
}));
vi.mock("../src/api/bots", () => ({ setApproval: vi.fn() }));

const LIMIT_PATH = "/api/purchases/limit";
const fetchMock = vi.fn();
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
// The limit route as a tiny fake: GET says `limit`, PUT stores what it was sent (or answers `refusal`).
function fakeLimit(limit: number, refusal?: string) {
  let stored = limit;
  fetchMock.mockImplementation((path: string, init?: RequestInit) => {
    if (path !== LIMIT_PATH) return Promise.resolve(json(404, { detail: "Not found" }));
    if (init?.method === "PUT") {
      if (refusal) return Promise.resolve(json(422, { detail: refusal }));
      stored = (JSON.parse(String(init.body)) as { limit: number }).limit;
    }
    return Promise.resolve(json(200, { limit: stored }));
  });
}
const puts = () => fetchMock.mock.calls.filter(([, init]) => (init as RequestInit | undefined)?.method === "PUT");

beforeEach(() => { vi.stubGlobal("fetch", fetchMock); fakeLimit(50); });
afterEach(() => { cleanup(); answerMock.mockReset(); fetchMock.mockReset(); vi.unstubAllGlobals(); });

const BUY_STEP = { ...makeStep(), tool: "click", title: "Buy 10 credits on shop.test", floor: "spend" };
const purchaseCard = (purchase: { host: string; amount: string; up_to: number | null; carries?: boolean }) =>
  makeApprovalCard({ steps: [BUY_STEP], purchase });

describe("Settings: Spend limit", () => {
  it("loads the limit and saves a new one", async () => {
    const user = userEvent.setup();
    render(<SpendLimitGroup open />);
    expect(screen.getByRole("region", { name: "Spend limit" })).toBeInTheDocument();
    const field = await screen.findByRole("textbox", { name: "Spend limit" }) as HTMLInputElement;
    await waitFor(() => expect(field.value).toBe("50"));
    await user.clear(field);
    await user.type(field, "20");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(JSON.parse(String((puts()[0][1] as RequestInit).body))).toEqual({ limit: 20 });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument());
    expect(field.value).toBe("20");
  });

  it("says the server's refusal and keeps what you typed", async () => {
    fakeLimit(50, "The spend limit must be between 0 and 100000.");
    const user = userEvent.setup();
    render(<SpendLimitGroup open />);
    const field = await screen.findByRole("textbox", { name: "Spend limit" }) as HTMLInputElement;
    await waitFor(() => expect(field.value).toBe("50"));
    await user.clear(field);
    await user.type(field, "999999");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The spend limit must be between 0 and 100000.");
    expect(field.value).toBe("999999");
  });

  it("refuses words without asking the server", async () => {
    const user = userEvent.setup();
    render(<SpendLimitGroup open />);
    const field = await screen.findByRole("textbox", { name: "Spend limit" }) as HTMLInputElement;
    await waitFor(() => expect(field.value).toBe("50"));
    await user.clear(field);
    await user.type(field, "lots");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Type a number");
    expect(puts()).toHaveLength(0);
  });

  it("says so when the limit can't be loaded", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(json(500, { detail: "Roost had a problem." })));
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    render(<SpendLimitGroup open />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Roost had a problem.");
  });
});

describe("The Purchase card", () => {
  it("shows the site, the amount and Up to, and Allow sends the edited Up to", async () => {
    const card = purchaseCard({ host: "shop.test", amount: "€12", up_to: 12 });
    answerMock.mockResolvedValue({ ...card, state: "approved", closed_at: "x" });
    const user = userEvent.setup();
    render(<ApprovalCard card={card} />);
    const group = screen.getByRole("group", { name: "Purchase card" });
    expect(group).toHaveTextContent("shop.test");
    expect(group).toHaveTextContent("€12");
    const upTo = screen.getByRole("textbox", { name: "Up to" }) as HTMLInputElement;
    expect(upTo.value).toBe("12");
    expect(screen.getByTestId("purchase-currency")).toHaveTextContent("€");
    await user.clear(upTo);
    await user.type(upTo, "30");
    await user.click(screen.getByRole("button", { name: "Allow" }));
    expect(answerMock).toHaveBeenCalledWith("card-a", "yes", { up_to: 30 });
    expect(await screen.findByText("You said yes: Buy 10 credits on shop.test")).toBeInTheDocument();
  });

  it("says Amount not shown when the page's amount wasn't read", async () => {
    const card = purchaseCard({ host: "shop.test", amount: "", up_to: null });
    answerMock.mockResolvedValue({ ...card, state: "approved", closed_at: "x" });
    render(<ApprovalCard card={card} />);
    expect(screen.getByText("Amount not shown")).toBeInTheDocument();
    expect((screen.getByRole("textbox", { name: "Up to" }) as HTMLInputElement).value).toBe("");
    await userEvent.click(screen.getByRole("button", { name: "Allow" }));
    expect(answerMock).toHaveBeenCalledWith("card-a", "yes", undefined);   // no Up to typed: the server's default
  });

  it("Don't allow answers no, with no Up to", async () => {
    const card = purchaseCard({ host: "shop.test", amount: "$12.00", up_to: 12 });
    answerMock.mockResolvedValue({ ...card, state: "declined", closed_at: "x" });
    render(<ApprovalCard card={card} />);
    await userEvent.click(screen.getByRole("button", { name: "Don't allow" }));
    expect(answerMock).toHaveBeenCalledWith("card-a", "no", undefined);
  });

  it("a refused Up to (422) is said on the card, which stays open", async () => {
    answerMock.mockRejectedValue(new ApiError(422, "Up to can't be less than the amount.", null));
    const user = userEvent.setup();
    render(<ApprovalCard card={purchaseCard({ host: "shop.test", amount: "€12", up_to: 12 })} />);
    const upTo = screen.getByRole("textbox", { name: "Up to" });
    await user.clear(upTo);
    await user.type(upTo, "5");
    await user.click(screen.getByRole("button", { name: "Allow" }));
    expect(await screen.findByText("Up to can't be less than the amount.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Allow" })).toBeEnabled();
    expect(screen.getByRole("textbox", { name: "Up to" })).toBeInTheDocument();
  });

  it("an Up to that is not a number is refused on the card, and nothing is sent", async () => {
    const user = userEvent.setup();
    render(<ApprovalCard card={purchaseCard({ host: "shop.test", amount: "€12", up_to: 12 })} />);
    const upTo = screen.getByRole("textbox", { name: "Up to" });
    await user.clear(upTo);
    await user.type(upTo, "plenty");
    await user.click(screen.getByRole("button", { name: "Allow" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Type a number");
    expect(answerMock).not.toHaveBeenCalled();
  });

  it("a card whose Allow carries nothing (a routine's) shows the site and amount but no Up to", async () => {
    const card = purchaseCard({ host: "shop.test", amount: "€12", up_to: 12, carries: false });
    answerMock.mockResolvedValue({ ...card, state: "approved", closed_at: "x" });
    render(<ApprovalCard card={card} />);
    const group = screen.getByRole("group", { name: "Purchase card" });
    expect(group).toHaveTextContent("shop.test");
    expect(group).toHaveTextContent("€12");
    expect(screen.queryByRole("textbox", { name: "Up to" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Allow" }));
    expect(answerMock).toHaveBeenCalledWith("card-a", "yes", undefined);
  });

  it("a card that is not a purchase is unchanged", async () => {
    const card = makeApprovalCard({ purchase: null });
    answerMock.mockResolvedValue({ ...card, state: "approved", closed_at: "x" });
    render(<ApprovalCard card={card} />);
    expect(screen.getByRole("group", { name: "Needs your OK" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Up to" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Allow" }));
    expect(answerMock).toHaveBeenCalledWith("card-a", "yes", undefined);
  });

  it("reads the currency as the page wrote it, and Up to with a comma or a dot", () => {
    expect(currencyOf("€12")).toEqual({ sign: "€", before: true });
    expect(currencyOf("1.234,56 €")).toEqual({ sign: "€", before: false });
    expect(currencyOf("12 USD")).toEqual({ sign: "USD", before: false });
    expect(currencyOf("")).toBeNull();
    expect(readUpTo("30")).toBe(30);
    expect(readUpTo(" 12,5 ")).toBe(12.5);
    expect(readUpTo("")).toBeNull();
    expect(Number.isNaN(readUpTo("plenty"))).toBe(true);
    expect(Number.isNaN(readUpTo("-3"))).toBe(true);
  });
});

describe("Permissions: the buying line", () => {
  const ON_YOUR_WORD = "In your chat, a purchase you ask for runs if it costs up to €50; above that it asks once.";
  const ALWAYS = "Always asks before buying.";
  const approval = (mode: string, ask_topics: string[] = []) => ({ mode, ask_topics, locked_topics: ["posting"] }) as never;
  const show = (over: Parameters<typeof makeBot>[0]) => render(<ApprovalModeCard bot={makeBot(over)} onChange={vi.fn()} />);

  it("says when a purchase runs on your word: Just do it, a Linux computer, websites not on Ask me first", async () => {
    show({ computer: "linux", approval: approval("auto_edit") });
    expect(await screen.findByText(ON_YOUR_WORD)).toBeInTheDocument();
    expect(screen.queryByText(ALWAYS)).not.toBeInTheDocument();
  });

  it("says it always asks when the limit is 0", async () => {
    fakeLimit(0);
    show({ computer: "linux", approval: approval("auto_edit") });
    expect(await screen.findByText(ALWAYS)).toBeInTheDocument();
    expect(screen.queryByText(/a purchase you ask for/)).not.toBeInTheDocument();
  });

  it.each([
    ["Ask me first", { computer: "linux", approval: approval("ask") }],
    ["Show me a plan", { computer: "linux", approval: approval("plan") }],
    ["On websites: Ask me first", { computer: "linux", approval: approval("auto_edit", ["browsing"]) }],
    ["a Mac Brave bot", { computer: "mac_brave", approval: approval("auto_edit") }],
  ] as const)("says it always asks for %s", async (_name, over) => {
    show(over as never);
    expect(await screen.findByText(ALWAYS)).toBeInTheDocument();
    expect(screen.queryByText(/a purchase you ask for/)).not.toBeInTheDocument();
  });

  it("shows the new limit after it is saved in Settings, with no reload", async () => {
    const user = userEvent.setup();
    show({ computer: "linux", approval: approval("auto_edit") });
    render(<SpendLimitGroup open />);
    expect(await screen.findByText(ON_YOUR_WORD)).toBeInTheDocument();
    const field = await screen.findByRole("textbox", { name: "Spend limit" }) as HTMLInputElement;
    await waitFor(() => expect(field.value).toBe("50"));
    await user.clear(field);
    await user.type(field, "20");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(ON_YOUR_WORD.replace("€50", "€20"))).toBeInTheDocument();
  });

  it("leaves the line out, with no console noise, when the limit can't be read", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    warn.mockClear();   // an earlier test's spy on console.warn is this same one
    fetchMock.mockRejectedValue(new TypeError("offline"));
    show({ computer: "linux", approval: approval("auto_edit") });
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    await Promise.resolve();
    expect(screen.queryByText(/buying|purchase you ask for/)).not.toBeInTheDocument();
    expect(warn).not.toHaveBeenCalled();
    warn.mockRestore();
  });
});

describe("The bought line", () => {
  it("draws a purchase_line as one quiet line, no bubble", () => {
    const body = "Bought on shop.test · €12 · on your word";
    const message = makeMessage({ role: "system", kind: "purchase_line", body });
    const { container } = render(
      <MemoryRouter><ul><MessageRow message={message} runStart fallbackName="Scout" team={[makeBot()]} /></ul></MemoryRouter>,
    );
    expect(container.querySelector("li")).toHaveClass("message--notice", "message--notice-purchase_line");
    expect(container.querySelector(".message__content")).toBeNull();
    expect(screen.getByText(body)).toBeInTheDocument();
  });
});
