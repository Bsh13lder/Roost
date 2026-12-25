import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { Brain } from "../src/pages/Brain";
import type { BrainDecisionOut, BrainMemoryOut } from "../src/api/brain";
import type { QuestionOut } from "../src/api/questions";
import type { SkillOut } from "../src/api/skills";
import type { HubRoutineOut } from "../src/api/routines";
import { initialLiveState } from "../src/store/live";
import { makeBot } from "./fixtures";
import { routine } from "./routineFixtures";

const api = {
  listBrainMemories: vi.fn(), listBrainDecisions: vi.fn(), forgetMemory: vi.fn(), updateMemory: vi.fn(),
  listSkills: vi.fn(), setSkillOn: vi.fn(), listQuestions: vi.fn(), listAllRoutines: vi.fn(), listRecentRuns: vi.fn(),
  listRoutineTemplates: vi.fn(),
};
vi.mock("../src/api/brain", () => ({
  listBrainMemories: (...a: unknown[]) => api.listBrainMemories(...a),
  listBrainDecisions: (...a: unknown[]) => api.listBrainDecisions(...a),
}));
vi.mock("../src/api/memories", () => ({
  forgetMemory: (...a: unknown[]) => api.forgetMemory(...a), updateMemory: (...a: unknown[]) => api.updateMemory(...a),
}));
vi.mock("../src/api/skills", () => ({
  listSkills: (...a: unknown[]) => api.listSkills(...a), setSkillOn: (...a: unknown[]) => api.setSkillOn(...a),
}));
vi.mock("../src/api/questions", () => ({
  listQuestions: (...a: unknown[]) => api.listQuestions(...a), answerQuestion: vi.fn(), dismissQuestion: vi.fn(),
}));
vi.mock("../src/api/routines", () => ({
  listAllRoutines: () => api.listAllRoutines(), listRecentRuns: (n: number) => api.listRecentRuns(n),
  listRoutineTemplates: () => api.listRoutineTemplates(), addTemplate: vi.fn(), patchRoutine: vi.fn(),
  runRoutineNow: vi.fn(), deleteRoutine: vi.fn(),
}));
const chief = makeBot({ id: "bot-9", name: "Chief", is_primary: true });
const scout = makeBot({ id: "bot-1", name: "Scout" });
const quill = makeBot({ id: "bot-2", name: "Quill" });
vi.mock("../src/hooks/useLiveStore", () => ({
  useLiveState: () => ({ ...initialLiveState(), bots: { "bot-1": scout, "bot-2": quill, "bot-9": chief } }),
}));

const memory = (over: Partial<BrainMemoryOut> = {}): BrainMemoryOut => ({
  id: "m-1", bot_id: null, bot_name: null, kind: "about_you", text: "Ana likes orchids", source: "user", importance: 3,
  pinned: false, tainted: false, created_at: "2026-11-01T10:00:00Z", updated_at: "2026-11-01T10:00:00Z",
  last_recalled_at: null, archived_at: null, ...over,
});
const skill = (over: Partial<SkillOut> = {}): SkillOut => ({
  id: "s-1", name: "Book a table", use_when: "You book a restaurant", body: "1. Call.", origin: "bot", tainted: false,
  created_by_bot: "bot-1", revision: 1, created_at: "x", updated_at: "x", ...over,
});
const decision = (over: Partial<BrainDecisionOut> = {}): BrainDecisionOut => ({
  id: "d-1", bot_id: "bot-2", bot_name: "Quill", question: "Which tone?", answer: "Warm",
  decided_at: "2026-10-22T12:19:00Z", tainted: false, ...over,
});
const question = (over: Partial<QuestionOut> = {}): QuestionOut => ({
  id: "q-1", bot_id: "bot-1", bot_name: "Scout", routine_id: null, question: "Daily or weekly?", default_choice: "weekly",
  why: null, answer: null, tainted: false, state: "open", created_at: "2026-10-21T08:00:00Z", answered_at: null, ...over,
});
const hubRoutine = (over: Partial<HubRoutineOut> = {}): HubRoutineOut => ({
  ...routine(), bot_id: "bot-1", bot_name: "Scout", next_run_madrid: null, last_note: null, last_finished_at: null, ...over,
});

function Where() {
  const { search } = useLocation();
  return <p data-testid="where">{search}</p>;
}
const view = (path = "/brain") => render(<MemoryRouter initialEntries={[path]}><Brain /><Where /></MemoryRouter>);

beforeEach(() => {
  api.listBrainMemories.mockResolvedValue({
    memories: [memory(), memory({ id: "m-2", bot_id: "bot-1", bot_name: "Scout", kind: "fact", text: "Checks prices" })],
    total: 2, limit: 50, offset: 0,
  });
  api.listBrainDecisions.mockResolvedValue([decision()]);
  api.forgetMemory.mockResolvedValue(undefined);
  api.listSkills.mockResolvedValue([skill()]);
  api.listQuestions.mockResolvedValue([question()]);
  api.listAllRoutines.mockResolvedValue([hubRoutine(), hubRoutine({ id: "r-2", name: "Diary", bot_id: "bot-2", bot_name: "Quill" })]);
  api.listRecentRuns.mockResolvedValue([]);
  api.listRoutineTemplates.mockResolvedValue([]);
});
afterEach(() => { cleanup(); Object.values(api).forEach((mock) => mock.mockReset()); });

describe("Bot brain", () => {
  it("opens on Skills for every bot: no switch, and each skill a bot made names it", async () => {
    view();
    expect(screen.getByRole("heading", { name: "Bot brain" })).toBeInTheDocument();
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(
      ["Skills", "Memories", "Routines", "Decisions", "Questions"]);
    expect(await screen.findByText("Book a table")).toBeInTheDocument();
    expect(screen.getByText("Scout")).toBeInTheDocument();
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
    expect(api.listSkills).toHaveBeenCalledWith(undefined);
  });

  it("one bot picked shows its switch for each skill", async () => {
    view("/brain?tab=skills&bot=bot-1");
    expect(await screen.findByRole("switch", { name: /Book a table/ })).toBeInTheDocument();
    expect(api.listSkills).toHaveBeenCalledWith("bot-1");
  });

  it("lists memories with the bot each belongs to and searches by words", async () => {
    view("/brain?tab=memories");
    expect(await screen.findByText("Ana likes orchids")).toBeInTheDocument();
    expect(screen.getByText("About you", { selector: ".bot-chip" })).toBeInTheDocument();
    expect(screen.getByText("Scout", { selector: ".bot-chip" })).toBeInTheDocument();
    expect(api.listBrainMemories).toHaveBeenCalledWith({ botId: undefined, q: "", faded: false, limit: 50 });
    await userEvent.type(screen.getByRole("searchbox", { name: "Search memories" }), "orchid");
    await waitFor(() => expect(api.listBrainMemories).toHaveBeenLastCalledWith(
      { botId: undefined, q: "orchid", faded: false, limit: 50 }));
  });

  it("says so in plain words when nothing matches, and offers more when there is more", async () => {
    api.listBrainMemories.mockResolvedValue({ memories: [], total: 0, limit: 50, offset: 0 });
    view("/brain?tab=memories");
    expect(await screen.findByText(/No memories yet/)).toBeInTheDocument();
    cleanup();
    api.listBrainMemories.mockResolvedValue({ memories: [memory()], total: 3, limit: 50, offset: 0 });
    view("/brain?tab=memories");
    await userEvent.click(await screen.findByRole("button", { name: "Show more (2 left)" }));
    await waitFor(() => expect(api.listBrainMemories).toHaveBeenLastCalledWith(
      { botId: undefined, q: "", faded: false, limit: 100 }));
  });

  it("lists decisions across bots, and Forget removes one", async () => {
    view("/brain?tab=decisions");
    expect(await screen.findByText("Which tone?")).toBeInTheDocument();
    expect(screen.getByText("Quill", { selector: ".bot-chip" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Forget" }));
    expect(api.forgetMemory).toHaveBeenCalledWith("d-1");
    await waitFor(() => expect(screen.queryByText("Which tone?")).not.toBeInTheDocument());
    expect(screen.getByText(/No decisions yet/)).toBeInTheDocument();
  });

  it("lists every bot's open questions with the bot that asked, or says there are none", async () => {
    view("/brain?tab=questions");
    expect(await screen.findByText("Daily or weekly?")).toBeInTheDocument();
    expect(screen.getByText("Scout", { selector: ".bot-chip" })).toBeInTheDocument();
    expect(api.listQuestions).toHaveBeenCalledWith(undefined);
    cleanup();
    api.listQuestions.mockResolvedValue([]);
    view("/brain?tab=questions");
    expect(await screen.findByText(/No open questions/)).toBeInTheDocument();
  });

  it("the routines tab keeps the picked bot's routines", async () => {
    view("/brain?tab=routines&bot=bot-2");
    expect(await screen.findByText("Diary")).toBeInTheDocument();
    expect(screen.queryByText("Morning digest")).not.toBeInTheDocument();
  });

  it("the bot filter lists the main bot first and keeps the choice in the address", async () => {
    view("/brain?tab=decisions");
    await screen.findByText("Which tone?");
    await userEvent.click(screen.getByRole("combobox", { name: "Show bot" }));
    const options = await screen.findAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual(["All bots", "Chief", "Quill", "Scout"]);
    await userEvent.click(within(options[2]).getByText("Quill"));
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("?tab=decisions&bot=bot-2"));
    expect(api.listBrainDecisions).toHaveBeenLastCalledWith("bot-2");
  });

  it("switching tabs keeps the tab in the address; an unknown bot reads as All bots", async () => {
    view("/brain?bot=nobody");
    await userEvent.click(screen.getByRole("tab", { name: "Questions" }));
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("?tab=questions"));
    expect(api.listQuestions).toHaveBeenCalledWith(undefined);
  });
});
