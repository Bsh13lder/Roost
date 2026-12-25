import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ApiError } from "../src/api/client";
import type { SkipOut } from "../src/api/routineReview";
import { RecentlyBlocked } from "../src/components/home/RecentlyBlocked";
import { blockedRows } from "../src/lib/myTurn";
import { makeBot } from "./fixtures";

const api = { doSkip: vi.fn(), allowSkip: vi.fn(), dismissSkip: vi.fn() };
vi.mock("../src/api/routineReview", () => ({
  doSkip: (...a: unknown[]) => api.doSkip(...a),
  allowSkip: (...a: unknown[]) => api.allowSkip(...a),
  dismissSkip: (...a: unknown[]) => api.dismissSkip(...a),
}));

afterEach(() => { cleanup(); Object.values(api).forEach((mock) => mock.mockReset()); });

const SKIP: SkipOut = {
  id: "s1", bot_id: "bot-1", routine_id: "r1", run_id: "run-1", thread_id: "t-log", state: "open",
  title: "Delete task “Old lead”", rows: [], created_at: "2026-11-24T08:00:00+00:00", tainted: true,
  source: "routine", chat_thread_id: null, may_allow: true, can_do: true,
};
const HANDOFF: SkipOut = { ...SKIP, id: "s2", source: "handoff", routine_id: null, may_allow: false, title: "Add expense" };
const ROOM: SkipOut = { ...SKIP, id: "s3", source: "room", routine_id: null, may_allow: false, title: "Delete note" };

function show(reload = vi.fn()) {
  const rows = blockedRows([SKIP, HANDOFF, ROOM], { "bot-1": makeBot() }, { r1: "Inbox sweep" });
  render(<MemoryRouter><RecentlyBlocked rows={rows} reload={reload} /></MemoryRouter>);
  return reload;
}

describe("Recently blocked", () => {
  it("shows each source's words under its own title with the web mark", () => {
    show();
    const section = screen.getByRole("region", { name: "Recently blocked" });
    for (const line of [
      "Scout skipped: Delete task “Old lead” · Inbox sweep", "Scout skipped: Add expense · Handoff",
      "Scout skipped: Delete note · Room",
    ]) expect(within(section).getByRole("link", { name: line })).toBeInTheDocument();
    expect(within(section).getAllByRole("button", { name: "From a web page" })).toHaveLength(3);
  });

  it("marks only a row whose skip is tainted", () => {
    const rows = blockedRows([SKIP, { ...HANDOFF, tainted: false }], { "bot-1": makeBot() }, { r1: "Inbox sweep" });
    render(<MemoryRouter><RecentlyBlocked rows={rows} reload={vi.fn()} /></MemoryRouter>);
    expect(screen.getAllByRole("button", { name: "From a web page" })).toHaveLength(1);
  });

  it("reloads the list after a successful answer", async () => {
    api.doSkip.mockResolvedValue({ skip: { ...HANDOFF, state: "done" }, text: "" });
    const reload = show();
    await userEvent.click(screen.getAllByRole("button", { name: "Do it" })[1]);
    await vi.waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
  });

  it("offers Always only on a routine's row", () => {
    show();
    expect(screen.getAllByRole("button", { name: "Do it" })).toHaveLength(3);
    expect(screen.getAllByRole("button", { name: "Dismiss" })).toHaveLength(3);
    expect(screen.getAllByRole("button", { name: "Always for this routine" })).toHaveLength(1);
  });

  it("draws nothing when nothing was blocked", () => {
    render(<MemoryRouter><RecentlyBlocked rows={[]} reload={vi.fn()} /></MemoryRouter>);
    expect(screen.queryByRole("region", { name: "Recently blocked" })).not.toBeInTheDocument();
  });

  it("Do it calls /do for that skip", async () => {
    api.doSkip.mockResolvedValue({ skip: { ...HANDOFF, state: "done" }, text: "" });
    show();
    const row = screen.getByRole("link", { name: /Add expense/ }).closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Do it" }));
    expect(api.doSkip).toHaveBeenCalledWith("s2");
  });

  it("says why a Do it did not run, under the list", async () => {
    api.doSkip.mockResolvedValue({ skip: { ...HANDOFF, state: "failed" }, text: "That note is already gone." });
    show();
    const row = screen.getByRole("link", { name: /Add expense/ }).closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Do it" }));
    expect(await screen.findByText("That note is already gone.")).toBeInTheDocument();
  });

  it("shows a skipped click's message and offers only Dismiss when it can't run", () => {
    const rows = [
      { key: "draft", label: "Message", value: "See you Thursday", truncated: false },
      { key: "drafts_cut", label: "Not shown", value: "More text was typed.", truncated: false },
    ];
    const blocked = blockedRows([{ ...SKIP, rows, can_do: false, may_allow: false }], { "bot-1": makeBot() },
      { r1: "Inbox sweep" });
    render(<MemoryRouter><RecentlyBlocked rows={blocked} reload={vi.fn()} /></MemoryRouter>);
    expect(screen.getByText("See you Thursday")).toBeInTheDocument();
    expect(screen.getByText("More text was typed.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Do it" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
  });

  it("a 409 says the server's words too", async () => {
    api.allowSkip.mockRejectedValue(new ApiError(409, "This routine already has 20 allowances."));
    show();
    await userEvent.click(screen.getByRole("button", { name: "Always for this routine" }));
    expect(await screen.findByText("This routine already has 20 allowances.")).toBeInTheDocument();
  });

  it("a 409 reloads the list", async () => {
    api.doSkip.mockRejectedValue(new ApiError(409, "Already answered"));
    const reload = show();
    await userEvent.click(screen.getAllByRole("button", { name: "Do it" })[0]);
    await vi.waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
  });
});
