import { beforeEach, describe, expect, it, vi } from "vitest";

const apiRequestMock = vi.fn();
vi.mock("../src/api/client", () => ({ apiRequest: (...args: unknown[]) => apiRequestMock(...args) }));
import { listBrainDecisions, listBrainMemories } from "../src/api/brain";

beforeEach(() => apiRequestMock.mockReset().mockResolvedValue({ memories: [], decisions: [] }));

describe("brain api", () => {
  it("lists every bot's memories, adding only the filters given", async () => {
    await listBrainMemories();
    expect(apiRequestMock).toHaveBeenLastCalledWith("GET", "/api/brain/memories");
    await listBrainMemories({ botId: "bot 1", kind: "fact", q: "  orchid prices ", limit: 50, offset: 50 });
    expect(apiRequestMock).toHaveBeenLastCalledWith(
      "GET", "/api/brain/memories?bot_id=bot+1&kind=fact&q=orchid+prices&limit=50&offset=50");
    await listBrainMemories({ q: "   ", faded: true });
    expect(apiRequestMock).toHaveBeenLastCalledWith("GET", "/api/brain/memories?faded=true");
  });

  it("lists decisions across bots or for one bot", async () => {
    apiRequestMock.mockResolvedValue({ decisions: [{ id: "d-1" }] });
    expect(await listBrainDecisions()).toEqual([{ id: "d-1" }]);
    expect(apiRequestMock).toHaveBeenLastCalledWith("GET", "/api/brain/decisions");
    await listBrainDecisions("bot-2");
    expect(apiRequestMock).toHaveBeenLastCalledWith("GET", "/api/brain/decisions?bot_id=bot-2");
  });
});
