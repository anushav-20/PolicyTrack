import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, email: string) {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("Password123!");
  await page.getByRole("button", { name: "Sign in" }).last().click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
}

test("member searches bills and opens a watchlist", async ({ page }) => {
  await signIn(page, "member@policytrack.dev");
  await expect(page.getByText("Tracked bills")).toBeVisible();
  await page.getByRole("link", { name: "Bills" }).click();
  await page.getByRole("button", { name: "CA", exact: true }).click();
  await expect(page.getByRole("link", { name: /^CA / }).first()).toBeVisible();
  await page.getByRole("link", { name: "Watchlists" }).click();
  await page.getByRole("link", { name: /Priority: Clean Energy/ }).click();
  await expect(page.getByRole("button", { name: "Export PDF" })).toBeVisible();
});

test("member comments on a bill", async ({ page }) => {
  await signIn(page, "member@policytrack.dev");
  await page.getByRole("link", { name: "Bills" }).click();
  await page.getByRole("link", { name: /^(CA|CO|NY|WA|MI|AZ) / }).first().click();
  const text = `Brief the sponsor's office (${Date.now()})`;
  await page.getByLabel("Comment").fill(text);
  await page.getByRole("button", { name: "Comment", exact: true }).click();
  await expect(page.getByText(text)).toBeVisible();
});

test("viewer is read-only", async ({ page }) => {
  await signIn(page, "viewer@policytrack.dev");
  await page.getByRole("link", { name: "Bills" }).click();
  await page.getByRole("link", { name: /^(CA|CO|NY|WA|MI|AZ) / }).first().click();
  await expect(page.getByRole("heading", { name: "Team discussion" })).toBeVisible();
  await expect(page.getByLabel("Comment")).toHaveCount(0);
});
