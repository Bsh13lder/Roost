import { afterEach, describe, expect, it, vi } from "vitest";
import { connectGoogle, deleteGoogleAccount, goToGoogle, isSignInAddress, putGoogleApp } from "../src/api/google";

afterEach(() => vi.unstubAllGlobals());

const stubFetch = (status = 200, body: unknown = {}) => {
  const fetchMock = vi.fn().mockImplementation(() =>
    Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status })));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
};

describe("the Google api", () => {
  it("sends the codes, the connect and the delete to Roost's routes", async () => {
    const fetchMock = stubFetch(200, { url: "https://accounts.google.com/o" });
    await putGoogleApp({ client_id: "a", client_secret: "b" });
    await connectGoogle({ gmail: true, drive: false });
    expect(fetchMock.mock.calls.map(([path, init]) => [path, init.method])).toEqual([
      ["/api/google/app", "PUT"], ["/api/google/connect", "POST"],
    ]);
    const deleted = stubFetch(204);
    await deleteGoogleAccount("a/1");
    expect(deleted.mock.calls[0][0]).toBe("/api/google/accounts/a%2F1");
  });

  it("goes only to Google's sign-in page or Roost's own callback", () => {
    expect(isSignInAddress("https://accounts.google.com/o/oauth2/v2/auth?x=1")).toBe(true);
    expect(isSignInAddress("http://127.0.0.1:18800/api/google/callback?code=x")).toBe(true);
    expect(isSignInAddress("http://accounts.google.com/")).toBe(false);
    expect(isSignInAddress("https://evil.example/")).toBe(false);
    expect(isSignInAddress("javascript:alert(1)")).toBe(false);
    expect(() => goToGoogle("https://evil.example/")).toThrow(/doesn't trust/);
  });
});
