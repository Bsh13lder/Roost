// Settings → Privacy (Private names, docs/plans/2026-12-04-roost-private-names-design.md Task 9).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { PrivateNamesList } from "../src/components/settings/PrivateNamesList";
import { PrivacyGroup } from "../src/components/settings/PrivacyGroup";
import { ApiError } from "../src/api/client";
import type { PrivateNameOut } from "../src/api/privacy";

const api = { suggest: vi.fn(), hide: vi.fn(), dismiss: vi.fn(), add: vi.fn(), edit: vi.fn(), remove: vi.fn(), get: vi.fn(), put: vi.fn() };
vi.mock("../src/api/privacy", () => ({
  listSuggestions: () => api.suggest(),
  hideSuggestion: (id: string, note: string) => api.hide(id, note),
  dismissSuggestion: (id: string) => api.dismiss(id),
  addPrivateName: (b: unknown) => api.add(b),
  editPrivateName: (id: string, b: unknown) => api.edit(id, b),
  deletePrivateName: (id: string) => api.remove(id),
  getPrivacySettings: () => api.get(),
  setFindNames: (on: boolean) => api.put(on),
}));

const MARIA: PrivateNameOut = { id: "n1", kind: "person", name: "María López", variants: ["Mari"], note: "" };

beforeEach(() => { api.suggest.mockResolvedValue([]); vi.spyOn(window, "confirm").mockReturnValue(true); });
afterEach(() => { cleanup(); vi.useRealTimers(); Object.values(api).forEach((m) => m.mockReset()); vi.restoreAllMocks(); });

describe("Suggested names", () => {
  const found = { id: "s1", name: "Carlos Ruiz", seen: 3 };

  it("lists suggestions with how often, and Hide posts the note", async () => {
    api.suggest.mockResolvedValue([found]);
    api.hide.mockResolvedValue({ id: "n9", kind: "person", name: "Carlos Ruiz", variants: [], note: "my lawyer" });
    render(<PrivateNamesList names={[]} />);
    expect(await screen.findByText("Found in your chats")).toBeInTheDocument();
    expect(screen.getByText("seen 3 times")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Hide" }));
    await userEvent.type(screen.getByLabelText("Who is this? (optional)"), "my lawyer");
    await userEvent.click(screen.getByRole("button", { name: "Hide" }));
    expect(api.hide).toHaveBeenCalledWith("s1", "my lawyer");
    expect(await screen.findByText("my lawyer")).toBeInTheDocument();
    expect(screen.queryByText("Found in your chats")).toBeNull();
  });

  it("Don't hide removes the row at once", async () => {
    api.suggest.mockResolvedValue([{ ...found, seen: 1 }]);
    api.dismiss.mockResolvedValue(undefined);
    render(<PrivateNamesList names={[]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Don't hide" }));
    expect(api.dismiss).toHaveBeenCalledWith("s1");
    expect(screen.queryByText("Carlos Ruiz")).toBeNull();
  });

  it("keeps the row and says why when Don't hide fails", async () => {
    api.suggest.mockResolvedValue([found]);
    api.dismiss.mockRejectedValue(new ApiError(500, "Something went wrong."));
    render(<PrivateNamesList names={[]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Don't hide" }));
    expect(await screen.findByText(/Something went wrong/)).toBeInTheDocument();
    expect(screen.getByText("Carlos Ruiz")).toBeInTheDocument();
  });

  it("removes the row when the suggestion is gone (404)", async () => {
    api.suggest.mockResolvedValue([found]);
    api.hide.mockRejectedValue(new ApiError(404, "That suggestion is gone."));
    render(<PrivateNamesList names={[]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Hide" }));
    await userEvent.click(screen.getByRole("button", { name: "Hide" }));
    expect(api.hide).toHaveBeenCalled();
    expect(screen.queryByText("Carlos Ruiz")).toBeNull();
  });

  it("shows the note of a listed name", () => {
    render(<PrivateNamesList names={[{ ...MARIA, note: "my lawyer" }]} />);
    expect(screen.getByText("my lawyer")).toBeInTheDocument();
  });
});

describe("Private names list", () => {
  it("lists names with their kind and spellings, or says none", () => {
    const { unmount } = render(<PrivateNamesList names={[MARIA]} />);
    expect(screen.getByText("María López")).toBeInTheDocument();
    expect(screen.getByText("Person · Mari")).toBeInTheDocument();
    unmount();
    render(<PrivateNamesList names={[]} />);
    expect(screen.getByText("No private names yet.")).toBeInTheDocument();
  });

  it("adds a business with comma-separated spellings", async () => {
    api.add.mockResolvedValue({ id: "n2", kind: "business", name: "Acme SL", variants: ["Acme", "ACME S.L."], note: "" });
    render(<PrivateNamesList names={[]} />);
    await userEvent.click(screen.getByRole("button", { name: "Add a name" }));
    const sheet = screen.getByRole("dialog", { name: "Add a name" });
    await userEvent.click(within(sheet).getByRole("combobox"));
    await userEvent.click(screen.getByRole("option", { name: "Business" }));
    await userEvent.type(within(sheet).getByLabelText("Name"), "Acme SL");
    await userEvent.type(within(sheet).getByLabelText(/Other spellings/), "Acme, ACME S.L.");
    await userEvent.click(within(sheet).getByRole("button", { name: "Save" }));
    expect(api.add).toHaveBeenCalledWith({ kind: "business", name: "Acme SL", variants: ["Acme", "ACME S.L."], note: "" });
    expect(await screen.findByText("Business · Acme · ACME S.L.")).toBeInTheDocument();
  });

  it("edits a name", async () => {
    api.edit.mockResolvedValue({ ...MARIA, variants: ["Mari", "Mary"], note: "" });
    render(<PrivateNamesList names={[MARIA]} />);
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    const sheet = screen.getByRole("dialog", { name: "Edit a name" });
    const spellings = within(sheet).getByLabelText(/Other spellings/);
    await userEvent.clear(spellings);
    await userEvent.type(spellings, "Mari, Mary");
    await userEvent.click(within(sheet).getByRole("button", { name: "Save" }));
    expect(api.edit).toHaveBeenCalledWith("n1", { kind: "person", name: "María López", variants: ["Mari", "Mary"], note: "" });
    expect(await screen.findByText("Person · Mari · Mary")).toBeInTheDocument();
  });

  it("deletes only after confirming", async () => {
    api.remove.mockResolvedValue(undefined);
    vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<PrivateNamesList names={[MARIA]} />);
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(api.remove).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(api.remove).toHaveBeenCalledWith("n1");
    expect(screen.queryByText("María López")).toBeNull();
  });

  it("shows the server's words when adding fails", async () => {
    api.add.mockRejectedValue(new ApiError(409, "That name is already on your list."));
    render(<PrivateNamesList names={[]} />);
    await userEvent.click(screen.getByRole("button", { name: "Add a name" }));
    const sheet = screen.getByRole("dialog", { name: "Add a name" });
    await userEvent.type(within(sheet).getByLabelText("Name"), "Ana");
    await userEvent.click(within(sheet).getByRole("button", { name: "Save" }));
    expect(await within(sheet).findByText(/already on your list/)).toBeInTheDocument();
  });
});

describe("Privacy group", () => {
  const label = /Also find names I didn't list/;
  it("turning the switch on shows Downloading… and then Ready as it polls", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.get.mockResolvedValueOnce({ find_names: false, model: "missing" })
      .mockResolvedValueOnce({ find_names: true, model: "ready" });
    api.put.mockResolvedValue({ find_names: true, model: "downloading" });
    render(<PrivacyGroup names={2} open onOpenNames={vi.fn()} />);
    expect(screen.getByText("2 names")).toBeInTheDocument();
    const sw = await screen.findByRole("switch", { name: label });
    await vi.waitFor(() => expect(sw).not.toBeDisabled());
    await userEvent.click(sw);
    expect(await screen.findByText("Downloading…")).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(3100); });
    expect(await screen.findByText("Ready")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: label })).toHaveAttribute("aria-checked", "true");
  });

  it("opens Private names from its row", async () => {
    api.get.mockResolvedValue({ find_names: false, model: "missing" });
    const open = vi.fn();
    render(<PrivacyGroup names={null} open onOpenNames={open} />);
    await userEvent.click(screen.getByRole("button", { name: /Private names/ }));
    expect(open).toHaveBeenCalled();
  });
});
