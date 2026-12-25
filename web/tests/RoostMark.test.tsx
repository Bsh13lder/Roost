// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { RoostMark } from "../src/components/brand/RoostMark";
import { Login } from "../src/pages/Login";
import { SidebarTop } from "../src/components/sidebar/SidebarTop";

vi.mock("../src/hooks/useAuth", () => ({ useAuth: () => ({ login: vi.fn(), register: vi.fn() }) }));

// Vitest runs from web/ (jsdom gives import.meta.url no file scheme).
const WEB = join(process.cwd(), "/");
afterEach(cleanup);

// Logo B (owner, 2026-11-14: "I like B, it's amazing"): the bot's own computer screen is its face,
// two lens eyes on a screen with a stand.
describe("RoostMark", () => {
  it("draws the screen, two capsule eyes with no pupil and the stand, coloured only by tokens", () => {
    const { container } = render(<RoostMark size={40} />);
    const svg = screen.getByRole("img", { name: "Roost" });
    expect(svg).toHaveAttribute("width", "40");
    expect(container.querySelectorAll(".roost-mark__eye")).toHaveLength(2);
    expect(container.querySelectorAll("rect.roost-mark__eye")).toHaveLength(2);
    expect(container.querySelectorAll(".roost-mark__pupil")).toHaveLength(0);
    expect(container.querySelector(".roost-mark__screen")).not.toBeNull();
    expect(container.querySelector(".roost-mark__stand")).not.toBeNull();
    expect(container.innerHTML).not.toMatch(/#[0-9a-f]{3,8}\b/i);
  });

  it("can be decorative beside a visible name", () => {
    render(<RoostMark decorative />);
    expect(screen.queryByRole("img")).toBeNull();
  });
});

describe("the mark in the app", () => {
  it("the login card wears the mark above the name", () => {
    render(<MemoryRouter><Login /></MemoryRouter>);
    expect(screen.getByRole("heading", { name: "Roost" })).toBeInTheDocument();
    expect(document.querySelector(".login-card .roost-mark")).not.toBeNull();
  });

  it("the sidebar's top starts with the mark as a link Home", () => {
    render(<MemoryRouter><SidebarTop query="" onQuery={() => undefined} onNewRoom={() => undefined} /></MemoryRouter>);
    const home = screen.getByRole("link", { name: "Roost home" });
    expect(home).toHaveAttribute("href", "/");
    expect(home.querySelector(".roost-mark")).not.toBeNull();
  });

  it("the browser tab shows the mark as its icon", () => {
    const html = readFileSync(`${WEB}index.html`, "utf8");
    expect(html).toContain('<link rel="icon" type="image/svg+xml" href="/favicon.svg" />');
    const svg = readFileSync(`${WEB}public/favicon.svg`, "utf8");
    expect(svg).toContain("<svg");
    expect(svg.match(/<circle/g)).toBeNull();
    expect(svg.match(/<rect/g)).toHaveLength(4);
    // Version 2's colours (owner, 2026-11-14), the eyes dark capsules (2026-11-15).
    for (const colour of ["#e7e9f2", "#12141c", "#f0a24a"]) expect(svg).toContain(colour);
    expect(svg).not.toContain("#8fb0ff");
  });
});
