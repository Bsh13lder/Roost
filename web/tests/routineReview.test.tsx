import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "../src/api/client";
import type { SkipOut } from "../src/api/routineReview";
import { SkipChips } from "../src/components/chat/SkipChips";
import { Allowances } from "../src/components/routines/Allowances";
import { SKIP_UNREADABLE } from "../src/components/chat/constants";
import { applyFrame, initialLiveState } from "../src/store/live";
import { askRows, blockedRows } from "../src/lib/myTurn";
import { makeBot } from "./fixtures";

const api = {
  skipsByIds: vi.fn(), doSkip: vi.fn(), allowSkip: vi.fn(), dismissSkip: vi.fn(),
  listAllowances: vi.fn(), removeAllowance: vi.fn(),
};
vi.mock("../src/api/routineReview", () => ({
  skipsByIds: (...a: unknown[]) => api.skipsByIds(...a),
  doSkip: (...a: unknown[]) => api.doSkip(...a),
  allowSkip: (...a: unknown[]) => api.allowSkip(...a),
  dismissSkip: (...a: unknown[]) => api.dismissSkip(...a),
  listAllowances: (...a: unknown[]) => api.listAllowances(...a),
  removeAllowance: (...a: unknown[]) => api.removeAllowance(...a),
}));
const live = { routineSkips: {} as Record<string, SkipOut>, routineVersion: { routines: 0 } };
vi.mock("../src/hooks/useLiveStore", () => ({ useLiveState: () => live }));

afterEach(() => {
  cleanup();
  Object.values(api).forEach((mock) => mock.mockReset());
  live.routineSkips = {};
  live.routineVersion = { routines: 0 };
});

const SKIP: SkipOut = {
  id: "s1", bot_id: "bot-1", routine_id: "r1", run_id: "run-1", thread_id: "t-log", state: "open",
  title: "Delete task “Old lead”", rows: [], created_at: "2026-11-24T08:00:00+00:00", tainted: true,
  source: "routine", chat_thread_id: null, may_allow: true, can_do: true,
};

describe("SkipChips under a Report", () => {
  it("shows each skipped change with the web mark and Do it · Always for this routine · Dismiss", async () => {
    api.skipsByIds.mockResolvedValue([SKIP]);
    render(<SkipChips skipIds={["s1"]} />);
    expect(await screen.findByText("Delete task “Old lead”")).toBeInTheDocument();
    expect(api.skipsByIds).toHaveBeenCalledWith(["s1"]);
    expect(screen.getByRole("button", { name: "From a web page" })).toBeInTheDocument();
    for (const name of ["Do it", "Always for this routine", "Dismiss"]) {
      expect(screen.getByRole("button", { name })).toBeInTheDocument();
    }
  });

  it("offers no Always on a skip the server says may not be allowed (a handoff's, or a click with no site)", async () => {
    api.skipsByIds.mockResolvedValue([{ ...SKIP, source: "handoff", may_allow: false }]);
    render(<SkipChips skipIds={["s1"]} />);
    expect(await screen.findByRole("button", { name: "Do it" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Always for this routine" })).not.toBeInTheDocument();
  });

  it("Do it calls its route and the chips vanish once it is done", async () => {
    api.skipsByIds.mockResolvedValue([SKIP]);
    api.doSkip.mockResolvedValue({ skip: { ...SKIP, state: "done" }, text: "" });
    render(<SkipChips skipIds={["s1"]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Do it" }));
    expect(api.doSkip).toHaveBeenCalledWith("s1");
    await waitFor(() => expect(screen.queryByRole("button", { name: "Do it" })).not.toBeInTheDocument());
    expect(screen.getByText("Done")).toBeInTheDocument();
  });

  it("Always for this routine calls allow, and Dismiss calls dismiss", async () => {
    api.skipsByIds.mockResolvedValue([SKIP, { ...SKIP, id: "s2", title: "Add expense" }]);
    api.allowSkip.mockResolvedValue({ skip: { ...SKIP, state: "done" }, text: "" });
    api.dismissSkip.mockResolvedValue({ ...SKIP, id: "s2", title: "Add expense", state: "dismissed" });
    render(<SkipChips skipIds={["s1", "s2"]} />);
    const always = await screen.findAllByRole("button", { name: "Always for this routine" });
    await userEvent.click(always[0]);
    expect(api.allowSkip).toHaveBeenCalledWith("s1");
    expect(await screen.findByText("Done")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(api.dismissSkip).toHaveBeenCalledWith("s2");
    await waitFor(() => expect(screen.queryByRole("button", { name: "Dismiss" })).not.toBeInTheDocument());
    expect(screen.getByText("Dismissed")).toBeInTheDocument();
  });

  it("says why a Do it did not run, from the server's text", async () => {
    api.skipsByIds.mockResolvedValue([SKIP]);
    api.doSkip.mockResolvedValue({ skip: { ...SKIP, state: "failed" }, text: "That note is already gone." });
    render(<SkipChips skipIds={["s1"]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Do it" }));
    expect(await screen.findByText("That note is already gone.")).toBeInTheDocument();
    expect(screen.getByText("Didn't run")).toBeInTheDocument();
  });

  it("says why an Always did not run, from the server's text", async () => {
    api.skipsByIds.mockResolvedValue([SKIP]);
    api.allowSkip.mockResolvedValue({ skip: { ...SKIP, state: "failed" }, text: "The page changed." });
    render(<SkipChips skipIds={["s1"]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Always for this routine" }));
    expect(await screen.findByText("The page changed.")).toBeInTheDocument();
  });

  it("a 409 loads the skips again", async () => {
    api.skipsByIds.mockResolvedValueOnce([SKIP]).mockResolvedValueOnce([{ ...SKIP, state: "dismissed" }]);
    api.doSkip.mockRejectedValue(new ApiError(409, "Already answered"));
    render(<SkipChips skipIds={["s1"]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Do it" }));
    await waitFor(() => expect(api.skipsByIds).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("Dismissed")).toBeInTheDocument();
  });

  it("a 422 says Roost couldn't read the change and keeps Dismiss", async () => {
    api.skipsByIds.mockResolvedValue([SKIP]);
    api.doSkip.mockRejectedValue(new ApiError(422, "x"));
    render(<SkipChips skipIds={["s1"]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Do it" }));
    expect(await screen.findByText(SKIP_UNREADABLE)).toBeInTheDocument();
    expect(SKIP_UNREADABLE).toBe("Roost couldn't read this change, so it can't run. Dismiss it.");
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
  });

  it("a skipped click shows what Do it would send, box by box, as plain text", async () => {
    const rows = [
      { key: "site", label: "Site", value: "whatsapp.test", truncated: false },
      { key: "button", label: "Button text", value: "Send", truncated: false },
      { key: "draft", label: "Type a message", value: "<b>Good morning</b> Francis", truncated: false },
      { key: "draft_2", label: "Subject", value: "Thursday", truncated: false },
      { key: "why", label: "Why you see this", value: "I wrote this text myself", truncated: false },
    ];
    api.skipsByIds.mockResolvedValue([{ ...SKIP, title: "Click 'Send'", rows }]);
    render(<SkipChips skipIds={["s1"]} />);
    expect(await screen.findByText("<b>Good morning</b> Francis")).toBeInTheDocument();
    expect(screen.getByText("Type a message:")).toBeInTheDocument();
    expect(screen.getByText("Thursday")).toBeInTheDocument();
    expect(screen.queryByText("whatsapp.test")).not.toBeInTheDocument();      // only what would be sent
    expect(screen.queryByText("I wrote this text myself")).not.toBeInTheDocument();
  });

  it("a skip that can't run shows its Not shown row and only Dismiss", async () => {
    const rows = [
      { key: "draft", label: "Message", value: "Hi", truncated: false },
      { key: "drafts_cut", label: "Not shown", value: "I typed into more boxes.", truncated: false },
    ];
    api.skipsByIds.mockResolvedValue([{ ...SKIP, rows, can_do: false, may_allow: false }]);
    render(<SkipChips skipIds={["s1"]} />);
    expect(await screen.findByText("I typed into more boxes.")).toBeInTheDocument();
    expect(screen.getByText("Not shown:")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Do it" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Always for this routine" })).not.toBeInTheDocument();
  });

  it("a 409 on Always says the server's words (a routine with no room for another allowance)", async () => {
    const full = "This routine already has 20 allowances. Remove one in the routine's editor, then try Always again, or use Do it.";
    api.skipsByIds.mockResolvedValue([SKIP]);
    api.allowSkip.mockRejectedValue(new ApiError(409, full));
    render(<SkipChips skipIds={["s1"]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Always for this routine" }));
    expect(await screen.findByText(full)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Do it" })).toBeInTheDocument();
  });

  it("a live routine_skip frame folds a skip answered on another screen", async () => {
    api.skipsByIds.mockResolvedValue([SKIP]);
    const view = render(<SkipChips skipIds={["s1"]} />);
    await screen.findByRole("button", { name: "Do it" });
    live.routineSkips = { s1: { ...SKIP, state: "done" } };
    act(() => view.rerender(<SkipChips skipIds={["s1"]} />));
    expect(screen.queryByRole("button", { name: "Do it" })).not.toBeInTheDocument();
    expect(screen.getByText("Done")).toBeInTheDocument();
  });
});

describe("the live store keeps routine_skip frames", () => {
  it("keeps the newest copy of each skip", () => {
    const state = applyFrame(initialLiveState(), { type: "routine_skip", seq: 3, skip: SKIP });
    expect(state.routineSkips).toEqual({ s1: SKIP });
    const done = applyFrame(state, { type: "routine_skip", seq: 4, skip: { ...SKIP, state: "done" } });
    expect(done.routineSkips.s1.state).toBe("done");
    expect(done.cursor).toBe(4);
  });
});

describe("Recently blocked rows", () => {
  const bots = { "bot-1": makeBot() };
  it("say '<Bot> skipped: <title> · <where>', newest first, for bots on the team", () => {
    const handoff = { ...SKIP, id: "s8", source: "handoff" as const, routine_id: null, created_at: "2026-11-25T08:00:00+00:00" };
    const room = { ...SKIP, id: "s7", source: "room" as const, routine_id: null, created_at: "2026-11-23T08:00:00+00:00" };
    const rows = blockedRows([SKIP, { ...SKIP, id: "s9", bot_id: "gone" }, room, handoff], bots, { r1: "Inbox sweep" });
    expect(rows.map((row) => [row.skip.id, row.text, row.to])).toEqual([
      ["s8", "Scout skipped: Delete task “Old lead” · Handoff", "/bots/bot-1"],
      ["s1", "Scout skipped: Delete task “Old lead” · Inbox sweep", "/bots/bot-1/routines/r1/log"],
      ["s7", "Scout skipped: Delete task “Old lead” · Room", "/bots/bot-1"],
    ]);
    const same = [{ ...SKIP, id: "a", source: "room" as const }, { ...SKIP, id: "b", source: "room" as const }];
    expect(blockedRows(same, bots, {}).map((row) => row.skip.id)).toEqual(["b", "a"]);
    expect(blockedRows([{ ...SKIP, title: "" }], bots, {})[0].text).toBe("Scout skipped: a change");
  });

  it("askRows no longer holds skips", () => {
    const question = { id: "q-1", bot_id: "bot-1", question: "Which bank?" };
    expect(askRows([question as never], [], bots).map((row) => row.key)).toEqual(["question-q-1"]);
  });
});

describe("Allowances in the routine editor", () => {
  it("lists each allowance in Roost's words and Remove calls DELETE", async () => {
    api.listAllowances.mockResolvedValue([
      { id: "a1", routine_id: "r1", words: "Allowed by you: delete a task", created_at: "x" },
    ]);
    api.removeAllowance.mockResolvedValue(undefined);
    render(<Allowances routineId="r1" />);
    expect(await screen.findByText("Allowed by you: delete a task")).toBeInTheDocument();
    expect(api.listAllowances).toHaveBeenCalledWith("r1");
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(api.removeAllowance).toHaveBeenCalledWith("r1", "a1"));
    await waitFor(() => expect(screen.queryByText("Allowed by you: delete a task")).not.toBeInTheDocument());
  });

  it("shows nothing when the routine has no allowance", async () => {
    api.listAllowances.mockResolvedValue([]);
    const { container } = render(<Allowances routineId="r1" />);
    await waitFor(() => expect(api.listAllowances).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("a failed Remove says why", async () => {
    api.listAllowances.mockResolvedValue([{ id: "a1", routine_id: "r1", words: "Allowed by you: add a task", created_at: "x" }]);
    api.removeAllowance.mockRejectedValue(new ApiError(500, "Roost couldn't remove it"));
    render(<Allowances routineId="r1" />);
    await userEvent.click(await screen.findByRole("button", { name: "Remove" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Roost couldn't remove it");
  });

  it("a Remove of an allowance already gone drops the row and reloads, with no error", async () => {
    api.listAllowances
      .mockResolvedValueOnce([
        { id: "a1", routine_id: "r1", words: "Allowed by you: add a task", created_at: "x" },
        { id: "a2", routine_id: "r1", words: "Allowed by you: delete a note", created_at: "x" },
      ])
      .mockResolvedValue([{ id: "a2", routine_id: "r1", words: "Allowed by you: delete a note", created_at: "x" }]);
    api.removeAllowance.mockRejectedValue(new ApiError(404, "Allowance not found"));
    render(<Allowances routineId="r1" />);
    await screen.findByText("Allowed by you: add a task");
    await userEvent.click(screen.getAllByRole("button", { name: "Remove" })[0]);
    await waitFor(() => expect(screen.queryByText("Allowed by you: add a task")).not.toBeInTheDocument());
    await waitFor(() => expect(api.listAllowances).toHaveBeenCalledTimes(2));
    expect(screen.getByText("Allowed by you: delete a note")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
