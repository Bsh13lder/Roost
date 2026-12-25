import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MailActivityRow } from "../src/components/chat/MailActivityRow";
import { mailActivityLine } from "../src/lib/mailActivity";
import { TOPIC_OPTIONS } from "../src/components/approvals/constants";
import { ApiError } from "../src/api/client";
import { makeMessage } from "./fixtures";

const undoMock = vi.fn();
vi.mock("../src/api/google", () => ({ undoMailActivity: (id: string) => undoMock(id) }));
afterEach(() => { cleanup(); undoMock.mockReset(); });

const UNDO = { kind: "labels", ids: ["m1"], add: ["INBOX"], remove: [] };
const body = (over: Record<string, unknown> = {}) =>
  JSON.stringify({ account_id: "a1", account: "Work", action: "archive", count: 12, undo: UNDO, ...over });
const line = (over: Record<string, unknown> = {}) =>
  makeMessage({ id: "mail-1", role: "activity", kind: "mail_activity", author_bot_id: "bot-1", body: body(over) });
const row = (message = line()) => render(<ul><MailActivityRow message={message} /></ul>);

describe("MailActivityRow", () => {
  it("shows \"Archived 12 emails · Work\" and Undo calls the mail undo route", async () => {
    undoMock.mockResolvedValue({ message: makeMessage({ id: "mail-2" }) });
    row();
    expect(screen.getByText("Archived 12 emails · Work")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(undoMock).toHaveBeenCalledWith("mail-1");
    await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument());
  });

  it("a 409 shows the plain reason", async () => {
    undoMock.mockRejectedValue(new ApiError(409, "Already undone."));
    row();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByText("Already undone.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
  });

  it("a network or server failure says so and keeps Undo for another try", async () => {
    undoMock.mockRejectedValueOnce(new ApiError(503, "Gmail didn't answer. Try again in a moment."));
    undoMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    undoMock.mockResolvedValueOnce({ message: makeMessage({ id: "mail-2" }) });
    row();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByText("Gmail didn't answer. Try again in a moment.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByText("Something went wrong. Please try again.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(undoMock).toHaveBeenCalledTimes(3);
  });

  it("an undo's own line has nothing to undo", () => {
    row(line({ action: "undo", undid: "archive", undo: null }));
    expect(screen.getByText("Undid: Archived 12 emails · Work")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
  });
});

describe("mailActivityLine", () => {
  it("says each change in the server's words", () => {
    expect(mailActivityLine(body({ action: "label", count: 1 }))).toBe("Labelled 1 email · Work");
    expect(mailActivityLine(body({ action: "mark_read", count: 3 }))).toBe("Marked 3 emails read · Work");
    expect(mailActivityLine(body({ action: "mark_unread", count: 2 }))).toBe("Marked 2 emails unread · Work");
    expect(mailActivityLine(body({ action: "trash", count: 4 }))).toBe("Moved 4 emails to the trash · Work");
    expect(mailActivityLine(body({ account: "Wo\nrk" }))).toBe("Archived 12 emails · Wo rk");
    expect(mailActivityLine("not json")).toBe("Changed some emails");
  });
});

describe("the Email topic", () => {
  it("is in Also ask first about", () => {
    expect(TOPIC_OPTIONS).toContainEqual({ id: "mail", label: "Email" });
  });
});
