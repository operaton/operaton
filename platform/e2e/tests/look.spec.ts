// Design QA on live pages (S2-19, #59), light and dark, with what the API really sends: the client
// app (the landing page and login, My work, the Sites list, a case with a task's form open), the
// owner console with a client's agent dock, and the draft's preview the dock opens. A serious or critical axe finding fails;
// each page's screenshot lands in test-results for the sign-off (platform/docs/design-qa.md).
import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { audit, blocking, describe, settle, undecided } from "../axe";
import { client, openTask, owner, People, startCase } from "./support";

const SCHEMES = ["light", "dark"] as const;
const consoleUrl = `http://localhost:${process.env.E2E_CONSOLE_PORT ?? 5191}`;

let code = "";

/** The page's serious findings (the test fails on any); files its screenshot under `name`. The page
 * must be in `scheme`: a preference the user saved would otherwise win over the emulated one. */
async function check(page: Page, info: TestInfo, name: string, scheme: (typeof SCHEMES)[number]): Promise<string[]> {
  await expect(page.locator("html")).toHaveAttribute("data-mantine-color-scheme", scheme);
  await settle(page);
  await page.screenshot({ path: info.outputPath(`${name}.png`), fullPage: true });
  const findings = await audit(page);
  const minor = describe(findings.violations.filter((f) => !blocking(f)));
  if (minor.length > 0) info.annotations.push({ type: "minor", description: `${name}: ${minor.join("; ")}` });
  const unsure = describe(undecided(findings));
  if (unsure.length > 0) info.annotations.push({ type: "contrast to check", description: `${name}: ${unsure.join("; ")}` });
  return describe(findings.violations.filter(blocking)).map((f) => `${name}: ${f}`);
}

test.describe.configure({ mode: "serial" });

test.beforeAll(async ({ browser }) => {
  // a case of its own, waiting for BD L2's first decision
  const people = new People(browser, client("pilot"));
  code = await startCase(await people.as("bd1"), "sites", "Site", {
    "Site name": "E2E Look",
    City: "Bengaluru",
    Address: "12th Main, HAL 2nd Stage",
    "Store model": "BTC Cafe",
  });
  await people.close();
});

for (const scheme of SCHEMES) {
  test(`client app · ${scheme}: landing, login, My work, Sites and a case with its task open`, async ({ browser }, info) => {
    const found: string[] = [];
    // signed out: the workspace code, then the client's sign-in, on its look
    const visitor = await browser.newContext({ colorScheme: scheme });
    try {
      const page = await visitor.newPage();
      await page.goto("/");
      await expect(page.getByLabel(/^Workspace code( \*)?$/)).toBeVisible();
      found.push(...(await check(page, info, `app-landing-${scheme}`, scheme)));
      await page.getByLabel(/^Workspace code( \*)?$/).fill(client("pilot").code);
      await page.getByRole("button", { name: "Continue" }).click();
      await page.waitForURL("**/login");
      await expect(page.getByLabel(/^Password( \*)?$/)).toBeVisible();
      found.push(...(await check(page, info, `app-login-${scheme}`, scheme)));
    } finally {
      await visitor.close();
    }

    const people = new People(browser, client("pilot"), { colorScheme: scheme });
    try {
      const page = await people.as("bd2");
      await page.goto("/app");
      await expect(page.getByRole("region", { name: "My work" }).getByRole("table").filter({ hasText: code })).toBeVisible();
      found.push(...(await check(page, info, `app-home-${scheme}`, scheme)));
      await page.goto("/app/sites");
      // S3-43: the template draws its Sites as cards
      await expect(page.getByRole("article", { name: new RegExp(`^${code} `) })).toBeVisible();
      found.push(...(await check(page, info, `app-sites-${scheme}`, scheme)));
      await openTask(page, code, "Review site draft");
      found.push(...(await check(page, info, `app-case-${scheme}`, scheme)));
    } finally {
      await people.close();
    }
    expect(found).toEqual([]);
  });

  test(`owner console · ${scheme}: a client's agent dock, and the preview it opens`, async ({ browser }, info) => {
    const context = await browser.newContext({ colorScheme: scheme });
    const found: string[] = [];
    try {
      const page = await context.newPage();
      const me = owner();
      await page.goto(`${consoleUrl}/login`);
      await page.getByLabel(/^Email( \*)?$/).fill(me.email);
      await page.getByLabel(/^Password( \*)?$/).fill(me.password);
      await page.getByRole("button", { name: /sign in/i }).click();
      await expect(page.getByRole("heading", { name: "Clients" })).toBeVisible();
      found.push(...(await check(page, info, `console-clients-${scheme}`, scheme)));

      await page.getByRole("table", { name: "Clients" }).getByRole("row").filter({ hasText: client("pilot").code }).click();
      await page.getByRole("tab", { name: /Configure/ }).click();
      const preview = page.getByRole("button", { name: "Preview", exact: true });
      await expect(preview).toBeEnabled();
      found.push(...(await check(page, info, `console-dock-${scheme}`, scheme)));

      const [tab] = await Promise.all([context.waitForEvent("page"), preview.click()]);
      await tab.waitForURL("**/app**");
      await expect(tab.getByText(/^Preview — draft of /)).toBeVisible();
      found.push(...(await check(tab, info, `preview-${scheme}`, scheme)));
    } finally {
      await context.close();
    }
    expect(found).toEqual([]);
  });
}
