import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { RobotFace } from "../src/components/robot/RobotFace";
import { Avatar } from "../src/components/Avatar";
import { MOMENT_BADGE, badgeFor, type RobotMoment } from "../src/components/robot/moments";
import { resetLookAtForTests } from "../src/components/robot/lookAt";
import { installObserverStub, type ObserverStub } from "./lookAtStub";

// Screenbots (docs/plans/2026-11-14-roost-screenbots.md): the five statuses, and the sign-in wait, are emotions
// that differ in shape or colour, not motion alone, so each reads at 24 px and with motion off.
let observer: ObserverStub;
beforeEach(() => { resetLookAtForTests(); observer = installObserverStub(); });
afterEach(() => { cleanup(); observer.restore(); });

const STYLES = join(__dirname, "..", "src", "styles");
const MOTION_QUERY = "@media (prefers-reduced-motion: no-preference)";
const SMALL = 24;

/** robot.css without its comments and without the block that only plays for a user who allows motion. */
function staticCss(): string {
  const css = readFileSync(join(STYLES, "robot.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const start = css.indexOf(MOTION_QUERY);
  let depth = 0;
  let end = start;
  for (let i = css.indexOf("{", start); i < css.length; i += 1) {
    if (css[i] === "{") depth += 1;
    if (css[i] === "}") depth -= 1;
    if (depth === 0) { end = i + 1; break; }
  }
  return css.slice(0, start) + css.slice(end);
}

/** The body of every rule in `css` whose selector contains `needle`. */
function rulesFor(css: string, needle: string): string[] {
  return [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter(([, selector]) => selector.includes(needle)).map(([, , body]) => body);
}

const BADGES: Array<[RobotMoment, string]> = [["onit", "spark"], ["ask", "ask"], ["stuck", "stuck"], ["off", "off"]];

describe("the status badge", () => {
  it("maps each status to its mark: none resting, a spark On it, a ? asking, a ! stuck, a dot off duty", () => {
    expect(MOMENT_BADGE).toEqual({ rest: "", onit: "spark", ask: "ask", stuck: "stuck", off: "off" });
    expect(badgeFor("stuck", true)).toBe("sign-in");
    expect(badgeFor("ask", true)).toBe("sign-in");
    expect(badgeFor("stuck", false)).toBe("stuck");
  });

  it.each(BADGES)("a %s bot at 24 px still wears its badge (%s), where the glyphs hide", (moment, badge) => {
    const { container } = render(<RobotFace shape="mochi" color="#3b82f6" moment={moment} size={SMALL} />);
    const svg = container.querySelector("svg.robot")!;
    expect(svg.querySelector(".robot__g")).toBeNull();
    expect(svg.querySelectorAll(".robot__badge")).toHaveLength(1);
    expect(svg.querySelector(`.robot__badge--${badge}`)).not.toBeNull();
  });

  it("a resting bot wears no badge, its eyes fully open", () => {
    const { container } = render(<RobotFace shape="mochi" color="#3b82f6" size={SMALL} />);
    expect(container.querySelector(".robot__badge")).toBeNull();
    expect(rulesFor(staticCss(), '[data-moment="rest"]').join(";")).not.toMatch(/--lt:/);
  });

  it("a ? or a ! shows on the dot above 32 px, a solid dot below", () => {
    const big = render(<RobotFace shape="mochi" color="#3b82f6" moment="ask" size={64} />);
    expect(big.container.querySelector(".robot__badge--ask .robot__badge-mark")).not.toBeNull();
    big.unmount();
    const small = render(<RobotFace shape="mochi" color="#3b82f6" moment="stuck" size={SMALL} />);
    expect(small.container.querySelector(".robot__badge--stuck .robot__badge-dot")).not.toBeNull();
    expect(small.container.querySelector(".robot__badge--stuck .robot__badge-mark")).toBeNull();
  });

  it("sits on the screen's top-right corner, or the top-left when the star takes that corner", () => {
    const plain = render(<RobotFace shape="mochi" color="#3b82f6" moment="ask" size={SMALL} />);
    expect(plain.container.querySelector(".robot__badge")?.getAttribute("transform")).toBe("translate(43 8)");
    plain.unmount();
    const main = render(<RobotFace shape="mochi" color="#3b82f6" moment="ask" size={SMALL} star />);
    expect(main.container.querySelector(".robot__badge")?.getAttribute("transform")).toBe("translate(5 8)");
    expect(main.container.querySelector(".robot__star")).not.toBeNull();
  });
});

describe("the sign-in wait", () => {
  it("looks like Asking you with the calm sign-in dot, never the Stuck red", () => {
    const { container } = render(<RobotFace shape="mochi" color="#3b82f6" moment="stuck" signIn size={SMALL} />);
    const svg = container.querySelector("svg.robot")!;
    expect(svg.getAttribute("data-moment")).toBe("ask");
    expect(svg.getAttribute("data-wait")).toBe("sign-in");
    expect(svg.getAttribute("data-face")).toBe("wide");
    expect(svg.querySelector(".robot__badge--sign-in")).not.toBeNull();
    expect(svg.querySelector(".robot__badge--stuck")).toBeNull();
  });

  it("colours its dot with --status-sign-in, and only Stuck uses --status-stuck", () => {
    const css = staticCss();
    expect(rulesFor(css, ".robot__badge--sign-in").join(";")).toContain("var(--status-sign-in)");
    expect(rulesFor(css, ".robot__badge--sign-in").join(";")).not.toContain("--status-stuck");
    expect(rulesFor(css, ".robot__badge--stuck").join(";")).toContain("var(--status-stuck)");
    for (const [selector, body] of [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, a, b]) => [a, b])) {
      if (body.includes("--status-stuck")) expect(selector, selector).toMatch(/stuck/);
    }
  });

  it("the Avatar reads it from a Stuck bot's activity line", () => {
    const { container, rerender } = render(<Avatar avatar={{ shape: "mochi", color: "#3b82f6", badge: "none" }} status="stuck"
      activity="Waiting for you to sign in to upwork.com." size={SMALL} label={false} />);
    expect(container.querySelector("svg.robot")?.getAttribute("data-wait")).toBe("sign-in");
    rerender(<Avatar avatar={{ shape: "mochi", color: "#3b82f6", badge: "none" }} status="stuck"
      activity="Stuck on upwork.com: a sign-in page." size={SMALL} label={false} />);
    expect(container.querySelector("svg.robot")?.getAttribute("data-wait")).toBeNull();
    expect(container.querySelector(".robot__badge--stuck")).not.toBeNull();
  });
});

describe("emotions without motion (Calm robots, reduced motion)", () => {
  it.each(BADGES)("a still %s bot keeps its badge", (moment, badge) => {
    const size = moment === "off" ? 24 : 96;     // big, Off duty says it with its z's; small, with the grey dot
    const { container } = render(<RobotFace shape="pod" color="#3b82f6" moment={moment} size={size} still />);
    expect(container.querySelector(`.robot__badge--${badge}`)).not.toBeNull();
  });

  it("a big off duty bot shows its z's and no dot over them", () => {
    const { container } = render(<RobotFace shape="pod" color="#3b82f6" moment="off" size={96} still />);
    expect(container.querySelector(".robot__badge--off")).toBeNull();
    expect(container.querySelector("svg.robot")?.getAttribute("data-g")).toBe("off");
  });

  it("every mark is a static rule: the badges' colours, the eyes' shape per status, the off duty fade and the spark's place", () => {
    const css = staticCss();
    expect(rulesFor(css, ".robot__badge--ask").join(";")).toContain("var(--status-asking)");
    expect(rulesFor(css, ".robot__spark").join(";")).toContain("var(--status-on-it)");
    expect(rulesFor(css, ".robot__badge--off").join(";")).toContain("var(--status-off)");
    expect(rulesFor(css, '[data-moment="onit"] .robot__lens').join(";")).toMatch(/scale\(1, 0\.72\)/);
    expect(rulesFor(css, '[data-moment="ask"] .robot__lens').join(";")).toMatch(/scale\(1\.1/);
    expect(rulesFor(css, '[data-face="sad"] .robot__lens').join(";")).toMatch(/rotate/);
    expect(rulesFor(css, '[data-moment="off"] .robot__pose').join(";")).toMatch(/opacity:\s*0?\.55/);
  });

  it("the lids are the screen's own colour, the eyes solid dark, the glyphs dark on the screen", () => {
    const css = staticCss();
    expect(rulesFor(css, ".robot__lid").join(";")).toContain("var(--bot)");
    expect(rulesFor(css, ".robot__sclera").join(";")).toContain("var(--lens-visor)");
    expect(rulesFor(css, ".robot__ink-fill").join(";")).toContain("var(--lens-visor)");
  });
});

describe("the screen's colour", () => {
  it("a light colour gets a hairline edge and an ink stand; a deep one a darker stand of its own colour", () => {
    const light = render(<RobotFace shape="mochi" color="#ffffff" size={SMALL} />);
    expect(light.container.querySelector("svg.robot")).toHaveClass("robot--light");
    light.unmount();
    const deep = render(<RobotFace shape="mochi" color="#3b82f6" size={SMALL} />);
    const svg = deep.container.querySelector("svg.robot")!;
    expect(svg).not.toHaveClass("robot--light");
    expect(svg.getAttribute("style")).toMatch(/--bot-stand: ?rgb\(/);
    const css = staticCss();
    expect(rulesFor(css, ".robot--light").join(";")).toContain("var(--avatar-outline)");
    expect(rulesFor(css, ".robot--light").join(";")).toContain("var(--lens-ink)");
  });
});

describe("each status's own loop (motion allowed)", () => {
  const css = readFileSync(join(STYLES, "robot.css"), "utf8");
  it.each([
    ["rest", "robot-idle-look"], ["onit", "robot-read"], ["onit", "robot-work-bob"], ["onit", "robot-think-tilt"],
    ["ask", "robot-curious-tilt"], ["stuck", "robot-struggle"], ["off", "robot-sleep"],
  ])("a %s bot plays %s, only when motion is allowed", (moment, name) => {
    const motion = css.slice(css.indexOf(MOTION_QUERY));
    expect(motion).toMatch(new RegExp(`data-moment="${moment}"\\][^{]*\\{ animation: ${name} `));
    expect(staticCss()).not.toContain(`animation: ${name} `);
  });

  it("All good: a finished run turns both eyes to happy arcs and hops", () => {
    const { container } = render(<RobotFace shape="mochi" color="#3b82f6" size={96} />);
    expect(container.querySelectorAll(".robot__happy")).toHaveLength(2);
    expect(rulesFor(staticCss(), '[data-g="done"] .robot__happy').join(";")).toMatch(/opacity:\s*1/);
    expect(css).toMatch(/robot--ev-done \.robot__evt \{ animation: robot-hop/);
  });
});

