import { afterEach, describe, expect, it, vi } from "vitest";
import {
  allowSkip, dismissSkip, doSkip, listAllowances, listOpenSkips, removeAllowance, skipsByIds,
} from "../src/api/routineReview";

const fetchMock = vi.fn();
afterEach(() => { fetchMock.mockReset(); vi.unstubAllGlobals(); });

function called(): { method: string; url: string } {
  const [url, init] = fetchMock.mock.calls.at(-1) as [string, RequestInit];
  return { method: init.method ?? "GET", url };
}

const reply = (body: unknown) => async () => new Response(JSON.stringify(body), { status: 200 });

describe("the routine review api", () => {
  it("lists open skips and skips by id", async () => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockImplementation(reply({ skips: [{ id: "s1" }] }));
    expect(await listOpenSkips()).toEqual([{ id: "s1" }]);
    expect(called()).toEqual({ method: "GET", url: "/api/routine-skips?state=open" });
    expect(await skipsByIds(["a", "b c"])).toEqual([{ id: "s1" }]);
    expect(called().url).toBe("/api/routine-skips?ids=a%2Cb%20c");
  });

  it("asks for no ids without a request", async () => {
    vi.stubGlobal("fetch", fetchMock);
    expect(await skipsByIds([])).toEqual([]);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("answers a skip and returns the skip", async () => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockImplementation(reply({ skip: { id: "s1", state: "failed" }, text: "The note is gone." }));
    expect(await doSkip("s1")).toEqual({ skip: { id: "s1", state: "failed" }, text: "The note is gone." });
    expect(called()).toEqual({ method: "POST", url: "/api/routine-skips/s1/do" });
    fetchMock.mockImplementation(reply({ skip: { id: "s1", state: "done" }, text: "", allowance: { id: "a1" } }));
    expect(await allowSkip("s1")).toEqual({ skip: { id: "s1", state: "done" }, text: "" });
    expect(called().url).toBe("/api/routine-skips/s1/allow");
    fetchMock.mockImplementation(reply({ skip: { id: "s1", state: "dismissed" } }));
    await dismissSkip("s1");
    expect(called().url).toBe("/api/routine-skips/s1/dismiss");
  });

  it("lists and removes a routine's allowances", async () => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockImplementation(reply({ allowances: [{ id: "a1" }] }));
    expect(await listAllowances("r1")).toEqual([{ id: "a1" }]);
    expect(called()).toEqual({ method: "GET", url: "/api/routines/r1/allowances" });
    fetchMock.mockImplementation(async () => new Response(null, { status: 204 }));
    await removeAllowance("r1", "a1");
    expect(called()).toEqual({ method: "DELETE", url: "/api/routines/r1/allowances/a1" });
  });
});
