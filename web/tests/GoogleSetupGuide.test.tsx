import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { GoogleSetupGuide } from "../src/components/google/GoogleSetupGuide";
import { ApiError } from "../src/api/client";

const putGoogleApp = vi.fn();
vi.mock("../src/api/google", () => ({ putGoogleApp: (body: unknown) => putGoogleApp(body) }));
afterEach(() => { cleanup(); putGoogleApp.mockReset(); localStorage.clear(); });

const GOOD_ID = "123456789012-abcdefghij0123456789.apps.googleusercontent.com";
// Words never on screen (the cozy words rule).
const FORBIDDEN = /\bOAuth\b|\bscopes?\b|\btokens?\b|client secret|\bAPIs?\b|\bIMAP\b/i;

const STEPS: Array<[string, string]> = [
  ["Make your Google app", "https://console.cloud.google.com/projectcreate"],
  ["Turn on Gmail", "https://console.cloud.google.com/apis/library/gmail.googleapis.com"],
  ["Turn on Google Drive", "https://console.cloud.google.com/apis/library/drive.googleapis.com"],
  ["Name it and add yourself", "https://console.cloud.google.com/auth/branding"],
  ["Make the two codes", "https://console.cloud.google.com/auth/clients/create"],
  ["Add your Gmail addresses", "https://console.cloud.google.com/auth/audience"],
];

const guide = (onSaved = vi.fn()) => {
  render(<GoogleSetupGuide saved={false} onSaved={onSaved} />);
  return onSaved;
};

describe("the Google setup guide", () => {
  it("shows six steps, each with an Open button to its exact Google page in a new tab", () => {
    guide();
    const cards = screen.getAllByRole("listitem");
    expect(cards).toHaveLength(6);
    STEPS.forEach(([title, href], i) => {
      const card = cards[i];
      expect(within(card).getByRole("heading", { name: title })).toBeInTheDocument();
      const open = within(card).getByRole("link", { name: /Open/ });
      expect(open).toHaveAttribute("href", href);
      expect(open).toHaveAttribute("target", "_blank");
      expect(open.getAttribute("rel")).toContain("noopener");
    });
  });

  it("the last step adds test users, says the weekly sign-in, and presses Add users then Save", () => {
    guide();
    const card = screen.getAllByRole("listitem")[5];
    expect(within(card).getByText(/Under Test users press Add users, add every Gmail address you.ll connect, then Save\./)).toBeInTheDocument();
    expect(within(card).getByText(/Google asks each account to sign in again once a week\. Roost tells you, and it.s one tap on your Mac\./)).toBeInTheDocument();
    expect(within(card).getByText("Add users")).toBeInTheDocument();
    expect(within(card).getByText("Save")).toBeInTheDocument();
    expect(within(card).queryByText("Publish app")).not.toBeInTheDocument();
  });

  it("says the unverified-app line on the last step, and never a forbidden word", () => {
    guide();
    expect(screen.getByText(/Google says it hasn.t verified this app\. That.s expected: it.s your own app\. Choose Advanced, then Go to Roost\./))
      .toBeInTheDocument();
    expect(document.body.textContent ?? "").not.toMatch(FORBIDDEN);
  });

  it("copies the name Roost", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    guide();
    const first = screen.getAllByRole("listitem")[0];
    await userEvent.click(within(first).getByRole("button", { name: "Copy Roost" }));
    expect(writeText).toHaveBeenCalledWith("Roost");
  });

  it("a Done tick marks a step done and is remembered", async () => {
    guide();
    const tick = within(screen.getAllByRole("listitem")[1]).getByRole("checkbox", { name: "Done" });
    await userEvent.click(tick);
    expect(tick).toBeChecked();
    cleanup();
    guide();
    expect(within(screen.getAllByRole("listitem")[1]).getByRole("checkbox", { name: "Done" })).toBeChecked();
  });

  it("a first code of the wrong shape says the plain sentence at once, and Save stays off", async () => {
    guide();
    await userEvent.type(screen.getByLabelText("First code"), "not-a-code");
    expect(screen.getByText("That doesn't look like a Google app's first code. It ends in .apps.googleusercontent.com."))
      .toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Second code"), "GOCSPX-abc");
    expect(screen.getByRole("button", { name: "Save the two codes" })).toBeDisabled();
  });

  it("saves both codes and says so", async () => {
    putGoogleApp.mockResolvedValue({ app: { client_id_hint: "123456789012-…" } });
    const onSaved = guide();
    await userEvent.type(screen.getByLabelText("First code"), `  ${GOOD_ID} `);
    await userEvent.type(screen.getByLabelText("Second code"), "GOCSPX-abc");
    await userEvent.click(screen.getByRole("button", { name: "Save the two codes" }));
    expect(putGoogleApp).toHaveBeenCalledWith({ client_id: GOOD_ID, client_secret: "GOCSPX-abc" });
    expect(onSaved).toHaveBeenCalledWith({ client_id_hint: "123456789012-…" });
  });

  it("a refusal from Roost shows its one sentence", async () => {
    putGoogleApp.mockRejectedValue(new ApiError(422, "That doesn't look like a Google app's second code."));
    guide();
    await userEvent.type(screen.getByLabelText("First code"), GOOD_ID);
    await userEvent.type(screen.getByLabelText("Second code"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Save the two codes" }));
    expect(await screen.findByText("That doesn't look like a Google app's second code.")).toBeInTheDocument();
  });
});
