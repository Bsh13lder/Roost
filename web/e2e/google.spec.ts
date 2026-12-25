import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

// Google accounts (Google mail and Drive, task 7) on the scripted Google (ROOST_GOOGLE=fake): the sign-in address is
// Roost's own callback with a fake code, so Google is never opened. Save the two codes, sign in, come back
// Connected, then Disconnect inside the sheet.
const FIRST_CODE = "123456789012-abcdefghij0123456789.apps.googleusercontent.com";

test("save the two codes, sign in, come back Connected, then disconnect", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByRole("button", { name: /^Google accounts/ }).click();
  const sheet = page.getByRole("dialog", { name: "Google accounts" });
  await expect(sheet.getByRole("heading", { name: "Make your Google app" })).toBeVisible();
  await expect(sheet.getByRole("button", { name: "Sign in with Google" })).toBeDisabled();

  await sheet.getByLabel("First code").fill(FIRST_CODE);
  await sheet.getByLabel("Second code").fill("GOCSPX-fake-second-code");
  await sheet.getByRole("button", { name: "Save the two codes" }).click();
  await expect(sheet.getByText("Saved. Do the last step, then sign in below.")).toBeVisible();

  await sheet.getByRole("textbox", { name: "Name" }).fill("Work");
  await sheet.getByRole("button", { name: "Sign in with Google" }).click();
  await page.waitForURL(/\?google=connected/);

  const back = page.getByRole("dialog", { name: "Google accounts" });
  await expect(back.getByText("Connected. Your main bot can use it now.")).toBeVisible();
  const row = back.getByRole("listitem", { name: "Work" });
  await expect(row.getByText("owner@example.com")).toBeVisible();
  await expect(row.getByText("Connected", { exact: true })).toBeVisible();
  await expect(row.getByText("Gmail", { exact: true })).toBeVisible();

  await row.getByRole("button", { name: "Disconnect" }).click();
  await row.getByRole("button", { name: "Yes, disconnect" }).click();
  await expect(back.getByRole("listitem", { name: "Work" })).toHaveCount(0);

  await back.getByRole("button", { name: "Close" }).click();
  await expect(page).toHaveURL(/\/$/);
});
