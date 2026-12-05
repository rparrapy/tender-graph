/** PRD 17.3 end-to-end scenarios over the fixture world (backend/tests/fixtures.py):
 * T1 "Adquisición de switches y routers": NetCorp awarded, SecuSoft unsuccessful.
 * T3 "Switches de acceso para red LAN": open, with a processed pliego stating ISO 27001, Cisco and a switching capability.
 * The scenarios run in order: 8 changes the company profile that 9 assesses. */
import { expect, test, type Page } from "@playwright/test";

const T1 = "ocds-03ad3f-100000-1";
const T3 = "ocds-03ad3f-300000-1";

test.describe.configure({ mode: "serial" });

async function ask(page: Page, question: string) {
  await page.locator("#ask").fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByTestId("chat-log")).toContainText("NetCorp S.A. won this tender");
  await expect(page.getByTestId("analyst-status")).toHaveCount(0);
}

test("1. search for a tender and open its detail page", async ({ page }) => {
  await page.goto("/tenders");
  await page.getByLabel("Search").fill("routers");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const table = page.getByTestId("tender-table");
  await expect(table.getByRole("row")).toHaveCount(2); // header + T1
  await table.getByRole("link", { name: "Adquisición de switches y routers" }).click();
  await expect(page).toHaveURL(new RegExp(`/tenders/${T1}`));
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Adquisición de switches y routers");
});

test("2. inspect historical bidders and their outcomes", async ({ page }) => {
  await page.goto(`/tenders/${T1}`);
  const bidders = page.getByTestId("bidders-table");
  await expect(bidders.getByRole("row", { name: /NetCorp S\.A\./ })).toContainText("Awarded");
  await expect(bidders.getByRole("row", { name: /NetCorp S\.A\./ })).toContainText("95,000,000 PYG");
  await expect(bidders.getByRole("row", { name: /SecuSoft S\.R\.L\./ })).toContainText("Unsuccessful");
});

test("3. open a competitor profile", async ({ page }) => {
  await page.goto(`/tenders/${T1}`);
  await page.getByTestId("bidders-table").getByRole("link", { name: "NetCorp S.A." }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("NetCorp S.A.");
  // NetCorp won T1 and lost T2 and T4.
  await expect(page.getByText("Processes bid", { exact: true }).locator("..")).toContainText("3");
  await expect(page.getByText("Win rate", { exact: true }).locator("..")).toContainText("33%");
  await expect(page.getByTestId("history-table").getByRole("row")).toHaveCount(4);
});

test("4. explore the graph and expand a node", async ({ page }) => {
  await page.goto("/graph");
  await page.getByLabel("Find a starting node").fill("NetCorp");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByRole("list", { name: "Search results" }).getByRole("button", { name: /NetCorp/ }).click();
  await expect(page.getByTestId("graph-canvas")).toBeVisible();
  // Headless browsers may lack WebGL; then the list view shows on its own. It is the same graph either way.
  const showList = page.getByRole("button", { name: "Show as list" });
  if (await showList.isVisible()) await showList.click();
  const list = page.getByTestId("graph-list");
  await expect(list).toBeVisible();
  const count = page.getByText(/of at most \d+ nodes/);
  // NetCorp: one node per tender (the award it won on T1, the bids it lost on T2 and T4), plus the two buyers.
  await expect(count).toContainText("6 of at most");
  await expect(list.getByRole("button", { name: /^Buyer · / })).toHaveCount(2);
  await list.getByRole("button", { name: "Bid · Lost · Provisión de firewall perimetral" }).click();
  const details = page.getByTestId("node-details");
  await expect(details).toContainText("Ministerio de Tecnologías (MITIC)");
  await details.getByRole("button", { name: "Expand neighbors" }).click();
  await expect(list.getByRole("button", { name: /Tender · Provisión de firewall perimetral/ })).toBeVisible();
  await expect(count).not.toContainText("6 of at most");
  // Collapsing removes exactly what the expansion added.
  await details.getByRole("button", { name: "Collapse neighbors" }).click();
  await expect(count).toContainText("6 of at most");
  await expect(list.getByRole("button", { name: /Tender · Provisión de firewall perimetral/ })).toHaveCount(0);
});

test("5. inspect an evidence source", async ({ page }) => {
  await page.goto(`/tenders/${T1}?ai=1`);
  await ask(page, "Who bid on this tender?");
  const evidence = page.getByTestId("evidence-panel");
  await evidence.getByRole("tab", { name: /Sources/ }).click();
  await evidence.getByRole("button", { name: /Bidders and awards of/ }).click();
  await expect(evidence.getByText(/Each process takes|outcome/i).first()).toBeVisible();
  await expect(evidence.getByRole("link", { name: "Open source record" })).toHaveAttribute("href", /contrataciones\.gov\.py/);
});

test("6. send an AI analyst question", async ({ page }) => {
  await page.goto(`/tenders/${T1}?ai=1`);
  await ask(page, "Who are the likely competitors for this tender?");
  const log = page.getByTestId("chat-log");
  await expect(log.getByRole("list", { name: "Tools used" })).toContainText("Reading bidders and awards");
  await expect(log.getByRole("list", { name: "Tools used" })).toContainText("Ranking likely competitors");
  const cite = log.getByRole("button", { name: "Show evidence E1" });
  await cite.click();
  await expect(cite).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("graph-canvas")).toBeVisible();
});

test("7. review extracted tender requirements", async ({ page }) => {
  await page.goto(`/tenders/${T3}?tab=requirements`);
  const reqs = page.getByTestId("requirements-list");
  await expect(reqs.getByRole("listitem")).toHaveCount(3);
  await reqs.getByRole("button", { name: /ISO 27001/ }).click();
  await expect(reqs).toContainText("Original text in the document");
  await expect(reqs.locator("blockquote")).toHaveText("El oferente deberá contar con certificación ISO 27001.");
  // Baseline: the demo company holds neither ISO 27001 nor a Cisco authorization, so they need verification.
  await page.getByRole("button", { name: "Assess my fit" }).click();
  await expect(page.getByTestId("assessment")).toContainText("Conditional");
});

test("8. update company capabilities", async ({ page }) => {
  await page.goto("/company-profile");
  for (const [tab, name] of [["Certifications", "ISO 27001"], ["Brand authorizations", "Cisco"]] as const) {
    await page.getByRole("tab", { name: new RegExp(tab) }).click();
    await page.locator("#ent").fill(name);
    await page.getByRole("button", { name: "Add", exact: true }).click();
    const row = page.getByTestId("entity-list").getByRole("listitem").filter({ hasText: name });
    await expect(row).toContainText("Unverified");
    await row.getByRole("button", { name: "Mark verified" }).click();
    await expect(row).toContainText("Verified");
    await expect(row.getByRole("button", { name: "Mark unverified" })).toBeVisible();
  }
});

test("9. a new assessment reflects the updated capabilities", async ({ page }) => {
  await page.goto(`/tenders/${T3}?tab=requirements`);
  await page.getByRole("button", { name: "Assess my fit" }).click();
  const a = page.getByTestId("assessment");
  await expect(a).toContainText("Recommended");
  await expect(a).not.toContainText("Not recommended");
});
