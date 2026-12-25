// Vault: certificates (docs/plans/2026-12-03-roost-vault-certificates.md C1): Settings' list and the Add a
// certificate sheet. The password is posted once and forgotten; the list never shows a file or a key.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { VaultCertificatesList } from "../src/components/settings/VaultCertificatesList";
import { AddCertificateSheet } from "../src/components/vault/AddCertificateSheet";
import { ToastProvider } from "../src/ui/Toast";
import { ApiError } from "../src/api/client";
import type { VaultCertificateOut } from "../src/api/vaultCertificates";
import { setAppTimeZone } from "../src/lib/timeZone";

const api = { list: vi.fn(), add: vi.fn(), patch: vi.fn(), remove: vi.fn() };
vi.mock("../src/api/vaultCertificates", () => ({
  listVaultCertificates: () => api.list(),
  addVaultCertificate: (body: unknown) => api.add(body),
  patchVaultCertificate: (id: string, body: unknown) => api.patch(id, body),
  deleteVaultCertificate: (id: string) => api.remove(id),
}));

const SECRET = "c3rt-Pa55";
const BYTES = new Uint8Array([48, 130, 1, 2, 3, 255]);
const B64 = btoa(String.fromCharCode(...BYTES));
const CERT: VaultCertificateOut = {
  id: "c1", label: "FNMT", holder: "GARCIA LOPEZ JUAN - 12345678Z", issuer: "AC FNMT Usuarios",
  sites: ["gob.es", "seg-social.es"], not_after: "2028-05-01T10:00:00Z", created_at: "2026-12-03T09:00:00Z",
  last_used_at: null,
};
const SOON: VaultCertificateOut = { ...CERT, id: "c2", label: "Old one", not_after: new Date(Date.now() + 5 * 864e5).toISOString() };
const NEW_CERT: VaultCertificateOut = { ...CERT, id: "c3", label: "Digital certificate", sites: ["gob.es"] };

const renderList = (certificates: readonly VaultCertificateOut[] = [CERT]) =>
  render(<ToastProvider><VaultCertificatesList certificates={certificates} /></ToastProvider>);

const p12 = (bytes: Uint8Array = BYTES) => new File([bytes], "me.p12", { type: "application/x-pkcs12" });

beforeEach(() => { setAppTimeZone("Europe/Madrid"); api.add.mockResolvedValue(NEW_CERT); });
afterEach(() => { cleanup(); Object.values(api).forEach((mock) => mock.mockReset()); vi.restoreAllMocks(); });

describe("Settings → Vault: certificates", () => {
  it("lists each certificate by label, holder, expiry and Use on chips", () => {
    renderList([CERT, SOON]);
    expect(screen.getByText("FNMT")).toBeInTheDocument();
    expect(screen.getAllByText(/GARCIA LOPEZ JUAN/)).toHaveLength(2);
    const expiry = screen.getByText("Expires 1 May 2028");
    expect(expiry).not.toHaveClass("vault-cert__expiry--soon");
    const sites = screen.getAllByLabelText("Use on")[0];
    expect(within(sites).getByText("gob.es")).toBeInTheDocument();
    expect(within(sites).getByText("seg-social.es")).toBeInTheDocument();
    const old = screen.getByText("Old one").closest("li") as HTMLElement;
    expect(old.querySelector(".vault-cert__expiry--soon")).not.toBeNull();
  });

  it("says so when there are none", () => {
    renderList([]);
    expect(screen.getByText("No certificates yet.")).toBeInTheDocument();
  });

  it("Delete asks first, then removes the certificate", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    api.remove.mockResolvedValue(undefined);
    renderList();
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("FNMT"));
    expect(api.remove).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(api.remove).toHaveBeenCalledWith("c1");
    expect(await screen.findByText("No certificates yet.")).toBeInTheDocument();
  });

  it("a failed delete says why and keeps the row", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    api.remove.mockRejectedValue(new ApiError(404, "That certificate isn't in Vault: certificates."));
    renderList();
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(await screen.findByText("That certificate isn't in Vault: certificates.")).toBeInTheDocument();
    expect(screen.getByText("FNMT")).toBeInTheDocument();
  });

  it("Add a certificate sends the file as base64 with the sites, lists it, toasts and forgets the password", async () => {
    renderList([]);
    await userEvent.click(screen.getByRole("button", { name: "Add a certificate" }));
    const sheet = screen.getByRole("dialog", { name: "Add a certificate" });
    expect(within(sheet).getByText(/The password isn't saved\. Your bot never sees either/)).toBeInTheDocument();
    const file = within(sheet).getByLabelText(/Certificate file/);
    expect(file).toHaveAttribute("accept", ".p12,.pfx");
    await userEvent.upload(file, p12());
    const password = within(sheet).getByLabelText("Its password");
    expect(password).toHaveAttribute("type", "password");
    expect(password).toHaveAttribute("autocomplete", "off");
    await userEvent.type(password, SECRET);
    expect((within(sheet).getByLabelText("Label") as HTMLInputElement).value).toBe("Digital certificate");
    const sites = within(sheet).getByLabelText("Use on");
    expect((sites as HTMLInputElement).value).toBe("gob.es");
    await userEvent.type(sites, ", Seg-Social.es");
    await userEvent.click(within(sheet).getByRole("button", { name: "Add" }));
    expect(api.add).toHaveBeenCalledWith({
      file_b64: B64, password: SECRET, label: "Digital certificate", sites: ["gob.es", "seg-social.es"],
    });
    expect(await screen.findByText("Added to Vault: certificates")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Add a certificate" })).not.toBeInTheDocument();
    expect(screen.getAllByText("Digital certificate").length).toBeGreaterThan(0);
    expect(document.body.innerHTML).not.toContain(SECRET);
  });
});

describe("the Add a certificate sheet", () => {
  it("a 422 shows the server's words and empties the password", async () => {
    api.add.mockRejectedValue(new ApiError(422, "That file or password didn't work."));
    render(<AddCertificateSheet open onOpenChange={() => undefined} />);
    const sheet = screen.getByRole("dialog", { name: "Add a certificate" });
    await userEvent.upload(within(sheet).getByLabelText(/Certificate file/), p12());
    await userEvent.type(within(sheet).getByLabelText("Its password"), SECRET);
    await userEvent.click(within(sheet).getByRole("button", { name: "Add" }));
    expect(await within(sheet).findByText("That file or password didn't work.")).toBeInTheDocument();
    expect((within(sheet).getByLabelText("Its password") as HTMLInputElement).value).toBe("");
    expect(document.body.innerHTML).not.toContain(SECRET);
  });

  it("refuses a file over 64 KB before sending anything", async () => {
    render(<AddCertificateSheet open onOpenChange={() => undefined} />);
    const sheet = screen.getByRole("dialog", { name: "Add a certificate" });
    await userEvent.upload(within(sheet).getByLabelText(/Certificate file/), p12(new Uint8Array(65537)));
    expect(await within(sheet).findByText(/That file is too big for a certificate/)).toBeInTheDocument();
    await userEvent.type(within(sheet).getByLabelText("Its password"), SECRET);
    expect(within(sheet).getByRole("button", { name: "Add" })).toBeDisabled();
    expect(api.add).not.toHaveBeenCalled();
  });

  it("Add waits for a file, a password and a site; Cancel closes without posting", async () => {
    const onOpenChange = vi.fn();
    render(<AddCertificateSheet open onOpenChange={onOpenChange} />);
    const sheet = screen.getByRole("dialog", { name: "Add a certificate" });
    await userEvent.type(within(sheet).getByLabelText("Its password"), SECRET);
    expect(within(sheet).getByRole("button", { name: "Add" })).toBeDisabled();
    await userEvent.upload(within(sheet).getByLabelText(/Certificate file/), p12());
    await userEvent.clear(within(sheet).getByLabelText("Use on"));
    expect(within(sheet).getByRole("button", { name: "Add" })).toBeDisabled();
    await userEvent.click(within(sheet).getByRole("button", { name: "Cancel" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
    expect(api.add).not.toHaveBeenCalled();
  });
});
