import { expect, test } from "@playwright/test";

test("hosted demo roles complete a sample grievance without calling the live API", async ({ page }) => {
  await page.route("**/api/config", route => route.fulfill({ json: { demo: false, speech: false } }));
  await page.goto("/");
  await page.getByRole("link", { name: "Try demo" }).click();
  await expect(page).toHaveURL(/\/demo$/);
  await expect(page.getByRole("heading", { name: "Demo sign-in" })).toBeVisible();

  const apiRequests: string[] = [];
  page.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/api/")) apiRequests.push(path);
  });

  await page.getByRole("button", { name: /^Field worker/ }).click();
  await expect(page.getByRole("button", { name: "Submit sample grievance" })).toHaveCount(0);
  await page.getByRole("button", { name: /^Citizen/ }).click();
  await page.getByRole("button", { name: "Submit sample grievance" }).click();
  await expect(page.getByRole("status")).toContainText("Awaiting routing review");
  await page.reload();
  await expect(page.getByRole("status")).toContainText("Awaiting routing review");

  await page.getByRole("button", { name: /^Department officer/ }).click();
  await page.getByRole("button", { name: "Approve route and assign team" }).click();
  await page.getByRole("button", { name: /^Supervisor/ }).click();
  await page.getByRole("button", { name: "Record sample before photo" }).click();
  await page.getByRole("button", { name: /^Field worker/ }).click();
  await page.getByRole("button", { name: "Start repair" }).click();
  await page.getByRole("button", { name: "Report repair completed" }).click();
  await page.getByRole("button", { name: /^Supervisor/ }).click();
  await page.getByRole("button", { name: "Record sample after photo and verify" }).click();
  await page.getByRole("button", { name: /^Citizen/ }).click();
  await page.getByRole("button", { name: "Accept repair and close case" }).click();

  await expect(page.getByRole("status")).toContainText("Closed");
  await expect(page.getByRole("listitem")).toHaveCount(7);
  await page.getByRole("button", { name: "Restart demo" }).click();
  await expect(page.getByRole("status")).toContainText("Draft");
  expect(apiRequests).toEqual([]);
});
