import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { GoogleAccountsSheet } from "../src/components/google/GoogleAccountsSheet";
import { GoogleReturn } from "../src/components/google/GoogleReturn";
import { ConnectionsGroup } from "../src/components/settings/SettingsGroups";
import { stubPhone } from "./phone";

const getGoogle = vi.fn();
const putGoogleApp = vi.fn();
const connectGoogle = vi.fn();
const patchGoogleAccount = vi.fn();
const deleteGoogleAccount = vi.fn();
const goToGoogle = vi.fn();
vi.mock("../src/api/google", () => ({
  getGoogle: () => getGoogle(), putGoogleApp: (b: unknown) => putGoogleApp(b), connectGoogle: (b: unknown) => connectGoogle(b),
  patchGoogleAccount: (id: string, b: unknown) => patchGoogleAccount(id, b),
  deleteGoogleAccount: (id: string) => deleteGoogleAccount(id), goToGoogle: (url: string) => goToGoogle(url),
}));
const listBots = vi.fn();
vi.mock("../src/api/bots", () => ({ listBots: () => listBots() }));
vi.mock("../src/hooks/useLiveStore", () => ({ onLiveFrame: () => () => {} }));

const FORBIDDEN = /\bOAuth\b|\bscopes?\b|\btokens?\b|client secret|\bAPIs?\b|\bIMAP\b/i;
const GOOD_ID = "123456789012-abcdefghij0123456789.apps.googleusercontent.com";
const APP = { client_id_hint: "123456789012-…" };
const account = (over: Record<string, unknown> = {}) => ({
  id: "a1", name: "Work", email: "me@work.example", gmail: true, drive: true, bot_ids: ["main"], state: "ok",
  sign_in_again_in_days: null, ...over,
});
const overview = (app: unknown, accounts: unknown[] = []) =>
  ({ app, redirect_uri: "http://127.0.0.1:18800/api/google/callback", accounts });

beforeEach(() => {
  listBots.mockResolvedValue([
    { id: "scout", name: "Scout", is_primary: false }, { id: "main", name: "Chief", is_primary: true },
  ]);
});
afterEach(() => {
  cleanup(); localStorage.clear();
  [getGoogle, putGoogleApp, connectGoogle, patchGoogleAccount, deleteGoogleAccount, goToGoogle, listBots]
    .forEach((m) => m.mockReset());
});

const sheet = (outcome?: { google: string; why?: string | null }) => {
  const onClose = vi.fn();
  render(<MemoryRouter><GoogleAccountsSheet open onClose={onClose} outcome={outcome} /></MemoryRouter>);
  return onClose;
};

describe("the Google accounts sheet", () => {
  it("with no app shows the six-step guide, and Sign in with Google waits for the saved codes", async () => {
    getGoogle.mockResolvedValue(overview(null));
    putGoogleApp.mockResolvedValue({ app: APP });
    sheet();
    const dialog = await screen.findByRole("dialog", { name: "Google accounts" });
    const steps = within(dialog).getAllByRole("listitem");
    expect(steps.map((step) => within(step).getByRole("heading").textContent)).toEqual([
      "Make your Google app", "Turn on Gmail", "Turn on Google Drive", "Name it and add yourself", "Make the two codes",
      "Add your Gmail addresses",
    ]);
    const signIn = screen.getByRole("button", { name: "Sign in with Google" });
    expect(signIn).toBeDisabled();
    await userEvent.type(screen.getByLabelText("First code"), GOOD_ID);
    await userEvent.type(screen.getByLabelText("Second code"), "GOCSPX-abc");
    await userEvent.click(screen.getByRole("button", { name: "Save the two codes" }));
    expect(await screen.findByRole("button", { name: "Sign in with Google" })).toBeEnabled();
    expect(screen.getByText("Add your Gmail addresses")).toBeInTheDocument(); // the last step stays after saving
  });

  it("Add account sends both switches and the name, then goes to Google's page", async () => {
    getGoogle.mockResolvedValue(overview(APP));
    connectGoogle.mockResolvedValue({ url: "https://accounts.google.com/o/x" });
    sheet();
    const gmail = await screen.findByRole("switch", { name: "Let Roost read and sort your Gmail" });
    const drive = screen.getByRole("switch", { name: "Let Roost save files to a Roost folder in your Google Drive" });
    expect(gmail).toHaveAttribute("aria-checked", "true");
    expect(drive).toHaveAttribute("aria-checked", "true");
    await userEvent.click(drive);
    await userEvent.type(screen.getByLabelText(/Name/), "Personal");
    await userEvent.click(screen.getByRole("button", { name: "Sign in with Google" }));
    expect(connectGoogle).toHaveBeenCalledWith({ name: "Personal", gmail: true, drive: false });
    await vi.waitFor(() => expect(goToGoogle).toHaveBeenCalledWith("https://accounts.google.com/o/x"));
  });

  it("Sign in with Google needs at least one switch on", async () => {
    getGoogle.mockResolvedValue(overview(APP));
    sheet();
    await userEvent.click(await screen.findByRole("switch", { name: "Let Roost read and sort your Gmail" }));
    await userEvent.click(screen.getByRole("switch", { name: /Google Drive/ }));
    expect(screen.getByRole("button", { name: "Sign in with Google" })).toBeDisabled();
  });

  it("an account row shows its name, address, chips and a calm Connected", async () => {
    getGoogle.mockResolvedValue(overview(APP, [account()]));
    sheet();
    const row = await screen.findByRole("listitem", { name: "Work" });
    expect(within(row).getByText("me@work.example")).toBeInTheDocument();
    expect(within(row).getByText("Gmail")).toBeInTheDocument();
    expect(within(row).getByText("Drive")).toBeInTheDocument();
    expect(within(row).getByText("Connected")).toBeInTheDocument();
    expect(document.body.textContent ?? "").not.toMatch(FORBIDDEN);
  });

  it("says Sign in again in 1 day when the week is nearly over", async () => {
    getGoogle.mockResolvedValue(overview(APP, [account({ sign_in_again_in_days: 1 })]));
    sheet();
    expect(await screen.findByText("Sign in again in 1 day")).toBeInTheDocument();
  });

  it("an expired account shows Sign in again, which signs in to that same account", async () => {
    getGoogle.mockResolvedValue(overview(APP, [account({ state: "expired", drive: false })]));
    connectGoogle.mockResolvedValue({ url: "https://accounts.google.com/o/again" });
    sheet();
    const row = await screen.findByRole("listitem", { name: "Work" });
    await userEvent.click(within(row).getByRole("button", { name: "Sign in again" }));
    expect(connectGoogle).toHaveBeenCalledWith({ account_id: "a1", gmail: true, drive: false });
    await vi.waitFor(() => expect(goToGoogle).toHaveBeenCalledWith("https://accounts.google.com/o/again"));
  });

  it("Rename saves the new name", async () => {
    getGoogle.mockResolvedValue(overview(APP, [account()]));
    patchGoogleAccount.mockResolvedValue(account({ name: "Job" }));
    sheet();
    const row = await screen.findByRole("listitem", { name: "Work" });
    await userEvent.click(within(row).getByRole("button", { name: "Rename" }));
    const box = within(row).getByLabelText("Name");
    await userEvent.clear(box);
    await userEvent.type(box, "Job");
    await userEvent.click(within(row).getByRole("button", { name: "Save" }));
    expect(patchGoogleAccount).toHaveBeenCalledWith("a1", { name: "Job" });
    expect(await screen.findByRole("listitem", { name: "Job" })).toBeInTheDocument();
  });

  it("Which bots lists the main bot first, ticked, and a tick saves the list", async () => {
    getGoogle.mockResolvedValue(overview(APP, [account()]));
    patchGoogleAccount.mockResolvedValue(account({ bot_ids: ["main", "scout"] }));
    sheet();
    const row = await screen.findByRole("listitem", { name: "Work" });
    await userEvent.click(within(row).getByRole("button", { name: "Which bots" }));
    const boxes = await within(row).findAllByRole("checkbox");
    expect(boxes.map((b) => b.closest("label")?.textContent)).toEqual(["Chief", "Scout"]);
    expect(boxes[0]).toBeChecked();
    await userEvent.click(boxes[1]);
    expect(patchGoogleAccount).toHaveBeenCalledWith("a1", { bot_ids: ["main", "scout"] });
  });

  it("Disconnect asks inside the sheet, never a browser dialog, then removes the account", async () => {
    const confirmSpy = vi.spyOn(window, "confirm");
    getGoogle.mockResolvedValue(overview(APP, [account()]));
    deleteGoogleAccount.mockResolvedValue(undefined);
    sheet();
    const row = await screen.findByRole("listitem", { name: "Work" });
    await userEvent.click(within(row).getByRole("button", { name: "Disconnect" }));
    expect(deleteGoogleAccount).not.toHaveBeenCalled();
    expect(within(row).getByText(/Disconnect Work\?/)).toBeInTheDocument();
    await userEvent.click(within(row).getByRole("button", { name: "Yes, disconnect" }));
    expect(deleteGoogleAccount).toHaveBeenCalledWith("a1");
    await vi.waitFor(() => expect(screen.queryByRole("listitem", { name: "Work" })).not.toBeInTheDocument());
    expect(confirmSpy).not.toHaveBeenCalled();
    confirmSpy.mockRestore();
  });

  it("a sign-in that came back connected says so", async () => {
    getGoogle.mockResolvedValue(overview(APP, [account()]));
    sheet({ google: "connected" });
    expect(await screen.findByText("Connected. Your main bot can use it now.")).toBeInTheDocument();
  });

  it("on a phone it says to add accounts on the Mac instead of the Add button", async () => {
    const restore = stubPhone(true);
    getGoogle.mockResolvedValue(overview(APP, [account({ state: "expired" })]));
    sheet();
    expect(await screen.findByText("Add Google accounts on your Mac.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign in with Google" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign in again" })).not.toBeInTheDocument();
    restore();
  });
});

function Where() {
  const location = useLocation();
  return <span data-testid="where">{location.search}</span>;
}

describe("coming back from Google", () => {
  it("?google=failed&why=expired opens the sheet with the plain sentence and takes the mark off the address at once", async () => {
    getGoogle.mockResolvedValue(overview(APP));
    render(<MemoryRouter initialEntries={["/?google=failed&why=expired&x=1"]}><GoogleReturn /><Where /></MemoryRouter>);
    expect(await screen.findByText("That sign-in link was already used or is too old. Try Add account again."))
      .toBeInTheDocument();
    // Stripped while the sheet is still open, so a reload never says it again; other marks stay.
    expect(screen.getByTestId("where").textContent).toBe("?x=1");
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("opens nothing without the mark", () => {
    render(<MemoryRouter initialEntries={["/"]}><GoogleReturn /></MemoryRouter>);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("the Settings row", () => {
  const props = {
    connectors: 0, folders: 0, cards: 0, passwords: 0, certificates: 0, onConnectors: vi.fn(), onFolders: vi.fn(),
    onCards: vi.fn(), onPasswords: vi.fn(), onCertificates: vi.fn(), onGoogle: vi.fn(),
  };
  it("counts your Google accounts, or says Not connected", () => {
    render(<ConnectionsGroup {...props} google={2} />);
    expect(screen.getByRole("button", { name: /Google accounts/ })).toHaveTextContent("2 accounts");
    cleanup();
    render(<ConnectionsGroup {...props} google={0} />);
    expect(screen.getByRole("button", { name: /Google accounts/ })).toHaveTextContent("Not connected");
  });
});
