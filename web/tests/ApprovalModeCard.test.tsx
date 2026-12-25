import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApprovalModeCard } from "../src/components/profile/ApprovalModeCard";
import { makeBot } from "./fixtures";

const setApprovalMock = vi.fn();
vi.mock("../src/api/bots", () => ({
  setApproval: (id: string, mode: string, topics: string[]) => setApprovalMock(id, mode, topics),
}));
afterEach(() => { cleanup(); setApprovalMock.mockReset(); window.localStorage.clear(); });

// The topic switches sit in the "Also ask first about" fold, closed until opened.
const openTopics = () => userEvent.click(screen.getByRole("button", { name: /^Also ask first about/ }));
const changing = () => within(screen.getByRole("group", { name: "Changing your things" }));

const approval = (mode: "ask" | "auto_edit" | "plan", ask_topics: string[] = []) =>
  ({ mode, ask_topics, locked_topics: ["posting"] }) as never;

describe("ApprovalModeCard: Permissions in plain words (2026-11-15)", () => {
  it("is titled Permissions and asks its questions in order", () => {
    render(<ApprovalModeCard bot={makeBot({ computer: "linux", approval: approval("auto_edit") })} onChange={vi.fn()} />);
    const card = screen.getByRole("region", { name: "Permissions" });
    const text = card.textContent ?? "";
    const order = ["Changing your things", "On websites", "Always asks", "Also ask first about"].map((w) => text.indexOf(w));
    expect(order.every((at) => at >= 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    expect(changing().getAllByRole("button").map((b) => b.textContent)).toEqual(["Ask me first", "Just do it", "Show me a plan"]);
  });

  it("always shows the fixed Always asks line, with no switch", () => {
    render(<ApprovalModeCard bot={makeBot({ approval: approval("auto_edit") })} onChange={vi.fn()} />);
    expect(screen.getByText("Paying by card, password and email changes, and anything in routines or from other "
      + "bots always wait for your OK, whatever you pick above.")).toBeInTheDocument();
    expect(screen.queryByRole("switch", { name: /Posting and sending/ })).not.toBeInTheDocument();
  });

  it("keeps the topic switches in a closed fold that shows how many are on", async () => {
    render(<ApprovalModeCard bot={makeBot({ approval: approval("auto_edit", ["money", "files"]) })} onChange={vi.fn()} />);
    expect(screen.queryByRole("switch", { name: "Money" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Also ask first about/ })).toHaveTextContent("2 on");
    await openTopics();
    expect(screen.getAllByRole("switch")).toHaveLength(11); // ten topics and Email (Google mail)
  });

  it("shows the bot's mode and saves a new one", async () => {
    const saved = makeBot({ approval: approval("plan") });
    setApprovalMock.mockResolvedValue(saved);
    const onChange = vi.fn();
    render(<ApprovalModeCard bot={makeBot({ approval: approval("ask") })} onChange={onChange} />);
    expect(changing().getByRole("button", { name: "Ask me first" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Every change waits for your OK on a card.")).toBeInTheDocument();
    await userEvent.click(changing().getByRole("button", { name: "Show me a plan" }));
    expect(setApprovalMock).toHaveBeenCalledWith("bot-1", "plan", []);
    expect(onChange).toHaveBeenCalledWith(saved);
  });

  it("a topic switch saves the topic list", async () => {
    setApprovalMock.mockResolvedValue(makeBot());
    render(<ApprovalModeCard bot={makeBot({ approval: approval("auto_edit", ["money"]) })} onChange={vi.fn()} />);
    await openTopics();
    expect(screen.getByRole("switch", { name: "Money" })).toHaveAttribute("aria-checked", "true");
    await userEvent.click(screen.getByRole("switch", { name: "Files" }));
    expect(setApprovalMock).toHaveBeenCalledWith("bot-1", "auto_edit", ["money", "files"]);
    await userEvent.click(screen.getByRole("switch", { name: "Money" }));
    expect(setApprovalMock).toHaveBeenLastCalledWith("bot-1", "auto_edit", []);
  });

  it("a failed save shows the error and keeps the old mode", async () => {
    const { ApiError } = await import("../src/api/client");
    setApprovalMock.mockRejectedValue(new ApiError(500, "The server is busy."));
    const onChange = vi.fn();
    render(<ApprovalModeCard bot={makeBot({ approval: approval("ask") })} onChange={onChange} />);
    await userEvent.click(changing().getByRole("button", { name: "Just do it" }));
    expect(await screen.findByText("The server is busy.")).toBeInTheDocument();
    expect(onChange).not.toHaveBeenCalled();
    expect(changing().getByRole("button", { name: "Ask me first" })).toHaveAttribute("aria-pressed", "true");
  });

  it("has a Programs switch, off by default, that saves the programs topic", async () => {
    setApprovalMock.mockResolvedValue(makeBot());
    render(<ApprovalModeCard bot={makeBot({ approval: approval("auto_edit") })} onChange={vi.fn()} />);
    await openTopics();
    const programs = screen.getByRole("switch", { name: "Programs" });
    expect(programs).toHaveAttribute("aria-checked", "false");
    await userEvent.click(programs);
    expect(setApprovalMock).toHaveBeenCalledWith("bot-1", "auto_edit", ["programs"]);
  });
});
