import { expect, test, type Page } from "@playwright/test";

async function regionalStaff(page: Page, role: string) {
  await page.goto("/");
  await page.getByText("Open a state department workspace", { exact: true }).click();
  await page.getByLabel("Staff state or union territory").selectOption("S-29");
  await page.getByLabel("Staff department").selectOption({ label: "Demo Roads" });
  await page.getByLabel("Staff role").selectOption(role);
  await page.getByRole("button", { name: "Open workspace" }).click();
  await expect(page.locator(".division-context").getByText(role === "department_head" ? "Karnataka" : "Karnataka dispatch",
    { exact: true })).toBeVisible();
}

test("automatic assignment, supervisor GPS verification and department appeal", async ({ browser, page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Report a civic issue" })).toBeVisible();
  await expect.poll(() => page.getByRole("img", { name: /Field inspector discussing/ })
    .evaluate(photo => (photo as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await page.screenshot({ path: "test-results/public-portal.png", fullPage: true });
  await page.getByRole("button", { name: "View my grievances" }).click();
  await page.getByRole("button", { name: "Department sections" }).click();
  for (const department of ["Demo Roads", "Demo Water", "Demo Sanitation", "Demo Health"]) {
    await expect(page.getByRole("heading", { name: department, exact: true })).toBeVisible();
  }
  await page.getByRole("button", { name: "My grievances" }).click();
  await page.getByRole("button", { name: "New grievance" }).click();
  await page.getByLabel("Describe the issue").fill("There is a deep pothole in the left lane near Market Junction. Drivers are swerving around it.");
  await page.getByLabel("Impact of this issue").selectOption("community");
  await page.getByRole("button", { name: "Review details" }).click();
  await expect(page.getByText("Which taluka is the incident in?")).toBeVisible();
  await page.getByRole("combobox", { name: "State or union territory", exact: true }).selectOption("S-29");
  await page.getByRole("combobox", { name: "District", exact: true }).selectOption("D-525");
  await page.getByRole("combobox", { name: "Incident taluk", exact: true }).selectOption("T-5542");
  await page.getByRole("combobox", { name: "Hobli (optional)", exact: true }).selectOption("H-KA-200102");
  await page.getByLabel("What is the nearest landmark, facility, or asset?").fill("Market Junction");
  await page.getByLabel("Which part of the road is affected?").fill("Left lane");
  await page.getByRole("button", { name: "Review details" }).click();
  const consent = page.getByRole("checkbox", { name: "I confirm that these details describe the incident." });
  await expect(consent).toBeEnabled();
  await expect(page.locator('input[type="file"][accept*="image"]')).toHaveCount(0);
  await page.context().setGeolocation({ latitude: 13.03, longitude: 77.57, accuracy: 200 });
  await page.getByRole("button", { name: "Open camera for before photo (optional)" }).click();
  await page.getByRole("button", { name: "Take GPS photo" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Location accuracy must be within 100 metres" })).toBeVisible();
  await page.context().setGeolocation({ latitude: 13.03, longitude: 77.57, accuracy: 10 });
  await page.getByRole("button", { name: "Take GPS photo" }).click();
  await expect(page.getByAltText("Captured proof preview")).toBeVisible();
  await consent.check();
  await page.getByRole("button", { name: "Submit grievance" }).click();
  await expect(page.getByRole("heading", { name: /Potholes/ })).toBeVisible();
  await expect(page.getByRole("list", { name: "Grievance progress" }).locator("[aria-current=step]")).toHaveText("Department review");
  await expect(page.locator(".case-title").getByText("P1 High impact", { exact: true })).toBeVisible();
  await expect(page.getByText(/Karnataka › Bengaluru Urban › Bengaluru North › Kasaba-2/)).toBeVisible();
  const reference = (await page.locator(".case-title .reference").innerText()).trim();
  await expect(page.getByAltText("Before evidence, work cycle 1")).toBeVisible();

  const supervisor = await browser.newPage({
    geolocation: { latitude: 13.03, longitude: 77.57, accuracy: 10 }, permissions: ["geolocation"],
  });
  await regionalStaff(supervisor, "supervisor");
  await supervisor.getByRole("button", { name: reference }).click();
  await expect(supervisor.getByText("Field team assigned", { exact: true })).toBeVisible();
  const worker = await browser.newPage();
  await regionalStaff(worker, "worker");
  await worker.getByRole("button", { name: reference }).click();
  await expect(worker.getByRole("button", { name: "Start work" })).toBeDisabled();
  await supervisor.getByRole("button", { name: "Open camera for supervisor before photo" }).click();
  await supervisor.getByRole("button", { name: "Take GPS photo" }).click();
  await supervisor.getByRole("button", { name: "Save GPS photo" }).click();
  await worker.getByRole("button", { name: "Start work" }).click();
  await worker.getByLabel("Decision or progress notes").fill("Finished the left lane resurfacing.");
  await worker.getByRole("button", { name: "Send to supervisor for inspection" }).click();
  await expect(supervisor.getByRole("heading", { name: "Supervisor inspection" })).toBeVisible();
  await supervisor.getByLabel("Inspection notes").fill("I checked the repaired road and confirmed the surface is level.");
  await expect(supervisor.getByRole("button", { name: "Verify work and notify citizen" })).toBeDisabled();
  await supervisor.getByRole("button", { name: "Open camera for supervisor after photo" }).click();
  await supervisor.getByRole("button", { name: "Take GPS photo" }).click();
  await supervisor.getByRole("button", { name: "Save GPS photo" }).click();
  await expect(supervisor.getByAltText("Supervisor after evidence, work cycle 1")).toBeVisible();
  await expect(supervisor.getByText(/GPS within 10 m/)).toHaveCount(3);
  await supervisor.getByRole("button", { name: "Verify work and notify citizen" }).click();
  await expect(page.getByRole("button", { name: "Accept work" })).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "Accept work" }).click();
  await expect(page.locator(".case-title").getByText("Closed", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByAltText("Supervisor after evidence, work cycle 1")).toBeVisible();
  await expect(page.locator(".case-title").getByText("Closed", { exact: true })).toBeVisible();
  await page.screenshot({ path: "test-results/citizen-closed.png", fullPage: true });

  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("link", { name: "Track a grievance" }).click();
  await page.getByLabel("Grievance reference").fill(` ${reference.toLowerCase()} `);
  await page.getByRole("button", { name: "Find grievance" }).click();
  await expect(page.locator(".case-title .reference")).toHaveText(reference);
  const outside = await browser.newPage();
  await outside.goto("/");
  await outside.getByText("Other demo accounts", { exact: true }).click();
  await outside.getByRole("button", { name: /^Second citizen/ }).click();
  await expect(outside.getByRole("heading", { name: "My grievances" })).toBeVisible();
  await outside.goto(`/?case=${reference}`);
  await expect(outside.getByRole("heading", { name: "Grievance unavailable" })).toBeVisible();
  await outside.close();

  await page.getByRole("navigation", { name: "Workspace navigation" }).getByRole("button", { name: "Notifications" }).click();
  const notice = page.locator(".notification").filter({ hasText: reference }).first();
  await notice.getByRole("button", { name: "Open grievance" }).click();
  await expect(page.locator(".case-title .reference")).toHaveText(reference);
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Notifications" })).toBeVisible();
  await expect(notice.getByRole("button", { name: "Mark read" })).toHaveCount(0);
  await page.goForward();
  await expect(page.locator(".case-title .reference")).toHaveText(reference);

  await page.getByText("Request higher review", { exact: true }).click();
  await page.getByLabel("What should the reviewer examine?").fill("The road edge beside the repair is still dangerous.");
  await page.getByRole("button", { name: "Send review request" }).click();
  await expect(page.getByText("Citizen appeal", { exact: true })).toBeVisible();
  const head = await browser.newPage();
  await regionalStaff(head, "department_head");
  await head.getByRole("checkbox", { name: "My higher reviews" }).check();
  await head.getByRole("button", { name: reference }).click();
  await head.getByRole("button", { name: "Acknowledge review" }).click();
  await head.getByLabel("Review outcome").selectOption("corrective");
  await head.getByLabel("Decision and reasons").fill("Reinspect the verge and repair the full road edge.");
  await head.getByRole("button", { name: "Record review decision" }).click();
  await expect(page.locator(".case-title").getByText("Corrective action", { exact: true })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByAltText("Supervisor after evidence, work cycle 1")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Back to grievances" }).click();
  await expect(page.getByRole("table", { name: "Grievances" }).getByRole("button", { name: reference })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: "test-results/mobile-citizen-queue.png", fullPage: true });
  await head.close();
  await worker.close();
  await supervisor.close();
});

test("mobile navigation and scoped account switching", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Report a civic issue" })).toBeVisible();
  await expect.poll(() => page.getByRole("img", { name: /Field inspector discussing/ })
    .evaluate(photo => (photo as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: "test-results/mobile-portal.png", fullPage: true });
  await page.getByRole("link", { name: "Staff access" }).click();
  await page.getByText("Other demo accounts", { exact: true }).click();
  await page.getByRole("button", { name: /^Electricity officer Review/ }).click();
  await expect(page.getByRole("heading", { name: "Grievance queue" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "No grievances yet" })).toBeVisible();
  await page.getByRole("button", { name: "Department sections" }).click();
  await expect(page.getByRole("heading", { name: "Demo Electricity" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Demo Roads" })).toHaveCount(0);
  await page.getByRole("button", { name: "Grievance queue" }).click();
  await expect(page.getByRole("navigation", { name: "Workspace navigation" }).getByRole("button", { name: "Grievance queue" })).toBeVisible();
  const overflows = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  expect(overflows).toBe(false);
  await page.screenshot({ path: "test-results/mobile-officer.png", fullPage: true });
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Report a civic issue" })).toBeVisible();
  await page.getByRole("button", { name: "Report an issue", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Report an issue", exact: true })).toBeVisible();
});

test("homepage department reporting, reference errors and authority access", async ({ page }) => {
  await page.goto("/");
  const departments = page.getByRole("region", { name: "Report by department" });
  for (const department of ["Demo Roads", "Demo Water", "Demo Sanitation", "Demo Health"]) {
    await expect(departments.getByRole("button", { name: department })).toBeVisible();
  }
  await departments.getByRole("button", { name: "Demo Water" }).click();
  await expect(page.getByRole("button", { name: "Show all categories" })).toBeVisible();
  await expect(page.locator(".page-title")).toContainText("Demo Water");
  await page.reload();
  await expect(page.locator(".page-title")).toContainText("Demo Water");
  await page.getByRole("button", { name: "Show all categories" }).click();
  await expect(page.getByRole("button", { name: "Show all categories" })).toHaveCount(0);
  await page.getByRole("button", { name: "Sign out" }).click();

  await page.getByLabel("Grievance reference").fill("missing");
  await page.getByRole("button", { name: "Find grievance" }).click();
  await expect(page.getByRole("region", { name: "Track a grievance" }).getByRole("alert")).toContainText("beginning with GRV-");
  await page.getByLabel("Grievance reference").fill("GRV-DOES-NOT-EXIST");
  await page.getByRole("button", { name: "Find grievance" }).click();
  await expect(page.getByRole("heading", { name: "Grievance unavailable" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();

  await page.getByRole("link", { name: "Staff access" }).click();
  await page.getByText("Open a state department workspace", { exact: true }).click();
  await page.getByLabel("Staff role").selectOption("district_authority");
  await page.getByLabel("Staff state or union territory").selectOption("S-29");
  await expect(page.getByLabel("Staff department")).toHaveCount(0);
  await page.getByLabel("Staff district").selectOption("D-525");
  await page.getByRole("button", { name: "Open workspace" }).click();
  await expect(page.getByRole("heading", { name: "District oversight" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();

  await page.getByText("Open a state department workspace", { exact: true }).click();
  await page.getByLabel("Staff role").selectOption("state_authority");
  await page.getByLabel("Staff state or union territory").selectOption("S-29");
  await expect(page.getByLabel("Staff district")).toHaveCount(0);
  await page.getByRole("button", { name: "Open workspace" }).click();
  await expect(page.getByRole("heading", { name: "State oversight" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();

  await page.getByText("Other demo accounts", { exact: true }).click();
  await page.getByRole("button", { name: /^Platform admin/ }).click();
  await page.getByRole("button", { name: "Department directory" }).click();
  await expect(page.getByRole("heading", { name: "Department directory" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Department directory" })).toBeVisible();
  const waterDirectory = page.locator(".directory-item").filter({ hasText: /^Demo Water · \d+ divisions/ });
  await waterDirectory.getByText(/^Demo Water · \d+ divisions$/).click();
  await expect(waterDirectory.getByText(/active staff/)).toBeVisible();
});

test("confirmation shows missing details and requires a fresh review after edits", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Report an issue", exact: true }).click();
  await page.getByLabel("Describe the issue").fill("There is a pipeline leakage near the public market.");
  await page.getByLabel("Category (optional)").selectOption({ label: "Water Supply · Pipeline leakage" });
  await page.getByRole("combobox", { name: "State or union territory", exact: true }).selectOption("S-29");
  await page.getByRole("combobox", { name: "District", exact: true }).selectOption("D-525");
  await page.getByRole("combobox", { name: "Incident taluk", exact: true }).selectOption("T-5542");
  await page.getByRole("button", { name: "Review details", exact: true }).click();

  const consent = page.getByRole("checkbox", { name: "I confirm that these details describe the incident." });
  const submit = page.getByRole("button", { name: "Submit grievance" });
  const duration = page.getByLabel("How long has the issue persisted?");
  await expect(consent).toBeDisabled();
  await page.getByRole("link", { name: "How long has the issue persisted?" }).click();
  await expect(duration).toBeFocused();
  await duration.fill("Three days");
  await page.getByLabel("What is the nearest landmark, facility, or asset?").fill("Public market");
  await expect(consent).toBeDisabled();
  await page.getByRole("button", { name: "Review updated details" }).click();
  await expect(consent).toBeEnabled();
  await consent.check();
  await expect(submit).toBeEnabled();

  await duration.fill("Four days");
  await expect(consent).not.toBeChecked();
  await expect(submit).toBeDisabled();
  await page.getByRole("button", { name: "Review updated details" }).click();
  await consent.check();
  await submit.click();
  await expect(page.getByRole("heading", { name: /Pipeline leakage/ })).toBeVisible();
  await expect(page.getByText("Four days", { exact: true })).toBeVisible();
});
