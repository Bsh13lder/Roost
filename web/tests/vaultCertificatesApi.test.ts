// Vault: certificates (docs/plans/2026-12-03-roost-vault-certificates.md, Contract's routes): the four calls, and the
// list's helpers (sites, expiry tone, the file as base64).
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  addVaultCertificate, deleteVaultCertificate, listVaultCertificates, patchVaultCertificate,
} from "../src/api/vaultCertificates";
import { certificateExpiry, parseSites, readFileBase64 } from "../src/components/vault/certificateConstants";
import { setAppTimeZone } from "../src/lib/timeZone";

const fetchMock = vi.fn();
afterEach(() => { fetchMock.mockReset(); vi.unstubAllGlobals(); });

function called(): { method: string; url: string; body: unknown } {
  const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
  return { method: init.method ?? "GET", url, body: init.body ? JSON.parse(init.body as string) : undefined };
}

const reply = (status: number, body: unknown = {}) => new Response(
  status === 204 ? null : JSON.stringify(body), { status },
);

describe("the Vault: certificates api", () => {
  it("lists, adds, patches and deletes certificates", async () => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockImplementation(async () => reply(200, []));
    await listVaultCertificates();
    expect(called()).toMatchObject({ method: "GET", url: "/api/vault/certificates" });
    fetchMock.mockReset().mockImplementation(async () => reply(201));
    const body = { file_b64: "AAEC", password: "pw", label: "Digital certificate", sites: ["gob.es"] };
    await addVaultCertificate(body);
    expect(called()).toEqual({ method: "POST", url: "/api/vault/certificates", body });
    fetchMock.mockReset().mockImplementation(async () => reply(200));
    await patchVaultCertificate("c 1", { sites: ["gob.es", "seg-social.es"] });
    expect(called()).toEqual({
      method: "PATCH", url: "/api/vault/certificates/c%201", body: { sites: ["gob.es", "seg-social.es"] },
    });
    fetchMock.mockReset().mockImplementation(async () => reply(204));
    await deleteVaultCertificate("c1");
    expect(called()).toMatchObject({ method: "DELETE", url: "/api/vault/certificates/c1" });
  });

  it("a 422 rejects with the server's words", async () => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockImplementation(async () => reply(422, { detail: "That file or password didn't work." }));
    await expect(addVaultCertificate({ file_b64: "AA", password: "x", label: "L", sites: ["gob.es"] }))
      .rejects.toThrow("That file or password didn't work.");
  });
});

describe("the certificate helpers", () => {
  it("reads sites split by commas or spaces, lower case, each once, at most ten", () => {
    expect(parseSites(" gob.es, Seg-Social.es  gob.es,,")).toEqual(["gob.es", "seg-social.es"]);
    expect(parseSites("")).toEqual([]);
    expect(parseSites(Array.from({ length: 12 }, (_, i) => `s${i}.es`).join(","))).toHaveLength(10);
  });

  it("says the expiry on the account's clock, in the warning tone when near or past", () => {
    setAppTimeZone("Europe/Madrid");
    const now = Date.parse("2026-12-03T12:00:00Z");
    expect(certificateExpiry("2027-12-03T10:00:00Z", now)).toEqual({ text: "Expires 3 Dec 2027", soon: false });
    expect(certificateExpiry("2026-12-20T10:00:00Z", now)).toEqual({ text: "Expires 20 Dec 2026", soon: true });
    expect(certificateExpiry("2026-11-01T10:00:00Z", now)).toEqual({ text: "Expired 1 Nov 2026", soon: true });
    expect(certificateExpiry("2026-12-31T23:30:00Z", now).text).toBe("Expires 1 Jan 2027");
    expect(certificateExpiry("soon", now)).toEqual({ text: "Expiry unknown", soon: false });
  });

  it("reads a file as base64", async () => {
    expect(await readFileBase64(new Blob([new Uint8Array([0, 1, 2, 250])]))).toBe(btoa("\x00\x01\x02\xfa"));
  });
});
