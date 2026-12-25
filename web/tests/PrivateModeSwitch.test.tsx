import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { PrivateModeSwitch } from "../src/components/profile/PrivateModeSwitch";
import { ApiError } from "../src/api/client";
import { makeBot } from "./fixtures";

const setMock = vi.fn();
vi.mock("../src/api/privateMode", () => ({ setPrivateMode: (botId: string, on: boolean) => setMock(botId, on) }));
afterEach(() => { cleanup(); setMock.mockReset(); });

const SWITCH = { name: "Private mode" };

// Privacy P4 (owner, 2026-11-14): no memories, a short history, nothing saved for later.
describe("PrivateModeSwitch", () => {
  it("is off by default and says what it would do", () => {
    render(<PrivateModeSwitch bot={makeBot()} onChange={() => {}} />);
    expect(screen.getByRole("switch", SWITCH)).toHaveAttribute("aria-checked", "false");
    expect(screen.getByText(/memories and the whole chat/)).toBeInTheDocument();
  });

  it("turns it on through its route and hands the bot back", async () => {
    const bot = makeBot();
    const onChange = vi.fn();
    setMock.mockResolvedValue({ ...bot, private_mode: true });
    render(<PrivateModeSwitch bot={bot} onChange={onChange} />);
    await userEvent.click(screen.getByRole("switch", SWITCH));
    expect(setMock).toHaveBeenCalledWith(bot.id, true);
    expect(onChange).toHaveBeenCalledWith({ ...bot, private_mode: true });
  });

  it("when on, says that nothing from the chat is kept", () => {
    render(<PrivateModeSwitch bot={makeBot({ private_mode: true })} onChange={() => {}} />);
    expect(screen.getByRole("switch", SWITCH)).toHaveAttribute("aria-checked", "true");
    expect(screen.getByText(/only its last few messages/)).toBeInTheDocument();
  });

  it("shows the server's words when it fails", async () => {
    setMock.mockRejectedValue(new ApiError(404, "Bot not found"));
    render(<PrivateModeSwitch bot={makeBot()} onChange={() => {}} />);
    await userEvent.click(screen.getByRole("switch", SWITCH));
    expect(await screen.findByText(/Bot not found/)).toBeInTheDocument();
  });
});
