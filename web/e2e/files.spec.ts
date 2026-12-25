import { expect, test } from "@playwright/test";
import { createBot, detailPane, signIn } from "./helpers";

// Files to bots (owner, 2026-12-17): attach a text file, send it with no words, the chip shows, and its link downloads.
test("a file waits above the composer, goes with the message, shows as a chip and downloads", async ({ page }) => {
  await signIn(page);
  await createBot(page, "Reader", "Reads files");
  const detail = detailPane(page);
  await page.getByLabel("Attach a file").setInputFiles({
    name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("Remember the milk.\n"),
  });
  await expect(detail.getByText("notes.txt · 19 B")).toBeVisible();
  await detail.getByPlaceholder("Message Reader").press("Enter");
  const chip = detail.getByRole("link", { name: /notes\.txt/ });
  await expect(chip).toBeVisible();
  await expect(detail.getByText("notes.txt · 19 B")).toHaveCount(0);
  const href = await chip.getAttribute("href");
  const response = await page.request.get(href!);
  expect(response.ok()).toBe(true);
  expect(response.headers()["content-disposition"]).toContain("attachment");
  expect(await response.text()).toBe("Remember the milk.\n");
});
