import { expect, test } from "@playwright/test";
import { api, createBot, detailPane, say, signIn } from "./helpers";

// The Bot brain against the scripted gateway: a remembered fact shows on the Memories tab, the bot filter keeps
// it, and the sidebar opens the page.
const FACT = "Bea waters the ferns on Sundays";

test("the Bot brain lists what bots remember, for every bot or one", async ({ page }) => {
  await signIn(page);
  await createBot(page, "Fern", "Looks after the plants");
  await say(page, "Fern", `Remember that ${FACT}`);
  await expect(detailPane(page).getByText(`Remembered: ${FACT}`)).toBeVisible();

  await page.getByRole("link", { name: "Bot brain" }).click();
  await expect(page.getByRole("heading", { name: "Bot brain" })).toBeVisible();
  await page.getByRole("tab", { name: "Memories" }).click();
  await expect(page.getByRole("region", { name: "Memories" })).toContainText(FACT);

  await page.getByRole("combobox", { name: "Show bot" }).click();
  await page.getByRole("option", { name: "Fern" }).click();
  await expect(page).toHaveURL(/tab=memories&bot=/);
  await page.getByRole("searchbox", { name: "Search memories" }).fill("no such words here");
  await expect(page.getByText("No memories match those words.")).toBeVisible();

  const body = await api(page, "GET", "/api/brain/memories") as { total: number };
  expect(body.total).toBeGreaterThan(0);
  await page.getByRole("tab", { name: "Decisions" }).click();
  await expect(page.getByText(/No decisions yet/)).toBeVisible();
});
