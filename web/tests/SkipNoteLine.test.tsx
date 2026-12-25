import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { SkipOut } from "../src/api/routineReview";
import { SkipNoteLine } from "../src/components/chat/SkipNoteLine";
import { MessageRow } from "../src/components/MessageRow";
import { makeMessage } from "./fixtures";

const api = { skipsByIds: vi.fn(), doSkip: vi.fn(), allowSkip: vi.fn(), dismissSkip: vi.fn() };
vi.mock("../src/api/routineReview", () => ({
  skipsByIds: (...a: unknown[]) => api.skipsByIds(...a),
  doSkip: (...a: unknown[]) => api.doSkip(...a),
  allowSkip: (...a: unknown[]) => api.allowSkip(...a),
  dismissSkip: (...a: unknown[]) => api.dismissSkip(...a),
}));
const live = { routineSkips: {} as Record<string, SkipOut> };
vi.mock("../src/hooks/useLiveStore", () => ({ useLiveState: () => live }));

afterEach(() => {
  cleanup();
  Object.values(api).forEach((mock) => mock.mockReset());
  live.routineSkips = {};
});

const TITLE = "Delete a task: “Buy milk”";
const TEXT = `Helper didn't run this, since it didn't fit what you asked: ${TITLE}`;
const SKIP: SkipOut = {
  id: "s1", bot_id: "bot-2", routine_id: null, run_id: "run-1", thread_id: "t-peer", state: "open", title: TITLE,
  rows: [], created_at: "2026-11-25T08:00:00+00:00", tainted: true, source: "handoff", chat_thread_id: "t-1",
  may_allow: false, can_do: true,
};
const BODY = JSON.stringify({ skip_id: "s1", title: TITLE, text: TEXT });
const note = (body = BODY) => makeMessage({ role: "activity", kind: "skip_note", body, tainted: true });

describe("SkipNoteLine", () => {
  it("shows the line, loads its skip and offers Do it · Dismiss with the web mark, and no Always for a handoff", async () => {
    api.skipsByIds.mockResolvedValue([SKIP]);
    render(<ul><SkipNoteLine message={note()} /></ul>);
    expect(screen.getByText(TEXT)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Do it" })).toBeInTheDocument();
    expect(api.skipsByIds).toHaveBeenCalledWith(["s1"]);
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Always for this routine" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "From a web page" })).toBeInTheDocument();
    expect(screen.getAllByText(new RegExp(TITLE))).toHaveLength(1);   // the title once, in the line
  });

  it("shows Always for a routine's own skip (may_allow)", async () => {
    api.skipsByIds.mockResolvedValue([{ ...SKIP, source: "routine", routine_id: "r1", may_allow: true }]);
    render(<ul><SkipNoteLine message={note()} /></ul>);
    expect(await screen.findByRole("button", { name: "Always for this routine" })).toBeInTheDocument();
  });

  it("the chips vanish once it is done or dismissed", async () => {
    api.skipsByIds.mockResolvedValue([SKIP]);
    api.doSkip.mockResolvedValue({ skip: { ...SKIP, state: "done" }, text: "" });
    render(<ul><SkipNoteLine message={note()} /></ul>);
    await userEvent.click(await screen.findByRole("button", { name: "Do it" }));
    expect(api.doSkip).toHaveBeenCalledWith("s1");
    await waitFor(() => expect(screen.queryByRole("button", { name: "Do it" })).not.toBeInTheDocument());
    expect(screen.getByText("Done")).toBeInTheDocument();
    cleanup();
    api.dismissSkip.mockResolvedValue({ ...SKIP, state: "dismissed" });
    render(<ul><SkipNoteLine message={note()} /></ul>);
    await userEvent.click(await screen.findByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Dismiss" })).not.toBeInTheDocument());
    expect(screen.getByText("Dismissed")).toBeInTheDocument();
  });

  it("a live frame from another screen closes the chips", async () => {
    api.skipsByIds.mockResolvedValue([SKIP]);
    live.routineSkips = { s1: { ...SKIP, state: "dismissed" } };
    render(<ul><SkipNoteLine message={note()} /></ul>);
    expect(await screen.findByText("Dismissed")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Do it" })).not.toBeInTheDocument();
  });

  it("a body that isn't its JSON shows as a quiet line with no chips", () => {
    render(<ul><SkipNoteLine message={note("not json")} /></ul>);
    expect(screen.getByText("not json")).toBeInTheDocument();
    expect(api.skipsByIds).not.toHaveBeenCalled();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("MessageRow draws a skip_note as this line", async () => {
    api.skipsByIds.mockResolvedValue([SKIP]);
    render(<ul><MessageRow message={note()} fallbackName="Helper" /></ul>);
    expect(screen.getByText(TEXT)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Do it" })).toBeInTheDocument();
  });
});
