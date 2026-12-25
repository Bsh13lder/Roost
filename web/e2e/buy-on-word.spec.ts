import { expect, test } from "@playwright/test";
import { api, botIdFromUrl, createBot, detailPane, openFold, say, signIn, useLinuxComputer } from "./helpers";

// Buy on your word (owner, 2026-12-10; docs/plans/2026-12-10-roost-buy-on-your-word-design.md), against
// ROOST_DESK=fake with ROOST_FAKE_SCREEN=shop (roost/desk/fake_shop.py: Buy now is read with the mug's price, €12,
// and "Buy the big set · €120" is over the default spend limit of 50). The bot follows the "Buyer" script
// (fixtures/team-script.json) in the default mode, Just do it with On websites on Click freely. The words check is
// the scripted worker's fixed rule (your message names a word of the button), never a real model.
// tests/test_buy_on_word_e2e_script.py runs the same flow in Python.
const SLOW = { timeout: 20_000 };
const LIMIT_PATH = "/api/purchases/limit";
const DEFAULT_LIMIT = 50;
const ON_YOUR_WORD = "Bought on shop.test · €12 · on your word";
const ALLOWED = "Bought on shop.test · €120 · you allowed up to €120";

test("buy on your word: under the limit it buys and says so, over it the Purchase card asks with Up to, and a limit of 0 always asks", async ({ page }) => {
  test.setTimeout(180_000);
  await signIn(page);
  await api(page, "PUT", LIMIT_PATH, { limit: DEFAULT_LIMIT });
  await createBot(page, "Buyer", "Buys what I ask for");
  const botId = botIdFromUrl(page);
  await useLinuxComputer(page, botId);
  await page.reload();
  const detail = detailPane(page);
  const card = detail.getByRole("group", { name: "Purchase card" });

  // The Permissions card says the rule in one line.
  await detail.getByRole("link", { name: "Open Buyer's profile" }).click();
  const panel = page.getByRole("complementary", { name: "Buyer's profile" });
  await openFold(panel, "Permissions");
  await expect(panel.getByText("In your chat, a purchase you ask for runs if it costs up to €50; above that it asks once.")).toBeVisible(SLOW);

  try {
    // 1. €12 is under the limit and your words ask for it: bought with no card, and the chat says so.
    await say(page, "Buyer", "Buy the blue mug on shop.test");
    await expect(detail.getByText("Bought the blue mug.")).toBeVisible(SLOW);
    await expect(detail.getByText(ON_YOUR_WORD)).toBeVisible(SLOW);
    await expect(card).toHaveCount(0);

    // 2. €120 is over the limit: the Purchase card shows the site, the amount and Up to 120; Allow buys it.
    await say(page, "Buyer", "Now buy the big set too");
    await expect(card).toBeVisible(SLOW);
    await expect(card).toContainText("shop.test");
    await expect(card).toContainText("€120");
    await expect(card.getByRole("textbox", { name: "Up to" })).toHaveValue("120");
    await expect(detail.getByText(ALLOWED)).toHaveCount(0);
    await card.getByRole("button", { name: "Allow", exact: true }).click();
    await expect(detail.getByText(ALLOWED)).toBeVisible(SLOW);
    await expect(detail.getByText("Bought the big set.")).toBeVisible(SLOW);

    // 3. Settings → Spend limit 0: every purchase asks, the €12 mug too. Don't allow buys nothing.
    await page.getByRole("button", { name: "Settings", exact: true }).click();
    const settings = page.getByRole("dialog", { name: "Settings" });
    const limit = settings.getByRole("textbox", { name: "Spend limit" });
    await expect(limit).toHaveValue(String(DEFAULT_LIMIT), SLOW);
    await limit.fill("0");
    await settings.getByRole("button", { name: "Save", exact: true }).click();
    await expect(settings.getByRole("button", { name: "Save", exact: true })).toHaveCount(0, SLOW);
    await page.keyboard.press("Escape");
    await expect(settings).toBeHidden(SLOW);

    await say(page, "Buyer", "Buy the mug again");
    await expect(card).toBeVisible(SLOW);
    await expect(card).toContainText("€12");
    await expect(card.getByRole("textbox", { name: "Up to" })).toHaveValue("12");
    await card.getByRole("button", { name: "Don't allow", exact: true }).click();
    await expect(detail.getByText("I didn't buy it.")).toBeVisible(SLOW);
    await expect(detail.getByText(ON_YOUR_WORD)).toHaveCount(1);   // still only the first purchase's line
  } finally {
    await api(page, "PUT", LIMIT_PATH, { limit: DEFAULT_LIMIT });   // the account is shared by every spec
  }
});
