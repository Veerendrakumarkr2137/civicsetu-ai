import { expect, test, type Browser, type BrowserContextOptions, type Page } from "@playwright/test";
import { setTimeout as delay } from "node:timers/promises";

async function allowSignInRetry(page: Page) {
  // The suite shares a loopback address across all demo roles. Honor the API's sign-in limit.
  await page.route("**/api/auth/demo/**", async route => {
    let response = await route.fetch();
    const wait = Number(response.headers()["retry-after"]);
    if (response.status() === 429 && wait > 0 && wait <= 60) {
      await response.dispose();
      await delay(wait * 1000);
      response = await route.fetch();
    }
    await route.fulfill({ response });
  });
}

test.beforeEach(({ page }) => allowSignInRetry(page));

async function demoPage(browser: Browser, options?: BrowserContextOptions) {
  const page = await browser.newPage(options);
  await allowSignInRetry(page);
  return page;
}

function hasGpsStamp(photo: HTMLImageElement) {
  if (!photo.complete || !photo.naturalWidth || !photo.naturalHeight) return false;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const drawing = canvas.getContext("2d");
  if (!drawing) return false;
  drawing.drawImage(photo, photo.naturalWidth - 5, photo.naturalHeight - 5, 1, 1, 0, 0, 1, 1);
  const [red, green, blue] = drawing.getImageData(0, 0, 1, 1).data;
  return Math.abs(red - 20) <= 8 && Math.abs(green - 38) <= 8 && Math.abs(blue - 32) <= 8;
}

async function regionalStaff(page: Page, role: string) {
  await office(page, role, "Demo Roads");
  await expect(page.locator(".division-context").getByText(role === "department_head" ? "Karnataka" : "Karnataka dispatch",
    { exact: true })).toBeVisible();
}

async function fileExample(page: Page, name: string) {
  await page.getByText("Try a sample grievance", { exact: true }).click();
  await page.getByRole("button", { name, exact: true }).click();
  const consent = page.getByRole("checkbox", { name: "I confirm that these details describe the incident." });
  await expect(consent).toBeEnabled();
  await consent.check();
  await page.getByRole("button", { name: "Submit grievance" }).click();
  await expect(page.locator(".case-title .reference")).toBeVisible();
  return (await page.locator(".case-title .reference").innerText()).trim();
}

async function office(page: Page, role: string, department?: string) {
  await page.goto("/");
  await page.getByText("Open a state department workspace", { exact: true }).click();
  await page.getByLabel("Staff role").selectOption(role);
  await page.getByLabel("Staff state or union territory").selectOption("S-29");
  if (department) await page.getByLabel("Staff department").selectOption({ label: department });
  if (role === "district_authority") await page.getByLabel("Staff district").selectOption("D-525");
  await page.getByRole("button", { name: "Open workspace" }).click();
}

test("automatic assignment, supervisor GPS verification and department appeal", async ({ browser, page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Report a civic issue" })).toBeVisible();
  await expect.poll(() => page.getByRole("img", { name: /Field inspectors discussing/ })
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
  const preview = page.getByAltText("Captured proof preview");
  await expect(preview).toBeVisible();
  await expect.poll(() => preview.evaluate(hasGpsStamp)).toBe(true);
  await preview.screenshot({ path: "test-results/gps-proof-preview.png" });
  await consent.check();
  await page.getByRole("button", { name: "Submit grievance" }).click();
  await expect(page.getByRole("heading", { name: /Potholes/ })).toBeVisible();
  await expect(page.getByRole("list", { name: "Grievance progress" }).locator("[aria-current=step]")).toHaveText("Department review");
  await expect(page.locator(".case-title").getByText("P1 High impact", { exact: true })).toBeVisible();
  await expect(page.getByText(/Karnataka › Bengaluru Urban › Bengaluru North › Kasaba-2/)).toBeVisible();
  const reference = (await page.locator(".case-title .reference").innerText()).trim();
  await expect(page.getByAltText("Before evidence, work cycle 1")).toBeVisible();

  const supervisor = await demoPage(browser, {
    geolocation: { latitude: 13.03, longitude: 77.57, accuracy: 10 }, permissions: ["geolocation"],
  });
  await regionalStaff(supervisor, "supervisor");
  await supervisor.getByRole("link", { name: reference }).click();
  await expect(supervisor.getByText("Field team assigned", { exact: true })).toBeVisible();
  await supervisor.screenshot({ path: "test-results/demo-assignment.png" });
  const worker = await demoPage(browser);
  await regionalStaff(worker, "worker");
  await worker.getByRole("link", { name: reference }).click();
  await expect(worker.getByRole("button", { name: "Start work" })).toBeDisabled();
  await supervisor.getByRole("button", { name: "Open camera for supervisor before photo" }).click();
  await supervisor.context().setGeolocation({ latitude: 13.03, longitude: 77.57, accuracy: 10 });
  await supervisor.getByRole("button", { name: "Take GPS photo" }).click();
  await supervisor.getByRole("button", { name: "Save GPS photo" }).click();
  await worker.getByRole("button", { name: "Start work" }).click();
  await worker.getByLabel("Decision or progress notes").fill("Finished the left lane resurfacing.");
  await worker.getByRole("button", { name: "Send to supervisor for inspection" }).click();
  await expect(supervisor.getByRole("heading", { name: "Supervisor inspection" })).toBeVisible();
  await supervisor.getByLabel("Inspection notes").fill("I checked the repaired road and confirmed the surface is level.");
  await expect(supervisor.getByRole("button", { name: "Verify work and notify citizen" })).toBeDisabled();
  await supervisor.getByRole("button", { name: "Open camera for supervisor after photo" }).click();
  await supervisor.context().setGeolocation({ latitude: 13.0301, longitude: 77.5701, accuracy: 10 });
  await supervisor.getByRole("button", { name: "Take GPS photo" }).click();
  await supervisor.getByRole("button", { name: "Save GPS photo" }).click();
  await expect(supervisor.getByAltText("Supervisor after evidence, work cycle 1")).toBeVisible();
  await expect(supervisor.getByText(/GPS within 10 m/)).toHaveCount(3);
  await supervisor.getByRole("heading", { name: "Resolution evidence" }).scrollIntoViewIfNeeded();
  await supervisor.screenshot({ path: "test-results/demo-inspection.png" });
  await supervisor.getByRole("button", { name: "Verify work and notify citizen" }).click();
  await expect(page.getByRole("button", { name: "Accept work" })).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "Accept work" }).click();
  await expect(page.locator(".case-title").getByText("Closed", { exact: true })).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "test-results/demo-closed.png" });
  await page.reload();
  const savedPhoto = page.getByAltText("Supervisor after evidence, work cycle 1");
  await expect(savedPhoto).toBeVisible();
  await savedPhoto.evaluate(photo => photo.scrollIntoView({ block: "center" }));
  await expect.poll(() => savedPhoto.evaluate(hasGpsStamp)).toBe(true);
  await expect(page.locator(".case-title").getByText("Closed", { exact: true })).toBeVisible();
  await page.screenshot({ path: "test-results/citizen-closed.png", fullPage: true });

  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("link", { name: "Track a grievance" }).click();
  await page.getByLabel("Grievance reference").fill(` ${reference.toLowerCase()} `);
  await page.getByRole("button", { name: "Find grievance" }).click();
  await expect(page.locator(".case-title .reference")).toHaveText(reference);
  const outside = await demoPage(browser);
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
  const head = await demoPage(browser);
  await regionalStaff(head, "department_head");
  await head.getByRole("checkbox", { name: "My higher reviews" }).check();
  await head.getByRole("link", { name: reference }).click();
  await head.getByRole("button", { name: "Acknowledge review" }).click();
  await head.getByLabel("Review outcome").selectOption("corrective");
  await head.getByLabel("Decision and reasons").fill("Reinspect the verge and repair the full road edge.");
  await head.getByRole("button", { name: "Record review decision" }).click();
  await expect(page.locator(".case-title").getByText("Corrective action", { exact: true })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByAltText("Supervisor after evidence, work cycle 1")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Back to grievances" }).click();
  await expect(page.getByRole("table", { name: "Grievances" }).getByRole("link", { name: reference })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: "test-results/mobile-citizen-queue.png", fullPage: true });
  await head.close();
  await worker.close();
  await supervisor.close();
});

test("mobile navigation and scoped account switching", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Report a civic issue" })).toBeVisible();
  await expect(page.locator(".portal-intro")).toHaveCSS("animation-name", "none");
  await expect.poll(() => page.getByRole("img", { name: /Field inspectors discussing/ })
    .evaluate(photo => (photo as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 768, height: 900 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(768);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "test-results/mobile-portal.png", fullPage: true });
  await page.getByRole("link", { name: "Help", exact: true }).click();
  await expect(page).toHaveURL(/#citizen-help$/);
  const question = page.getByText("What if I lose my tracking reference?", { exact: true });
  await question.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Sign in to the account that filed the report.", { exact: false })).toBeVisible();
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
  let directoryUnavailable = true;
  await page.route("**/api/admin/directory", route => directoryUnavailable ? route.fulfill({
    status: 503, json: { detail: "The directory is temporarily unavailable." },
  }) : route.continue());
  const directory = page.getByRole("button", { name: "Department directory" });
  const directoryError = page.getByRole("alert").filter({ hasText: "The directory is temporarily unavailable." });
  await directory.click();
  await expect(page.getByRole("heading", { name: "Department directory" })).toBeVisible();
  await expect(directoryError).toBeVisible();
  directoryUnavailable = false;
  await page.getByRole("button", { name: "Grievance queue" }).click();
  await directory.click();
  await expect(page.getByText(/^Demo Water · \d+ divisions$/)).toBeVisible();
  await expect(directoryError).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Department directory" })).toBeVisible();
  const waterDirectory = page.locator(".directory-item").filter({ hasText: /^Demo Water · \d+ divisions/ });
  await waterDirectory.getByText(/^Demo Water · \d+ divisions$/).click();
  await expect(waterDirectory.getByText(/active staff/)).toBeVisible();
});

test("live updates recover after an outage without a new revision", async ({ page }) => {
  let unavailable = false;
  await page.route("**/api/sync", route => unavailable ? route.fulfill({
    status: 503, json: { detail: "Live updates are temporarily unavailable." },
  }) : route.fulfill({ json: { revision: ["unchanged"] } }));
  await page.goto("/");
  await page.getByRole("button", { name: "View my grievances" }).click();
  const live = page.getByText("Live updates", { exact: true });
  const syncError = page.getByRole("alert").filter({ hasText: "Live updates are temporarily unavailable." });
  await expect(live).toBeVisible();
  unavailable = true;
  await expect(syncError).toBeVisible({ timeout: 12_000 });
  await expect(page.getByText("Waiting for updates", { exact: true })).toBeVisible();
  unavailable = false;
  await expect(live).toBeVisible({ timeout: 12_000 });
  await expect(syncError).toHaveCount(0);
});

test("judging examples keep protected intake in review and link duplicate reports", async ({ browser, page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Report an issue", exact: true }).click();
  const routine = await fileExample(page, "Routine pothole report");
  const incident = await page.getByText(/^INC-[A-Z0-9]+$/).innerText();
  await page.screenshot({ path: "test-results/demo-first-reference.png" });

  const neighbor = await demoPage(browser);
  await neighbor.goto("/");
  await neighbor.getByText("Other demo accounts", { exact: true }).click();
  await neighbor.getByRole("button", { name: /^Second citizen/ }).click();
  await neighbor.getByRole("navigation", { name: "Workspace navigation" }).getByRole("button", { name: "Report an issue" }).click();
  const related = await fileExample(neighbor, "Related pothole report");
  expect(related).not.toBe(routine);
  await expect(neighbor.getByText(incident, { exact: true })).toBeVisible();
  await neighbor.screenshot({ path: "test-results/demo-second-reference.png" });
  await neighbor.close();

  await page.getByRole("navigation", { name: "Workspace navigation" }).getByRole("button", { name: "Report an issue" }).click();
  const protectedReference = await fileExample(page, "Exposed live wire");
  await expect(page.locator(".case-title").getByText("Human review required", { exact: true })).toBeVisible();
  await expect(page.getByText(/Immediate safety risk requires a human decision/)).toBeVisible();
  await page.screenshot({ path: "test-results/demo-protected.png" });
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByText("Other demo accounts", { exact: true }).click();
  await page.getByRole("button", { name: /^Platform admin/ }).click();
  await page.getByRole("button", { name: "Workflow traces", exact: true }).click();
  const trace = page.locator(".directory-item").filter({ hasText: protectedReference }).first();
  await trace.locator("summary").click();
  await expect(trace.getByText("Human review required", { exact: true }).first()).toBeVisible();
  await expect(trace.getByText(/east gate/i)).toHaveCount(0);
  await page.screenshot({ path: "test-results/demo-trace.png" });
});

test("a confirmed case can be tracked and opened for routing review in the correct workspace", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Browse all \d+ departments/ }).click();
  await expect(page.getByRole("heading", { name: "Department sections" })).toBeVisible();
  await page.getByLabel("Find a department").fill("Electricity");
  await expect(page.getByRole("heading", { name: "Demo Electricity" })).toBeVisible();
  await page.getByRole("navigation", { name: "Workspace navigation" }).getByRole("button", { name: "Report an issue" }).click();
  const reference = await fileExample(page, "Exposed live wire");
  const receipt = page.getByRole("region", { name: "Tracking receipt" });
  await expect(receipt).toContainText("Routing review · Demo Electricity");
  await expect(receipt).toContainText(reference);

  await page.getByRole("button", { name: "Switch demo workspace" }).click();
  await expect(page.getByText(`Sign in with an account that can open ${reference}.`)).toBeVisible();
  await page.getByText("Other demo accounts", { exact: true }).click();
  await page.getByRole("button", { name: /^Platform admin/ }).click();
  await expect(page.locator(".case-title .reference")).toHaveText(reference);
  await expect(page.getByLabel("Verified category")).toHaveValue("DEMO-C010");
  await page.getByRole("button", { name: "Routing review", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Routing review", exact: true })).toBeVisible();
  await page.getByRole("link", { name: reference, exact: true }).click();
  await page.reload();
  await expect(page.locator(".case-title .reference")).toHaveText(reference);
  await page.getByLabel("Decision or progress notes").fill("DO");
  await expect(page.getByRole("button", { name: "Approve routing" })).toBeDisabled();
  await expect(page.getByText(/Enter at least 5 characters explaining why this route is correct/)).toBeVisible();
  await page.getByLabel("Decision or progress notes").fill("Verified the receiving electricity division for the reported location.");
  await page.getByRole("button", { name: "Approve routing" }).click();
  await page.getByLabel("Assigned worker").selectOption({ label: "Karnataka worker" });
  await page.getByRole("button", { name: "Assign worker" }).click();
  await expect(page.getByText("The assigned field worker starts work and records progress.")).toBeVisible();
  await expect(receipt).toContainText("Routing review · Demo Electricity");

  await page.getByRole("button", { name: "Switch demo workspace" }).click();
  await expect(page.getByLabel("Staff role")).toHaveValue("worker");
  await expect(page.getByLabel("Staff state or union territory")).toHaveValue("S-29");
  await expect(page.getByLabel("Staff department")).toHaveValue("DEMO-D005");
  await page.getByRole("button", { name: "Open workspace" }).click();
  await expect(page.locator(".case-title .reference")).toHaveText(reference);
  await expect(page.getByRole("button", { name: "Start work" })).toBeEnabled();
});

test("admin pages work at mobile width and regional coverage recovers from a failed lookup", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const pageErrors: string[] = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  await page.goto("/");
  await page.getByText("Other demo accounts", { exact: true }).click();
  await page.getByRole("button", { name: /^Platform admin/ }).click();
  const navigation = page.getByRole("navigation", { name: "Workspace navigation" });
  for (const title of ["Grievance queue", "Routing review", "Department sections", "Notifications", "Workflow traces", "Department directory"]) {
    await navigation.getByRole("button", { name: title, exact: true }).click();
    await expect(page.getByRole("heading", { name: title, exact: true, level: 1 })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  }
  await expect(page.getByRole("heading", { name: "Staff membership", exact: true })).toBeVisible();
  let unavailable = true;
  await page.route("**/api/admin/regional-routes?*", route => unavailable ? route.fulfill({
    status: 503, json: { detail: "The coverage lookup is temporarily unavailable." },
  }) : route.continue());
  await page.getByLabel("Coverage department").selectOption("DEMO-D002");
  await page.getByRole("group", { name: "Coverage area" }).getByLabel("State or union territory").selectOption("S-29");
  const retry = page.getByRole("button", { name: "Retry coverage lookup" });
  await expect(retry).toBeVisible();
  unavailable = false;
  await retry.click();
  await expect(page.getByText(/^Current route:/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Save coverage" })).toBeEnabled();
  await page.getByRole("button", { name: "Save coverage" }).click();
  await expect(page.getByText("Coverage saved for future routing decisions.")).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test("protected case requires an officer decision after citizen acceptance", async ({ browser, page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Report an issue", exact: true }).click();
  const reference = await fileExample(page, "Exposed live wire");

  const officer = await demoPage(browser);
  await office(officer, "officer", "Demo Electricity");
  await officer.getByRole("link", { name: reference, exact: true }).click();
  await expect(officer.getByText("The original narrative and evidence are protected.")).toBeVisible();
  await expect(officer.getByText(/east gate/)).toHaveCount(0);
  await officer.getByLabel("Verified category").selectOption("DEMO-C010");
  await officer.getByLabel("Decision or progress notes").fill("Verified the electricity department and the incident jurisdiction.");
  await officer.getByRole("button", { name: "Approve routing" }).click();
  await officer.getByLabel("Assigned worker").selectOption({ label: "Karnataka worker" });
  await officer.getByRole("button", { name: "Assign worker" }).click();

  const worker = await demoPage(browser);
  await office(worker, "worker", "Demo Electricity");
  await worker.getByRole("link", { name: reference, exact: true }).click();
  await worker.getByRole("button", { name: "Start work" }).click();
  await worker.getByLabel("Decision or progress notes").fill("The authorized field team secured the site and recorded the repair.");
  await worker.getByRole("button", { name: "Submit completion" }).click();
  await page.getByRole("button", { name: "Accept work" }).click({ timeout: 20_000 });
  await expect(page.locator(".case-title").getByText("Accepted", { exact: true })).toBeVisible();
  await officer.getByLabel("Decision or progress notes").fill("Reviewed the field record and citizen acceptance. Closure approved.");
  await officer.getByRole("button", { name: "Close after review" }).click();
  await expect(page.locator(".case-title").getByText("Closed", { exact: true })).toBeVisible({ timeout: 20_000 });
  await expect(page.locator(".case-title .reference")).toHaveText(reference);
  await worker.close();
  await officer.close();
});

test("an unresolved referral reaches the organization authority through department, district and state", async ({ browser, page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Report an issue", exact: true }).click();
  const reference = await fileExample(page, "Routine pothole report");

  const state = await demoPage(browser);
  await office(state, "state_authority");
  await state.getByRole("link", { name: reference, exact: true }).click();
  await state.getByText("Refer to the department head", { exact: true }).click();
  await state.getByLabel("Referral reason").fill("The road is still unsafe and the department needs to investigate the delay.");
  await state.getByRole("button", { name: "Send to department head" }).click();

  async function forward(tab: Page, authority: string) {
    const referral = tab.locator(".review-card").filter({ hasText: "Department referral" });
    await expect(referral.getByText(authority, { exact: false })).toBeVisible({ timeout: 20_000 });
    await referral.getByRole("button", { name: "Acknowledge review" }).click();
    await referral.getByLabel("Review outcome").selectOption("escalate");
    await referral.getByLabel("Decision and reasons").fill("The work remains unresolved. The next authority should coordinate the response.");
    await referral.getByRole("button", { name: "Record review decision" }).click();
    await expect(referral.getByRole("button", { name: "Acknowledge review" })).toHaveCount(0);
  }

  const head = await demoPage(browser);
  await office(head, "department_head", "Demo Roads");
  await head.getByRole("link", { name: reference, exact: true }).click();
  await forward(head, "Department head");
  const district = await demoPage(browser);
  await office(district, "district_authority");
  await district.getByRole("link", { name: reference, exact: true }).click();
  await forward(district, "Deputy Commissioner");
  await forward(state, "State authority");

  const admin = await demoPage(browser);
  await admin.goto("/");
  await admin.getByText("Other demo accounts", { exact: true }).click();
  await admin.getByRole("button", { name: /^Platform admin/ }).click();
  await admin.getByRole("link", { name: reference, exact: true }).click();
  const referral = admin.locator(".review-card").filter({ hasText: "Department referral" });
  await expect(referral.getByText(/Organization authority/)).toBeVisible();
  await referral.getByRole("button", { name: "Acknowledge review" }).click();
  await referral.getByLabel("Review outcome").selectOption("corrective");
  await referral.getByLabel("Decision and reasons").fill("Send a field team to inspect and repair the full damaged section.");
  await referral.getByRole("button", { name: "Record review decision" }).click();
  await expect(page.locator(".case-title").getByText("Corrective action", { exact: true })).toBeVisible({ timeout: 20_000 });
  await expect(page.locator(".case-title .reference")).toHaveText(reference);
  await Promise.all([head.close(), district.close(), state.close(), admin.close()]);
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
