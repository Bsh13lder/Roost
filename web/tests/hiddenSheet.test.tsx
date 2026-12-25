// What was hidden and Hide a name… (Private names Task 9).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { HiddenSheet } from "../src/components/chat/HiddenSheet";
import { BotMenu } from "../src/components/BotMenu";
import { makeBot } from "./fixtures";

const api = { hidden: vi.fn(), add: vi.fn() };
vi.mock("../src/api/privacy", () => ({
  listHidden: (id: string) => api.hidden(id),
  addPrivateName: (b: unknown) => api.add(b),
  editPrivateName: vi.fn(),
}));

const ROWS = [
  { placeholder: "⟦person 1⟧", kind: "person", value: "María López", listed: true },
  { placeholder: "⟦person 2⟧", kind: "person", value: "Pedro Gil", listed: false },
];

afterEach(() => { cleanup(); Object.values(api).forEach((m) => m.mockReset()); });

describe("What was hidden", () => {
  it("lists placeholders with their values; only a found name offers Always hide, which posts it", async () => {
    api.hidden.mockResolvedValue(ROWS);
    api.add.mockResolvedValue({ id: "n", kind: "person", name: "Pedro Gil", variants: [] });
    render(<HiddenSheet threadId="t1" open onOpenChange={vi.fn()} />);
    expect(await screen.findByText("⟦person 1⟧ → María López")).toBeInTheDocument();
    expect(api.hidden).toHaveBeenCalledWith("t1");
    expect(screen.getAllByRole("button", { name: "Always hide" })).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Always hide" }));
    expect(api.add).toHaveBeenCalledWith({ kind: "person", name: "Pedro Gil", variants: [] });
    expect(screen.queryByRole("button", { name: "Always hide" })).toBeNull();
  });

  it("says so when nothing was hidden", async () => {
    api.hidden.mockResolvedValue([]);
    render(<HiddenSheet threadId="t1" open onOpenChange={vi.fn()} />);
    expect(await screen.findByText("Nothing was hidden in this chat.")).toBeInTheDocument();
  });
});

describe("the chat's ⋯ menu", () => {
  it("offers What was hidden and Hide a name… when given", async () => {
    const onHidden = vi.fn();
    const onHideName = vi.fn();
    render(<MemoryRouter><BotMenu bot={makeBot({ name: "Scout" })} onChange={vi.fn()} onError={vi.fn()}
      onHidden={onHidden} onHideName={onHideName} /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: "Scout menu" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "What was hidden" }));
    expect(onHidden).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Scout menu" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Hide a name…" }));
    expect(onHideName).toHaveBeenCalled();
    expect(within(document.body).queryByRole("dialog")).toBeNull();
  });
});
