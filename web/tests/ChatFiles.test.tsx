import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { Chat } from "../src/pages/Chat";
import { MessageFiles } from "../src/components/chat/MessageFiles";
import { ApiError } from "../src/api/client";
import { makeBot } from "./fixtures";

const threadsApi = vi.hoisted(() => ({ listThreads: vi.fn(), openChat: vi.fn(), listMessages: vi.fn(), sendMessage: vi.fn() }));
vi.mock("../src/api/threads", () => ({
  listThreads: (id: string) => threadsApi.listThreads(id), openChat: (id: string) => threadsApi.openChat(id),
  listMessages: (id: string) => threadsApi.listMessages(id), sendMessage: (...a: unknown[]) => threadsApi.sendMessage(...a),
}));
const filesApi = vi.hoisted(() => ({ uploadFile: vi.fn() }));
vi.mock("../src/api/files", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/api/files")>()),
  uploadFile: (...a: unknown[]) => filesApi.uploadFile(...a),
}));
vi.mock("../src/api/bots", () => ({
  getBot: (id: string) => Promise.resolve(makeBot({ id, name: id === "bot-2" ? "Pilot" : "Scout" })),
}));
vi.mock("../src/api/stuck", () => ({ listStuck: () => Promise.resolve([]) }));
vi.mock("../src/api/approvals", () => ({ listApprovals: () => Promise.resolve([]) }));
vi.mock("../src/api/computer", () => ({ getControl: () => Promise.resolve({ held: false, since: null }) }));
vi.mock("../src/hooks/useLiveStore", () => ({
  useLiveState: () => ({
    cursor: 0, bots: {}, messagesByThread: {}, streaming: {}, boardVersion: { tasks: 0, money: 0, notes: 0, documents: 0 },
    stuckCards: {},
  }),
}));

const thread = { id: "t-1", bot_id: "bot-1", title: null, kind: "chat", created_at: "2026-12-17T10:00:00Z", updated_at: "2026-12-17T10:00:00Z" };
const pdf = (name: string, size = 2_200_000) => {
  const file = new File(["%PDF"], name, { type: "application/pdf" });
  Object.defineProperty(file, "size", { value: size });
  return file;
};
const meta = (id: string, name: string, size = 2_200_000) =>
  ({ id, name, kind: "pdf", size, source: "you", created_at: "2026-12-17T10:00:00Z" });

beforeEach(() => {
  threadsApi.listThreads.mockResolvedValue([thread]);
  threadsApi.openChat.mockImplementation((id: string) =>
    Promise.resolve(id === "bot-2" ? { ...thread, id: "t-2", bot_id: "bot-2" } : thread));
  threadsApi.listMessages.mockResolvedValue([]);
  threadsApi.sendMessage.mockResolvedValue({ message_id: "u-9", queued: false });
  let n = 0;
  filesApi.uploadFile.mockImplementation((_t: string, file: File) => { n += 1; return Promise.resolve(meta(`f${n}`, file.name)); });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

async function openChat() {
  render(<MemoryRouter initialEntries={["/bots/bot-1"]}><Routes><Route path="/bots/:botId" element={<Chat />} /></Routes></MemoryRouter>);
  await screen.findByRole("heading", { name: "Scout" });
}

describe("files in the chat", () => {
  it("+ offers Attach a file, and the picker takes the readable kinds", async () => {
    await openChat();
    await userEvent.click(screen.getByRole("button", { name: "Add to the chat" }));
    expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toContain("Attach a file");
    expect(screen.getByLabelText("Attach a file")).toHaveAttribute("accept", ".pdf,.txt,.md,.csv,.docx,.xlsx");
  });

  it("a file waits above the composer as 'name · size' with a remove, and can be removed", async () => {
    await openChat();
    await userEvent.upload(screen.getByLabelText("Attach a file"), pdf("contract.pdf"));
    expect(screen.getByText("contract.pdf · 2.1 MB")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove contract.pdf" }));
    expect(screen.queryByText(/contract\.pdf/)).not.toBeInTheDocument();
  });

  it("Send uploads the files, then sends file_ids (words may be empty)", async () => {
    await openChat();
    await userEvent.upload(screen.getByLabelText("Attach a file"), [pdf("a.pdf"), pdf("b.pdf")]);
    await userEvent.type(screen.getByPlaceholderText("Message Scout"), "{Enter}");
    expect(filesApi.uploadFile).toHaveBeenCalledTimes(2);
    expect(filesApi.uploadFile.mock.calls[0][0]).toBe("t-1");
    expect(threadsApi.sendMessage).toHaveBeenCalledWith("t-1", "", undefined, { fileIds: ["f1", "f2"] });
    expect(screen.queryByText("a.pdf · 2.1 MB")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /a\.pdf/ })).toHaveAttribute("href", "/api/files/f1");
  });

  it("takes at most 10 files", async () => {
    await openChat();
    const many = Array.from({ length: 11 }, (_, i) => pdf(`f${i}.pdf`));
    await userEvent.upload(screen.getByLabelText("Attach a file"), many);
    expect(await screen.findByText("Up to 10 files at a time.")).toBeInTheDocument();
  });

  it("a 415 shows the server's plain words and keeps the file and the text", async () => {
    filesApi.uploadFile.mockRejectedValueOnce(new ApiError(415, "Roost can't read this kind of file yet."));
    await openChat();
    await userEvent.upload(screen.getByLabelText("Attach a file"), pdf("odd.pdf"));
    const box = screen.getByPlaceholderText("Message Scout");
    await userEvent.type(box, "Read it{Enter}");
    expect(await screen.findByText("Roost can't read this kind of file yet.")).toBeInTheDocument();
    expect(threadsApi.sendMessage).not.toHaveBeenCalled();
    expect(box).toHaveValue("Read it");
    expect(screen.getByText("odd.pdf · 2.1 MB")).toBeInTheDocument();
  });
});

function GoToPilot() {
  const navigate = useNavigate();
  return <button type="button" onClick={() => navigate("/bots/bot-2")}>Go to Pilot</button>;
}

describe("switching bots", () => {
  it("a file or picture picked for one bot never waits in another bot's chat", async () => {
    const png = new File(["png"], "cat.png", { type: "image/png" });
    render(<MemoryRouter initialEntries={["/bots/bot-1"]}><GoToPilot />
      <Routes><Route path="/bots/:botId" element={<Chat />} /></Routes></MemoryRouter>);
    await screen.findByRole("heading", { name: "Scout" });
    await userEvent.upload(screen.getByLabelText("Attach a file"), pdf("contract.pdf"));
    await userEvent.upload(screen.getByLabelText("Attach pictures"), png);
    expect(screen.getByText("contract.pdf · 2.1 MB")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Remove picture/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Go to Pilot" }));
    await screen.findByRole("heading", { name: "Pilot" });
    expect(screen.queryByText(/contract\.pdf/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Remove picture/ })).not.toBeInTheDocument();
  });
});

describe("a message's files", () => {
  it("each file is a chip that downloads from the gateway", () => {
    render(<MessageFiles files={[meta("a", "contract.pdf"), meta("b", "notes.txt", 900)]} />);
    const link = screen.getByRole("link", { name: /contract\.pdf/ });
    expect(link).toHaveAttribute("href", "/api/files/a");
    expect(link).toHaveTextContent("2.1 MB");
    expect(screen.getByRole("link", { name: /notes\.txt/ })).toHaveTextContent("900 B");
  });

  it("a fetched file of any kind is a plain download chip", () => {
    render(<MessageFiles files={[{ ...meta("z", "photos.zip", 5000), kind: "other", source: "bot" }]} />);
    const link = screen.getByRole("link", { name: /photos\.zip/ });
    expect(link).toHaveAttribute("href", "/api/files/z");
    expect(link).toHaveAttribute("download", "photos.zip");
    expect(link).toHaveAttribute("data-kind", "other");
    expect(link).toHaveTextContent("5 KB");
  });

  it("renders nothing with no files", () => {
    const { container } = render(<MessageFiles files={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
