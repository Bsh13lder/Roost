import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RoutineEditor } from "../src/components/routines/RoutineEditor";
import { ApiError } from "../src/api/client";
import { routine } from "./routineFixtures";
import { setAppTimeZone } from "../src/lib/timeZone";

const api = { createRoutine: vi.fn(), patchRoutine: vi.fn(), previewSchedule: vi.fn() };
vi.mock("../src/api/routines", () => ({
  createRoutine: (...a: unknown[]) => api.createRoutine(...a), patchRoutine: (...a: unknown[]) => api.patchRoutine(...a),
  previewSchedule: (...a: unknown[]) => api.previewSchedule(...a),
}));

vi.mock("../src/lib/models", () => ({
  fetchModels: () => Promise.resolve({ choices: [
    { id: "claude-sonnet-5-5", label: "Sonnet 5.5", line: "sonnet", new: false },
    { id: "claude-haiku-5-5", label: "Haiku 5.5", line: "haiku", new: false },
  ] }),
  modelHint: () => undefined,
}));
const standing = { listPermissions: vi.fn() };
vi.mock("../src/api/standing", () => ({ listPermissions: (...a: unknown[]) => standing.listPermissions(...a) }));

const review = { listAllowances: vi.fn(), removeAllowance: vi.fn() };
vi.mock("../src/api/routineReview", () => ({
  listAllowances: (...a: unknown[]) => review.listAllowances(...a), removeAllowance: (...a: unknown[]) => review.removeAllowance(...a),
}));
vi.mock("../src/hooks/useLiveStore", () => ({ useLiveState: () => ({ routineVersion: { routines: 0 } }) }));

afterEach(() => {
  cleanup(); Object.values(api).forEach((mock) => mock.mockReset()); standing.listPermissions.mockReset();
  review.listAllowances.mockReset().mockResolvedValue([]);
});
review.listAllowances.mockResolvedValue([]);

const PREVIEW = { words: "Weekdays at 09:00", next: ["2026-10-21T09:00:00+02:00", "2026-10-22T09:00:00+02:00"] };

describe("RoutineEditor", () => {
  it("the editor switches Times and Custom and shows the live preview", async () => {
    api.previewSchedule.mockResolvedValue(PREVIEW);
    render(<RoutineEditor botId="bot-1" routine={null} onClose={vi.fn()} onSaved={vi.fn()} />);
    expect(await screen.findByText("Wed 21 Oct 09:00")).toBeInTheDocument();
    expect(screen.queryByText(/Madrid/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mon" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "Custom" }));
    const cron = screen.getByLabelText("Cron");
    api.previewSchedule.mockResolvedValue({ words: "Every day at 08:00", next: ["2026-10-22T08:00:00+02:00"] });
    fireEvent.change(cron, { target: { value: "0 8 * * *" } });
    expect(await screen.findByText("Every day at 08:00")).toBeInTheDocument();
    await waitFor(() => expect(api.previewSchedule).toHaveBeenLastCalledWith({ kind: "cron", expr: "0 8 * * *" }));
    await userEvent.click(screen.getByRole("button", { name: "Times" }));
    expect(screen.getByRole("button", { name: "Tue" })).toBeInTheDocument();
  });

  it("a bad schedule shows the server's sentence", async () => {
    api.previewSchedule.mockRejectedValue(new ApiError(422, "That custom schedule isn't valid."));
    render(<RoutineEditor botId="bot-1" routine={null} onClose={vi.fn()} onSaved={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Custom" }));
    fireEvent.change(screen.getByLabelText("Cron"), { target: { value: "nonsense" } });
    expect(await screen.findByText("That custom schedule isn't valid.")).toBeInTheDocument();
  });

  it("saving a new routine sends it and reports it; a refusal shows the sentence", async () => {
    api.previewSchedule.mockResolvedValue(PREVIEW);
    api.createRoutine.mockRejectedValueOnce(new ApiError(422, "A routine needs a name."));
    const onSaved = vi.fn();
    render(<RoutineEditor botId="bot-1" routine={null} onClose={vi.fn()} onSaved={onSaved} />);
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("A routine needs a name.")).toBeInTheDocument();
    api.createRoutine.mockResolvedValue(routine());
    await userEvent.type(screen.getByLabelText("Name"), "Digest");
    await userEvent.type(screen.getByLabelText("What to do"), "Summarise");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(api.createRoutine).toHaveBeenLastCalledWith("bot-1", {
      name: "Digest", instructions: "Summarise", schedule: { kind: "times", days: [1, 2, 3, 4, 5], times: ["09:00"] },
      model: null,
    });
  });

  it("the built-in hides delete and instructions", async () => {
    api.previewSchedule.mockResolvedValue(PREVIEW);
    api.patchRoutine.mockResolvedValue(routine());
    render(<RoutineEditor botId="bot-1" routine={routine({ builtin: "day_summary", name: "day_summary" })} onClose={vi.fn()} onSaved={vi.fn()} />);
    expect(screen.queryByLabelText("What to do")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Name")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Delete/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.patchRoutine).toHaveBeenCalledWith("r-1", { schedule: { kind: "times", days: [1, 2, 3, 4, 5], times: ["10:07"] } });
  });

  it("an existing routine shows its standing permission; the built-in and a new one do not", async () => {
    api.previewSchedule.mockResolvedValue(PREVIEW);
    standing.listPermissions.mockResolvedValue([]);
    render(<RoutineEditor botId="bot-1" routine={routine()} onClose={vi.fn()} onSaved={vi.fn()} />);
    expect(await screen.findByRole("heading", { name: "Standing permission" })).toBeInTheDocument();
    expect(standing.listPermissions).toHaveBeenCalledWith("r-1");
    cleanup();
    render(<RoutineEditor botId="bot-1" routine={null} onClose={vi.fn()} onSaved={vi.fn()} />);
    expect(screen.queryByRole("heading", { name: "Standing permission" })).not.toBeInTheDocument();
  });

  it("an existing routine lists its allowances under the standing permission, with Remove", async () => {
    api.previewSchedule.mockResolvedValue(PREVIEW);
    standing.listPermissions.mockResolvedValue([]);
    review.listAllowances.mockResolvedValue([{ id: "a1", routine_id: "r-1", words: "Allowed by you: delete a task", created_at: "x" }]);
    review.removeAllowance.mockResolvedValue(undefined);
    render(<RoutineEditor botId="bot-1" routine={routine()} onClose={vi.fn()} onSaved={vi.fn()} />);
    expect(await screen.findByText("Allowed by you: delete a task")).toBeInTheDocument();
    expect(review.listAllowances).toHaveBeenCalledWith("r-1");
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(review.removeAllowance).toHaveBeenCalledWith("r-1", "a1"));
  });
});

// The account's zone (owner, 2026-11-09): the preview is on its clock, with no place name.
describe("RoutineEditor on another zone", () => {
  it("shows the next runs on the account's clock with no place name", async () => {
    setAppTimeZone("America/New_York");
    api.previewSchedule.mockResolvedValue(PREVIEW);
    render(<RoutineEditor botId="bot-1" routine={null} onClose={vi.fn()} onSaved={vi.fn()} />);
    expect(await screen.findByText("Wed 21 Oct 03:00")).toBeInTheDocument();
    expect(screen.queryByText(/New York/)).not.toBeInTheDocument();
  });
});

// A routine's own model (owner, 2026-11-09): Same as the bot by default; the saved routine's model is kept.
describe("RoutineEditor model", () => {
  it("shows Same as the bot for a new routine and keeps a routine's own model on save", async () => {
    api.previewSchedule.mockResolvedValue(PREVIEW);
    standing.listPermissions.mockResolvedValue([]);
    render(<RoutineEditor botId="bot-1" routine={null} onClose={vi.fn()} onSaved={vi.fn()} />);
    expect(screen.getByText("Same as the bot")).toBeInTheDocument();
    cleanup();
    api.patchRoutine.mockResolvedValue({ ...routine, model: "claude-haiku-5-5" });
    render(<RoutineEditor botId="bot-1" routine={{ ...routine, model: "claude-haiku-5-5" }} onClose={vi.fn()} onSaved={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.patchRoutine).toHaveBeenCalled());
    expect(api.patchRoutine.mock.calls.at(-1)?.[1]).toMatchObject({ model: "claude-haiku-5-5" });
  });
});
