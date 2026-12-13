import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { blocks, type AppUi, type UiPage } from "@zm/blocks";
import { sampleCase, sampleCases, sampleUi, startableUi, testBlocks } from "@zm/blocks/test";
import { accentStorageKey, DEFAULT_SCHEME_KEY, PRESETS, schemeStorageKey } from "@zm/ui";
import { expectNoAxeViolations } from "@zm/ui/test";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, expect, test, vi } from "vitest";
import { ClientApp } from "./App";
import { forget, refresh, signedIn, signOut } from "./session";

type Handler = (request: Request) => Response | Promise<Response>;
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const problem = (status: number, detail: string) =>
  json({ type: "about:blank", title: "x", status, detail, request_id: "r", errors: null }, status);

const WORKSPACE = { client_name: "Matrix Retail", theme: "quartz", accent: "teal" };
const TOKEN = { access_token: "t1", token_type: "bearer", expires_in: 900 };
const ME = {
  id: "0b4c6f2e-1111-4a2b-9c3d-000000000001",
  email: "legal.l1@pilot.demo",
  name: "Legal Executive",
  is_client_admin: false,
  client: { slug: "pilot-local", name: "Matrix Retail" },
  memberships: [{ department: "legal", level: 1, scope: "own" }],
  preferences: { color_scheme: null, accent: null },
};

/** Stubs the API by "METHOD /path"; returns the calls it saw. */
function api(routes: Record<string, Handler>): string[] {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const key = `${request.method} ${new URL(request.url).pathname}`;
      calls.push(key);
      return routes[key]?.(request) ?? problem(404, "Not found");
    }),
  );
  return calls;
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ClientApp />
    </MemoryRouter>,
  );
}

// The shell draws stand-ins with the real manifests (#92's blocks don't exist yet; task_inbox's own
// tests live with it). Vitest isolates modules per test file, so the registry is only changed here.
const realBlocks = { ...blocks };
beforeAll(() => Object.assign(blocks, testBlocks));

afterEach(() => {
  forget();
  sessionStorage.clear();
  localStorage.clear();
  vi.unstubAllGlobals();
});

test("an unknown workspace code shows a generic error and stays on the landing page", async () => {
  api({ "POST /auth/workspace": () => problem(404, "Workspace not found") });
  renderAt("/");
  const user = userEvent.setup();
  await user.type(screen.getByLabelText(/Workspace code/), "NOPE{Enter}");
  expect(await screen.findByText("We couldn't find that workspace. Check the code and try again.")).toBeDefined();
  expect(screen.getByLabelText(/Workspace code/)).toBeDefined();
});

test("keyboard only: workspace code, then email and password, then the app", async () => {
  const calls = api({
    "POST /auth/workspace": () => json(WORKSPACE),
    "POST /auth/login": () => json(TOKEN),
    "GET /app/me": (r) => (r.headers.get("authorization") === "Bearer t1" ? json(ME) : problem(401, "Sign in again")),
    "GET /app/ui": (r) => (r.headers.get("authorization") === "Bearer t1" ? json(sampleUi) : problem(401, "Sign in again")),
  });
  renderAt("/");
  const user = userEvent.setup();
  expect(document.activeElement).toBe(screen.getByLabelText(/Workspace code/)); // focused on arrival
  await user.keyboard("PILOT{Enter}");

  expect(await screen.findByRole("heading", { level: 1, name: "Matrix Retail" })).toBeDefined();
  // the sign-in page already wears the client's accent (D19)
  const css = [...document.querySelectorAll("style")].map((s) => s.textContent).join("");
  expect(css).toContain("--mantine-primary-color-filled: var(--mantine-color-teal-filled)");

  expect(document.activeElement).toBe(screen.getByLabelText(/Email/)); // focus follows the step
  await user.keyboard("legal.l1@pilot.demo");
  await user.tab();
  await user.keyboard("s3cret{Enter}");

  expect(await screen.findByRole("region", { name: "task_inbox" })).toBeDefined(); // Home, the first nav item
  await waitFor(() => expect(calls).toEqual(["POST /auth/workspace", "POST /auth/login", "GET /app/me", "GET /app/ui", "GET /app/notifications/count", "GET /app/tasks"]));
});

test("a wrong password shows the same generic error", async () => {
  api({
    "POST /auth/workspace": () => json(WORKSPACE),
    "POST /auth/login": () => problem(401, "Wrong workspace code, email or password"),
  });
  renderAt("/");
  const user = userEvent.setup();
  await user.keyboard("PILOT{Enter}");
  await screen.findByRole("heading", { level: 1, name: "Matrix Retail" });
  await user.type(screen.getByLabelText(/Email/), "legal.l1@pilot.demo");
  await user.type(screen.getByLabelText(/Password/), "nope{Enter}");
  expect(await screen.findByText("Wrong email or password.")).toBeDefined();
});

test("the shell hands the signed-in API to the blocks: Home's task_inbox loads the user's tasks (#30)", async () => {
  Object.assign(blocks, { task_inbox: realBlocks.task_inbox });
  try {
    const task = { id: "t1", name: "DD checklist", flow: "store_launch", case_code: "MX-0001", stage: "legal" };
    signedInApi(sampleUi, {
      "GET /app/tasks": (r) =>
        r.headers.get("authorization") === "Bearer t1"
          ? json([{ ...task, created: "2026-10-20T09:00:00Z", assignee: null, form_key: "zm:dd" }])
          : problem(401, "Sign in again"),
    });
    renderAt("/app");
    const site = await screen.findByRole("table", { name: /MX-0001/ });
    expect(within(site).getByText("DD checklist")).toBeDefined();
  } finally {
    Object.assign(blocks, { task_inbox: testBlocks.task_inbox });
  }
});

test("the app signs in silently with the refresh cookie", async () => {
  signedInApi(sampleUi);
  renderAt("/app");
  expect(await screen.findByRole("button", { name: "Account: Legal Executive" })).toBeDefined();
});

test("without a session the app goes back to the landing page", async () => {
  api({ "POST /auth/refresh": () => problem(401, "Sign in again") });
  renderAt("/app");
  expect(await screen.findByLabelText(/Workspace code/)).toBeDefined();
});

test("signing in after a signed-out visit to /app opens the shell", async () => {
  api({
    "POST /auth/refresh": () => problem(401, "Sign in again"),
    "POST /auth/workspace": () => json(WORKSPACE),
    "POST /auth/login": () => json(TOKEN),
    "GET /app/me": () => json(ME),
    "GET /app/ui": () => json(sampleUi),
  });
  renderAt("/app");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText(/Workspace code/), "PILOT{Enter}");
  await user.type(await screen.findByLabelText(/Email/), "legal.l1@pilot.demo");
  await user.type(screen.getByLabelText(/Password/), "s3cret{Enter}");
  expect(await screen.findByRole("region", { name: "task_inbox" })).toBeDefined();
});

test("two refreshes at once send one request (a second would look like token reuse)", async () => {
  const calls = api({ "POST /auth/refresh": () => json(TOKEN) });
  const [a, b] = await Promise.all([refresh(), refresh()]);
  expect([a, b]).toEqual([true, true]);
  expect(calls).toEqual(["POST /auth/refresh"]);
});

test("the sign-in page without a workspace goes back to the landing page", async () => {
  api({});
  renderAt("/login");
  expect(await screen.findByLabelText(/Workspace code/)).toBeDefined();
});

test("a refresh that lands after sign-out doesn't sign the user back in (Codex, #108)", async () => {
  let land: (r: Response) => void = () => {};
  api({
    "POST /auth/refresh": () => new Promise<Response>((resolve) => (land = resolve)),
    "POST /auth/logout": () => new Response(null, { status: 204 }),
  });
  const late = refresh(); // e.g. the scheduled one, already on its way
  await signOut();
  land(json(TOKEN)); // the server did rotate, but the person has signed out since
  expect(await late).toBe(false);
  expect(signedIn()).toBe(false);
});

// --- the shell (#27) ------------------------------------------------------------------------------

/** A signed-in session (refresh cookie) whose `GET /app/ui` answers `ui`, read at request time. */
function signedInApi(ui: AppUi | (() => AppUi), routes: Record<string, Handler> = {}): string[] {
  return api({
    "POST /auth/refresh": () => json(TOKEN),
    "GET /app/me": () => json(ME),
    "GET /app/ui": () => json(typeof ui === "function" ? ui() : ui),
    ...routes,
  });
}

const nav = () => within(screen.getByRole("navigation", { name: "Main" }));
const blockNames = () => screen.queryAllByRole("region").map((r) => r.getAttribute("aria-label"));

test("Legal L1 opens /app/legal: the nav comes from the release, the layout and its blocks render", async () => {
  const calls = signedInApi(sampleUi);
  renderAt("/app/legal");
  expect(await screen.findByRole("region", { name: "task_inbox" })).toBeDefined();
  expect(blockNames()).toEqual(["task_inbox", "case_table"]);
  expect(nav().getAllByRole("button").map((b) => b.textContent)).toEqual(["Home", "Legal"]);
  expect(nav().getByRole("button", { name: "Legal" }).getAttribute("aria-current")).toBe("page");
  // the user's tasks, once, for the nav's count badges
  await waitFor(() => expect(calls).toEqual(["POST /auth/refresh", "GET /app/me", "GET /app/ui", "GET /app/notifications/count", "GET /app/tasks"]));

  await userEvent.setup().click(nav().getByRole("button", { name: "Home" }));
  expect(screen.getByRole("region", { name: "task_inbox" }).textContent).toContain('"scope":"mine"');
  expect(nav().getByRole("button", { name: "Home" }).getAttribute("aria-current")).toBe("page");
});

test("v2 published with another block order: a reload draws the new order, with no frontend deploy", async () => {
  let ui = sampleUi;
  signedInApi(() => ui);
  renderAt("/app/legal");
  await screen.findByRole("region", { name: "task_inbox" });
  expect(blockNames()).toEqual(["task_inbox", "case_table"]);

  cleanup();
  forget();
  const reorder = (p: UiPage) => (p.key === "legal" ? { ...p, regions: { main: [...(p.regions.main ?? [])].reverse() } } : p);
  ui = { ...sampleUi, release: { version: 2 }, pages: sampleUi.pages.map(reorder) };
  renderAt("/app/legal");
  await screen.findByRole("region", { name: "task_inbox" });
  expect(blockNames()).toEqual(["case_table", "task_inbox"]);
});

test("2 open Legal tasks: the Legal nav item shows 2, or a dot when the sidebar is collapsed", async () => {
  const task = (id: string, stage: string) => ({
    id,
    name: id,
    flow: "store_launch",
    case_code: "MX-0001",
    stage,
    created: "2026-10-20T09:00:00Z",
    assignee: null,
    form_key: null,
  });
  const calls = signedInApi(sampleUi, {
    "GET /app/tasks": () => json([task("t1", "legal"), task("t2", "legal"), task("t3", "bd_qualification")]),
  });
  renderAt("/app/legal");
  await waitFor(() => expect(nav().getByRole("button", { name: /Legal/ }).textContent).toBe("Legal2"));
  expect(nav().getByRole("button", { name: "Home" }).textContent).toBe("Home"); // not a department page
  const dot = (name: string) => nav().getByRole("button", { name }).querySelector(".mantine-Indicator-indicator");
  await userEvent.setup().click(screen.getByRole("button", { name: "Collapse sidebar" }));
  expect(dot("Legal, 2 open")).not.toBeNull();
  expect(dot("Home")).toBeNull();
  expect(calls.filter((c) => c === "GET /app/tasks")).toHaveLength(1); // one request for every item
});

const bellRow = (id: number, title: string, read: boolean) => ({
  id,
  title,
  link: "/app/cases/MX-0001",
  case_code: "MX-0001",
  at: "2026-12-05T10:00:00Z",
  read,
});

test("S3-33: bell shows the unread count", async () => {
  signedInApi(sampleUi, {
    "GET /app/notifications/count": () => json({ unread: 3 }),
    "GET /app/notifications": () => json([bellRow(2, "MX-0001 was approved", false), bellRow(1, "New task: Check (MX-0001)", true)]),
  });
  renderAt("/app/legal");
  await userEvent.setup().click(await screen.findByRole("button", { name: "Notifications, 3 unread" }));
  // jsdom has no layout, so the popover hides itself once it has been looked at: read it by text
  const link = await screen.findByText("MX-0001 was approved");
  expect(link.closest("a")?.getAttribute("href")).toBe("/app/cases/MX-0001");
  expect(screen.getByText("New task: Check (MX-0001)").closest("a")?.getAttribute("href")).toBe("/app/cases/MX-0001");
});

test("S3-33: Mark all read sends no ids and the count goes", async () => {
  let unread = 3;
  const read: unknown[] = [];
  signedInApi(sampleUi, {
    "GET /app/notifications/count": () => json({ unread }),
    "GET /app/notifications": () => json([bellRow(2, "MX-0001 was approved", false)]),
    "POST /app/notifications/read": async (r) => {
      read.push(await r.json());
      unread = 0;
      return new Response(null, { status: 204 });
    },
  });
  renderAt("/app/legal");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Notifications, 3 unread" }));
  await user.click(await screen.findByRole("button", { name: "Mark all read" }));
  expect(read).toEqual([{ ids: null }]);
  expect(await screen.findByRole("button", { name: "Notifications" })).toBeDefined();
});

test("a BD-only user has no Legal nav item, and /app/legal is not found (the API never sent it)", async () => {
  signedInApi({
    ...sampleUi,
    nav: [...sampleUi.nav.filter((n) => n.page !== "legal"), { page: "bd", label: "Business development", visible_to: ["bd"] }],
    pages: sampleUi.pages.map((p) => (p.key === "legal" ? { ...p, key: "bd", department: "bd" } : p)),
  });
  renderAt("/app/legal");
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeDefined();
  expect(nav().getAllByRole("button").map((b) => b.textContent)).toEqual(["Home", "Business development"]);
});

test("an unknown block or invalid props show a placeholder; the rest of the page works", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  signedInApi({
    ...sampleUi,
    pages: [
      {
        key: "home",
        layout: "standard",
        regions: {
          main: [
            { block: "sales_chart", props: {} },
            { block: "task_inbox", props: { scope: "everyone" } },
            { block: "case_table", props: {} },
          ],
        },
      },
    ],
  });
  renderAt("/app");
  expect(await screen.findByRole("region", { name: "case_table" })).toBeDefined();
  expect(screen.getAllByRole("alert").map((a) => a.textContent)).toEqual([
    expect.stringContaining("sales_chart: unknown block"),
    expect.stringContaining("props/scope must be equal to one of the allowed values"),
  ]);
  await userEvent.setup().click(nav().getByRole("button", { name: "Legal" })); // the shell still works
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeDefined();
  vi.mocked(console.error).mockRestore();
});

test("#56: a page for BD L2 and above is in BD L2's nav; BD L1's /app/ui leaves it out, so it's not found", async () => {
  // the API applies `visible_to: ["bd:2"]`: what each level gets is all the shell knows
  const forL2: AppUi = {
    ...sampleUi,
    nav: [...sampleUi.nav, { page: "bd_review", label: "BD review", visible_to: ["bd:2"] }],
    pages: [...sampleUi.pages, { key: "bd_review", layout: "standard", regions: { main: [{ block: "case_table", props: {} }] } }],
  };
  signedInApi(forL2);
  renderAt("/app/bd_review");
  expect(await screen.findByRole("region", { name: "case_table" })).toBeDefined();
  expect(nav().getAllByRole("button").map((b) => b.textContent)).toContain("BD review");

  cleanup();
  forget();
  signedInApi(sampleUi); // BD L1: neither the item nor its page
  renderAt("/app/bd_review");
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeDefined();
  expect(nav().getAllByRole("button").map((b) => b.textContent)).not.toContain("BD review");
});

test("/app/cases/MX-0001 draws the flow's case page on the tab from ?tab=", async () => {
  signedInApi(sampleUi);
  renderAt("/app/cases/MX-0001?tab=tasks");
  expect(await screen.findByRole("region", { name: "case_tasks" })).toBeDefined();
  expect(screen.getByRole("region", { name: "case_header" }).textContent).toContain('"title_field":"site_name"');
  expect(screen.getByRole("tab", { name: "Tasks" }).getAttribute("aria-selected")).toBe("true");
});

test("without a case page for the flow, /app/cases/:code draws the built-in one", async () => {
  signedInApi({ ...sampleUi, pages: sampleUi.pages.filter((p) => p.layout !== "case") });
  renderAt("/app/cases/MX-0001");
  expect(await screen.findByRole("region", { name: "case_fields" })).toBeDefined();
  expect(screen.getByRole("region", { name: "case_header" }).textContent).toContain("{}");
  expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Overview", "Tasks", "Activity"]);
});

test("BD L1 on Sites: New Site, the four start fields, and the new site's page opens (#170)", async () => {
  Object.assign(blocks, { case_table: realBlocks.case_table });
  try {
    const sites: UiPage = { key: "sites", layout: "standard", regions: { main: [{ block: "case_table", props: { flow: "store_launch" } }] } };
    const ui: AppUi = { ...startableUi, nav: [...startableUi.nav, { page: "sites", label: "Sites", visible_to: ["*"] }], pages: [...startableUi.pages, sites] };
    const bd = { ...ME, email: "bd.l1@pilot.demo", name: "BD Executive", memberships: [{ department: "bd", level: 1, scope: "own" }] };
    const created = { id: "c-1", code: "MX-0001", flow: "store_launch", release_version: 1, process_instance_id: "pi-1", created_at: "2026-10-25T09:00:00Z" };
    let posted: unknown;
    const calls = signedInApi(ui, {
      "GET /app/me": () => json(bd),
      "GET /app/tasks": () => json([]),
      "GET /app/cases": () => json([]),
      "POST /app/cases": async (r) => {
        posted = await r.json();
        return json(created, 201);
      },
    });
    renderAt("/app/sites");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "New Site" }));
    const dialog = within(await screen.findByRole("dialog", { name: "New Site" }));
    await dialog.findByLabelText(/Site name/); // the form loads with the first one a page shows
    for (const [label, value] of [[/Site name/, "Indiranagar"], [/City/, "Bengaluru"], [/Address/, "12th Main"]] as const) {
      await user.click(dialog.getByLabelText(label));
      await user.paste(value);
    }
    await user.click(dialog.getByLabelText(/Store model/, { selector: "input" }));
    // jsdom has no layout, so outside Mantine's test env the dropdown hides itself as "detached"
    await user.click(await screen.findByRole("option", { name: "Kiosk", hidden: true }));
    await user.click(dialog.getByRole("button", { name: "Submit" }));

    expect(await screen.findByRole("region", { name: "case_header" })).toBeDefined(); // /app/cases/MX-0001
    expect(posted).toEqual({ flow: "store_launch", values: { site_name: "Indiranagar", city: "Bengaluru", address: "12th Main", store_model: "kiosk" } });
    // the nav's task counts are asked again: the site's first task is in an inbox now
    await waitFor(() => expect(calls.filter((c) => c === "GET /app/tasks")).toHaveLength(2));
  } finally {
    Object.assign(blocks, { case_table: testBlocks.case_table });
  }
});

test("a case code no flow uses is not found", async () => {
  signedInApi(sampleUi);
  renderAt("/app/cases/QSR-0001");
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeDefined();
});

const primary = () =>
  [...document.querySelectorAll("style")]
    .map((s) => s.textContent)
    .join("")
    .match(/--mantine-primary-color-filled: var\(--mantine-color-(\w+)-filled\)/)?.[1];

test("the shell wears the client's accent (teal) unless the user picked another", async () => {
  signedInApi({ ...sampleUi, client: { name: "Matrix Retail", theme: "quartz", accent: "teal" } });
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  expect(primary()).toBe("teal");

  cleanup();
  forget();
  localStorage.setItem(accentStorageKey(ME.id), "copper");
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  expect(primary()).toBe("copper");
});

// --- the client's theme preset (#34) ------------------------------------------------------------

/** A CSS variable Mantine set on :root for the current look. */
const rootVar = (name: string) =>
  [...document.querySelectorAll("style")]
    .map((s) => s.textContent)
    .join("")
    .match(new RegExp(`${name}: ([^;]+);`))?.[1];
/** The look on screen: the preset (by its first neutral and heading weight) and the accent. */
const look = () => [rootVar("--mantine-color-gray-0"), rootVar("--mantine-heading-font-weight"), primary()];
const WARM = [PRESETS.warm?.overrides.gray?.[0], PRESETS.warm?.overrides.headingsFontWeight, "copper"];

test("a published warm look dresses the sign-in page and the shell, with no frontend deploy", async () => {
  const warm = { theme: "warm", accent: null };
  api({
    "POST /auth/workspace": () => json({ ...WORKSPACE, ...warm }),
    "POST /auth/login": () => json(TOKEN),
    "GET /app/me": () => json(ME),
    "GET /app/ui": () => json({ ...sampleUi, client: { name: "Matrix Retail", ...warm } }),
  });
  renderAt("/");
  const user = userEvent.setup();
  await user.keyboard("PILOT{Enter}");
  await screen.findByRole("heading", { level: 1, name: "Matrix Retail" });
  expect(look()).toEqual(WARM); // the sign-in page, from /auth/workspace

  await user.type(screen.getByLabelText(/Email/), "legal.l1@pilot.demo");
  await user.type(screen.getByLabelText(/Password/), "s3cret{Enter}");
  await screen.findByRole("region", { name: "task_inbox" });
  expect(look()).toEqual(WARM); // every screen of the shell, from /app/ui
});

test("a user's own accent still wins over the warm preset and the client's default (#93)", async () => {
  signedInApi({ ...sampleUi, client: { name: "Matrix Retail", theme: "warm", accent: "teal" } }, saved({ color_scheme: null, accent: "plum" }));
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  expect(look()).toEqual([...WARM.slice(0, 2), "plum"]);
});

test("before the first publish the shell says so, and the user can still sign out", async () => {
  const calls = signedInApi(sampleUi, {
    "GET /app/ui": () => problem(404, "Nothing has been published yet"),
    "POST /auth/logout": () => new Response(null, { status: 204 }),
  });
  renderAt("/app");
  expect(await screen.findByText("Nothing has been published for this workspace yet.")).toBeDefined();
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Account: Legal Executive" }));
  await user.click(await screen.findByRole("menuitem", { name: "Sign out" }));
  expect(await screen.findByLabelText(/Workspace code/)).toBeDefined();
  expect(calls).toEqual(["POST /auth/refresh", "GET /app/me", "GET /app/ui", "GET /app/notifications/count", "POST /auth/logout"]); // no silent re-sign-in
});

test("a failing GET /app/ui shows an error with Retry", async () => {
  let fail = true;
  signedInApi(sampleUi, { "GET /app/ui": () => (fail ? problem(500, "Boom") : json(sampleUi)) });
  renderAt("/app");
  expect(await screen.findByText("Couldn't load this workspace.")).toBeDefined();
  fail = false;
  await userEvent.setup().click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("region", { name: "task_inbox" })).toBeDefined();
});

// --- people (S2-23) -------------------------------------------------------------------------------

const ADMIN = { ...ME, name: "Client Admin", is_client_admin: true, memberships: [] };
const PRIYA = {
  id: "0b4c6f2e-1111-4a2b-9c3d-0000000000bb",
  email: "priya@pilot.demo",
  name: "Priya",
  status: "active",
  is_client_admin: false,
  memberships: [{ department: "legal", level: 1, scope: "own" }],
  roles: [],
  created_at: "2026-11-01T09:00:00Z",
};
const DEPARTMENTS = [
  { key: "bd", name: "Business development", levels: [{ n: 1, name: "BD Manager" }] },
  { key: "legal", name: "Legal", levels: [{ n: 1, name: "Legal Executive" }, { n: 2, name: "Legal Supervisor" }] },
];

/** A signed-in client admin with the people API; returns the people requests it saw. */
function adminApi(routes: Record<string, Handler> = {}): Request[] {
  const seen: Request[] = [];
  const people: Record<string, Handler> = { "GET /app/admin/users": () => json([PRIYA]), ...routes };
  api({
    "POST /auth/refresh": () => json(TOKEN),
    "GET /app/me": () => json(ADMIN),
    "GET /app/ui": () => json(sampleUi),
    "GET /app/admin/departments": () => json(DEPARTMENTS),
    ...Object.fromEntries(Object.entries(people).map(([key, handler]) => [key, (r: Request) => (seen.push(r.clone()), handler(r))])),
  });
  return seen;
}

const bodies = (seen: Request[], method: string) => Promise.all(seen.filter((r) => r.method === method).map((r) => r.json()));

test("a client admin's People nav item opens /app/admin/people; other users have none", async () => {
  adminApi();
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  await userEvent.setup().click(nav().getByRole("button", { name: "People" }));
  const people = await screen.findByRole("table", { name: "People" });
  expect(await within(people).findByText("Legal L1")).toBeDefined();
  expect(nav().getByRole("button", { name: "People" }).getAttribute("aria-current")).toBe("page");

  cleanup();
  forget();
  signedInApi(sampleUi);
  renderAt("/app/admin/people");
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeDefined();
  expect(nav().queryByRole("button", { name: "People" })).toBeNull();
});

test("the status filter asks the API for that status", async () => {
  const seen = adminApi();
  renderAt("/app/admin/people");
  await screen.findByRole("table", { name: "People" });
  await userEvent.setup().click(screen.getByText("Deactivated"));
  await vi.waitFor(() => expect(seen.map((r) => new URL(r.url).search)).toEqual(["", "?status=deactivated"]));
});

/** What inviting `person` answers: them plus their one-time link (#169). */
const invited = (person: typeof PRIYA, token = "abc123") => ({
  ...person,
  status: "invited",
  invite_path: `/invite/pilot-local.${token}`,
  invite_expires_at: "2026-11-08T09:00:00Z",
});
const inviteLink = (scope: Pick<typeof screen, "findByRole">) =>
  scope.findByRole<HTMLInputElement>("textbox", { name: "Invite link", description: /^Works once, until .+\. Also emailed if email is set up\.$/ });

test("inviting Priya, Legal L1, sends her department and level; a taken email shows under the field", async () => {
  let taken = true;
  const seen = adminApi({
    "POST /app/admin/users": () =>
      taken
        ? json(
            {
              type: "about:blank",
              title: "Conflict",
              status: 409,
              detail: "Email taken",
              request_id: "r",
              errors: [{ path: "/email", message: "Someone here already uses this email" }],
            },
            409,
          )
        : json(invited(PRIYA), 201),
  });
  renderAt("/app/admin/people");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Invite person" }));
  const dialog = within(await screen.findByRole("dialog", { name: "Invite person" }));
  await user.type(dialog.getByLabelText(/Email/), "priya@pilot.demo");
  await user.type(dialog.getByLabelText(/Name/), "Priya");
  await user.click(dialog.getByRole("button", { name: "Add department" }));
  await user.selectOptions(dialog.getByLabelText("Department 1"), "legal");
  await user.click(dialog.getByRole("button", { name: "Send invite" }));
  expect(await dialog.findByText("Someone here already uses this email")).toBeDefined();

  taken = false;
  await user.click(dialog.getByRole("button", { name: "Send invite" }));
  const link = await inviteLink(dialog);
  expect(link.value).toBe(`${location.origin}/invite/pilot-local.abc123`);
  expect(screen.queryByText(/gets an email/)).toBeNull(); // no claim an email went out: it may not have
  await user.click(dialog.getByRole("button", { name: "Copy link" }));
  expect(await navigator.clipboard.readText()).toBe(link.value);
  await expectNoAxeViolations();
  const posted = await bodies(seen, "POST");
  expect(posted[1]).toEqual({ email: "priya@pilot.demo", name: "Priya", memberships: [{ department: "legal", level: 1, scope: "own" }] });

  await user.click(dialog.getByRole("button", { name: "Done" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog", { name: "Invite person" })).toBeNull());
  await user.click(screen.getByRole("button", { name: "Invite person" })); // a fresh form, not the old link
  expect(within(await screen.findByRole("dialog", { name: "Invite person" })).queryByRole("textbox", { name: "Invite link" })).toBeNull();
});

test("moving Priya to L2, and deactivating her after a confirmation, PATCH her", async () => {
  const seen = adminApi({ [`PATCH /app/admin/users/${PRIYA.id}`]: () => json(PRIYA) });
  renderAt("/app/admin/people");
  const user = userEvent.setup();
  await user.click(await screen.findByText("Priya"));
  const drawer = within(await screen.findByRole("dialog", { name: "Priya" }));
  await user.selectOptions(drawer.getByLabelText("Level in Legal"), "2");
  await user.click(drawer.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog", { name: "Priya" })).toBeNull());

  await user.click(await screen.findByText("Priya"));
  await user.click(within(await screen.findByRole("dialog", { name: "Priya" })).getByRole("button", { name: "Deactivate" }));
  const confirm = within(await screen.findByRole("dialog", { name: "Deactivate Priya?" }));
  await user.click(confirm.getByRole("button", { name: "Deactivate" }));
  await vi.waitFor(() => expect(seen.filter((r) => r.method === "PATCH")).toHaveLength(2));
  expect(await bodies(seen, "PATCH")).toEqual([
    { memberships: [{ department: "legal", level: 2, scope: "own" }] },
    { status: "deactivated" },
  ]);
});

test("People assigns roles from GET /roles in the same PATCH, and hides them when the release has none (#230)", async () => {
  const seen = adminApi({
    "GET /app/admin/roles": () => json([{ key: "cfo", name: "CFO", department: null }]),
    [`PATCH /app/admin/users/${PRIYA.id}`]: () => json(PRIYA),
  });
  renderAt("/app/admin/people");
  const user = userEvent.setup();
  await user.click(await screen.findByText("Priya"));
  const drawer = within(await screen.findByRole("dialog", { name: "Priya" }));
  await user.click(await drawer.findByLabelText("Roles", {}, { timeout: 4000 }));
  await user.click(await screen.findByRole("option", { name: "CFO", hidden: true }));
  await user.click(drawer.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(seen.filter((r) => r.method === "PATCH")).toHaveLength(1));
  expect(await bodies(seen, "PATCH")).toEqual([{ memberships: [{ department: "legal", level: 1, scope: "own" }], roles: ["cfo"] }]);
});

test("a held role the release no longer has shows as removed and can be cleared, even with no roles left (#230)", async () => {
  const seen = adminApi({
    "GET /app/admin/users": () => json([{ ...PRIYA, roles: ["old"] }]),
    "GET /app/admin/roles": () => json([]),
    [`PATCH /app/admin/users/${PRIYA.id}`]: () => json(PRIYA),
  });
  renderAt("/app/admin/people");
  const user = userEvent.setup();
  await user.click(await screen.findByText("Priya"));
  const drawer = within(await screen.findByRole("dialog", { name: "Priya" }));
  expect(await drawer.findByText("old (removed)")).toBeDefined();
  await user.click(await drawer.findByLabelText("Roles"));
  await user.keyboard("{Backspace}");
  await user.click(drawer.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(seen.filter((r) => r.method === "PATCH")).toHaveLength(1));
  expect(await bodies(seen, "PATCH")).toEqual([{ memberships: [{ department: "legal", level: 1, scope: "own" }], roles: [] }]);
});

// --- reporting managers and opt-in regions (issue 256) --------------------------------------------

const RAVI = { ...PRIYA, id: "0b4c6f2e-1111-4a2b-9c3d-0000000000cc", email: "ravi@pilot.demo", name: "Ravi", memberships: [] };
const NO_REGIONS = { regions: [], uses_managers: false, without_manager: 0 };

test("People has a Manager column and sets Priya's manager in her PATCH, with no Region column without regions", async () => {
  const seen = adminApi({
    "GET /app/admin/users": () => json([PRIYA, { ...RAVI, reports_to: PRIYA.id }]),
    "GET /app/admin/people-settings": () => json(NO_REGIONS),
    [`PATCH /app/admin/users/${PRIYA.id}`]: () => json(PRIYA),
  });
  renderAt("/app/admin/people");
  const table = await screen.findByRole("table", { name: "People" });
  expect(within(table).getByRole("columnheader", { name: /Manager/ })).toBeDefined();
  expect(within(table).queryByRole("columnheader", { name: /Region/ })).toBeNull();
  expect(screen.queryByText(/no manager$/)).toBeNull();
  const user = userEvent.setup();
  const named = await within(table).findAllByText("Priya"); // her row, and Ravi's manager
  expect(named).toHaveLength(2);
  await user.click(named[0] as HTMLElement);
  const drawer = within(await screen.findByRole("dialog", { name: "Priya" }));
  expect(drawer.queryByLabelText(/Region in/)).toBeNull();
  await user.click(drawer.getByLabelText("Manager"));
  await user.click(await screen.findByRole("option", { name: "Ravi", hidden: true }));
  await user.click(drawer.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(seen.filter((r) => r.method === "PATCH")).toHaveLength(1));
  expect(await bodies(seen, "PATCH")).toEqual([{ memberships: [{ department: "legal", level: 1, scope: "own" }], reports_to: RAVI.id }]);
});

test("with regions, People shows a Region column and per-membership region, and warns of people with no manager", async () => {
  const seen = adminApi({
    "GET /app/admin/users": () => json([{ ...PRIYA, memberships: [{ department: "legal", level: 1, scope: "own", region: "west" }] }]),
    "GET /app/admin/people-settings": () => json({ regions: [{ key: "west", name: "West" }, { key: "east", name: "East" }], uses_managers: true, without_manager: 3 }),
    [`PATCH /app/admin/users/${PRIYA.id}`]: () => json(PRIYA),
  });
  renderAt("/app/admin/people");
  expect(await screen.findByText("3 people have no manager")).toBeDefined();
  const table = await screen.findByRole("table", { name: "People" });
  expect(await within(table).findByRole("columnheader", { name: /Region/ })).toBeDefined();
  expect(within(table).getByText("West")).toBeDefined();
  const user = userEvent.setup();
  await user.click(within(table).getByText("Priya"));
  const drawer = within(await screen.findByRole("dialog", { name: "Priya" }));
  await user.selectOptions(drawer.getByLabelText("Region in Legal"), "east");
  await user.click(drawer.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(seen.filter((r) => r.method === "PATCH")).toHaveLength(1));
  expect(await bodies(seen, "PATCH")).toEqual([{ memberships: [{ department: "legal", level: 1, scope: "own", region: "east" }] }]);
});

test("without roles in the release, the person editor has no Roles field", async () => {
  adminApi({ "GET /app/admin/roles": () => json([]) });
  renderAt("/app/admin/people");
  await userEvent.setup().click(await screen.findByText("Priya"));
  const drawer = within(await screen.findByRole("dialog", { name: "Priya" }));
  await drawer.findByLabelText("Level in Legal");
  expect(drawer.queryByRole("textbox", { name: "Roles" })).toBeNull();
});

test("resending an invite POSTs only the email and name, so an unsaved level stays unsaved, and shows the new link", async () => {
  const seen = adminApi({
    "GET /app/admin/users": () => json([{ ...PRIYA, status: "invited" }]),
    "POST /app/admin/users": () => json(invited(PRIYA, "new456"), 201),
  });
  renderAt("/app/admin/people");
  const user = userEvent.setup();
  await user.click(await screen.findByText("Priya"));
  const drawer = within(await screen.findByRole("dialog", { name: "Priya" }));
  await user.selectOptions(drawer.getByLabelText("Level in Legal"), "2"); // not saved
  await user.click(drawer.getByRole("button", { name: "Resend invite" }));
  expect((await inviteLink(drawer)).value).toBe(`${location.origin}/invite/pilot-local.new456`);
  expect(screen.queryByText(/gets a new email/)).toBeNull();
  expect(await bodies(seen, "POST")).toEqual([{ email: PRIYA.email, name: "Priya" }]); // the API keeps her saved L1
  expect(seen.filter((r) => r.method === "PATCH")).toEqual([]);
  await expectNoAxeViolations();
});

test("a resend the API refuses says why; a pending client admin has no Resend invite here", async () => {
  const deputy = { ...PRIYA, id: "0b4c6f2e-1111-4a2b-9c3d-0000000000cc", email: "deputy@pilot.demo", name: "Deputy", is_client_admin: true, memberships: [] };
  adminApi({
    "GET /app/admin/users": () => json([{ ...PRIYA, status: "invited" }, { ...deputy, status: "invited" }]),
    "POST /app/admin/users": () =>
      json(
        { type: "about:blank", title: "Conflict", status: 409, detail: "Email taken", request_id: "r", errors: [{ path: "/email", message: "Someone here already uses this email" }] },
        409,
      ),
  });
  renderAt("/app/admin/people");
  const user = userEvent.setup();
  await user.click(await screen.findByText("Priya"));
  const drawer = within(await screen.findByRole("dialog", { name: "Priya" }));
  await user.click(drawer.getByRole("button", { name: "Resend invite" })); // she accepted meanwhile
  expect(await screen.findByText("Someone here already uses this email")).toBeDefined();
  expect(drawer.queryByRole("textbox", { name: "Invite link" })).toBeNull();

  await user.click(drawer.getByRole("button", { name: "Close" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog", { name: "Priya" })).toBeNull());
  await user.click(screen.getByText("Deputy"));
  const admin = within(await screen.findByRole("dialog", { name: "Deputy" }));
  expect(admin.queryByRole("button", { name: "Resend invite" })).toBeNull(); // the owner renews it
});

// --- change requests (S2-24a) ---------------------------------------------------------------------

const TARGETS = {
  forms: [
    {
      id: "start",
      title: "Site",
      fields: [
        { key: "city", label: "City", type: "text" },
        { key: "store_model", label: "Store model", type: "select" },
      ],
    },
    { id: "bd_upload_loi", title: "Upload LOI", fields: [{ key: "loi_file", label: "LOI", type: "document" }] },
  ],
  field_types: ["text", "number", "select", "document"],
};
const STATE_AND_DISTRICT = {
  kind: "add_field",
  form: "start",
  fields: [
    { label: "State", type: "text", options: [] },
    { label: "District", type: "text", options: [] },
  ],
};
const REQUESTED = { note: null, review_note: null, shipped_in_version: null, created_at: "2026-11-02T09:00:00Z", updated_at: "2026-11-02T09:00:00Z" };
const REQUESTS = [
  { ...REQUESTED, id: "c2", kind: "add_field", payload: STATE_AND_DISTRICT, status: "submitted" },
  { ...REQUESTED, id: "c1", kind: "rename_field_label", payload: { kind: "rename_field_label", field: "city", label: "Town" }, status: "rejected", review_note: "Reports group by City" },
  { ...REQUESTED, id: "c0", kind: "add_field", payload: { kind: "add_field", form: "start" }, status: "shipped", shipped_in_version: 2 }, // stored under older rules
];

/** A client admin with the change-request API; returns the change-request calls it saw. */
function changesApi(routes: Record<string, Handler> = {}): Request[] {
  return adminApi({
    "GET /app/admin/change-requests": () => json(REQUESTS),
    "GET /app/admin/change-requests/targets": () => json(TARGETS),
    ...routes,
  });
}

async function openRequestForm() {
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Request a change" }));
  return { user, dialog: within(await screen.findByRole("dialog", { name: "Request a change" })) };
}

test("a client admin's Change requests page lists each request with its status and review note", async () => {
  changesApi();
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  await userEvent.setup().click(nav().getByRole("button", { name: "Change requests" }));
  const table = await screen.findByRole("table", { name: "Change requests" });
  expect(await within(table).findByText("Site: add State (text), District (text)")).toBeDefined();
  expect(within(table).getByText("Rename City to Town")).toBeDefined();
  expect(within(table).getByText("Rejected")).toBeDefined();
  expect(within(table).getByText("Reports group by City")).toBeDefined();
  expect(within(table).getByText("Add fields to a form")).toBeDefined();
  expect(within(table).getByText("Shipped in v2")).toBeDefined(); // the release that carries it (#46)

  cleanup();
  forget();
  signedInApi(sampleUi);
  renderAt("/app/admin/change-requests");
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeDefined();
  expect(nav().queryByRole("button", { name: "Change requests" })).toBeNull();
});

test("older change requests load a page at a time", async () => {
  const page = (offset: number, n: number) =>
    Array.from({ length: n }, (_, i) => ({ ...REQUESTS[1], id: `r${offset + i}` }));
  const seen = changesApi({
    "GET /app/admin/change-requests": (req) => {
      const offset = Number(new URL(req.url).searchParams.get("offset") ?? 0);
      return json(offset === 0 ? page(0, 100) : page(99, 4)); // a new request shifted r99 down
    },
  });
  renderAt("/app/admin/change-requests");
  const table = await screen.findByRole("table", { name: "Change requests" });
  await vi.waitFor(() => expect(within(table).getAllByText("Rename City to Town")).toHaveLength(100));
  await userEvent.setup().click(screen.getByRole("button", { name: "Load older requests" }));
  await vi.waitFor(() => expect(within(table).getAllByText("Rename City to Town")).toHaveLength(103));
  expect(screen.queryByRole("button", { name: "Load older requests" })).toBeNull(); // a short page is the end
  const lists = seen.filter((r) => r.method === "GET" && new URL(r.url).pathname === "/app/admin/change-requests");
  expect(lists.map((r) => new URL(r.url).search)).toEqual(["?limit=100&offset=0", "?limit=100&offset=100"]);
});

test("asking for State and District on the site form POSTs one add_field request with both", async () => {
  const seen = changesApi({ "POST /app/admin/change-requests": () => json(REQUESTS[0], 201) });
  renderAt("/app/admin/change-requests");
  const { user, dialog } = await openRequestForm();
  await user.selectOptions(dialog.getByLabelText(/^Form/), "start");
  await user.type(dialog.getByLabelText(/^Field 1/), "State");
  await user.click(dialog.getByRole("button", { name: "Add another field" }));
  await user.type(dialog.getByLabelText(/^Field 2/), "District");
  await user.type(dialog.getByLabelText(/^Note/), "For the GST registration");
  await user.click(dialog.getByRole("button", { name: "Send request" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog", { name: "Request a change" })).toBeNull());
  expect(await bodies(seen, "POST")).toEqual([{ payload: STATE_AND_DISTRICT, note: "For the GST registration" }]);
});

test("renaming City sends its field key; a target the release lacks shows under the selector", async () => {
  const refused = {
    type: "about:blank",
    title: "Unprocessable Content",
    status: 422,
    detail: "The request names something the published release doesn't have",
    request_id: "r",
    errors: [{ path: "/payload/field", message: "city isn't a field in the published release" }],
  };
  const seen = changesApi({ "POST /app/admin/change-requests": () => json(refused, 422) });
  renderAt("/app/admin/change-requests");
  const { user, dialog } = await openRequestForm();
  await user.selectOptions(dialog.getByLabelText(/^What do you need/), "add_select_option");
  const choices = (dialog.getByLabelText(/^Field/) as HTMLSelectElement).options;
  expect([...choices].map((o) => o.value)).toEqual(["", "store_model"]); // only lists take choices

  await user.selectOptions(dialog.getByLabelText(/^What do you need/), "rename_field_label");
  await user.selectOptions(dialog.getByLabelText(/^Field/), "city");
  await user.type(dialog.getByLabelText(/^New name/), "Town");
  await user.click(dialog.getByRole("button", { name: "Send request" }));
  expect(await dialog.findByText("city isn't a field in the published release")).toBeDefined();
  await user.click(dialog.getByRole("button", { name: "Send request" }));
  await vi.waitFor(() => expect(seen.filter((r) => r.method === "POST")).toHaveLength(2));
  const sent = { payload: { kind: "rename_field_label", field: "city", label: "Town" }, note: null };
  expect(await bodies(seen, "POST")).toEqual([sent, sent]);
  const keys = seen.filter((r) => r.method === "POST").map((r) => r.headers.get("Idempotency-Key"));
  expect(keys[0]).toMatch(/^[0-9a-f-]{36}$/);
  expect(keys[1]).toBe(keys[0]); // a resend from the same form can't store the request twice
});

test("the assistant drafts requests from a description and the admin sends each one (#63)", async () => {
  const required = { kind: "set_required", field: "city", required: true };
  const drafts = [
    { payload: STATE_AND_DISTRICT, note: "For the GST registration" },
    { payload: required, note: null },
  ];
  const seen = changesApi({
    "POST /app/admin/change-requests/draft": () => json({ drafts, reply: "Two requests." }),
    "POST /app/admin/change-requests": () => json(REQUESTS[0], 201),
  });
  renderAt("/app/admin/change-requests");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText(/^Describe what you need/), "State and District on sites; City always");
  await user.click(screen.getByRole("button", { name: "Draft requests" }));

  const drafted = within(await screen.findByRole("region", { name: "Drafted requests" }));
  expect(drafted.getByText("Two requests.")).toBeDefined();
  expect(drafted.getByText("Site: add State (text), District (text)")).toBeDefined();
  expect(drafted.getByText("For the GST registration")).toBeDefined();
  expect(drafted.getByText("Make City required")).toBeDefined();
  expect(seen.filter((r) => r.method === "POST")).toHaveLength(1); // nothing is sent until the admin says so

  await user.click(drafted.getByRole("button", { name: "Send: Make City required" }));
  await vi.waitFor(() => expect(drafted.queryByText("Make City required")).toBeNull());
  expect(drafted.getByText("Site: add State (text), District (text)")).toBeDefined(); // still to check
  const [, sent] = seen.filter((r) => r.method === "POST");
  expect(sent?.headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
  expect(await bodies(seen, "POST")).toEqual([
    { text: "State and District on sites; City always" },
    { payload: required, note: null },
  ]);
});

test("/invite/:token sets the password and opens the app", async () => {
  const sent: unknown[] = [];
  api({
    "POST /auth/invite/accept": async (r) => {
      sent.push(await r.json());
      return json(TOKEN);
    },
    "GET /app/me": (r) => (r.headers.get("authorization") === "Bearer t1" ? json(ME) : problem(401, "Sign in again")),
    "GET /app/ui": () => json(sampleUi),
  });
  renderAt("/invite/pilot-local.abc123");
  await userEvent.setup().type(await screen.findByLabelText(/New password/), "a-long-enough-password{Enter}");
  expect(await screen.findByRole("region", { name: "task_inbox" })).toBeDefined();
  expect(sent).toEqual([{ token: "pilot-local.abc123", password: "a-long-enough-password" }]);
});

test("an expired invite link says so", async () => {
  api({ "POST /auth/invite/accept": () => problem(404, "This invite link is invalid or has expired") });
  renderAt("/invite/pilot-local.old");
  await userEvent.setup().type(await screen.findByLabelText(/New password/), "a-long-enough-password{Enter}");
  expect(await screen.findByText(/invalid or has expired/)).toBeDefined();
});

test("an accept failure blames the password only when the API refused the password", async () => {
  let refused = false;
  api({
    "POST /auth/invite/accept": () =>
      refused
        ? json(
            {
              type: "about:blank",
              title: "Unprocessable Content",
              status: 422,
              detail: "Some values are not valid",
              request_id: "r",
              errors: [{ path: "/password", message: "String should have at least 12 characters" }],
            },
            422,
          )
        : problem(502, "The process engine could not handle the request"),
  });
  renderAt("/invite/pilot-local.abc123");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText(/New password/), "a-long-enough-password{Enter}");
  expect(await screen.findByText(/Try again, or ask your administrator/)).toBeDefined();
  expect(screen.queryByText(/Choose a password/)).toBeNull();

  refused = true;
  await user.click(screen.getByRole("button", { name: "Set password" }));
  expect(await screen.findByText("Choose a password of at least 12 characters.")).toBeDefined();
});

// --- appearance follows the user (#93) ------------------------------------------------------------

const scheme = () => document.documentElement.getAttribute("data-mantine-color-scheme");
const saved = (preferences: object) => ({ "GET /app/me": () => json({ ...ME, preferences }) });

test("dark + copper picked in another browser apply here, over this browser's older choice", async () => {
  localStorage.setItem(schemeStorageKey(ME.id), "light");
  localStorage.setItem(accentStorageKey(ME.id), "plum");
  signedInApi(sampleUi, saved({ color_scheme: "dark", accent: "copper" }));
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  expect([scheme(), primary()]).toEqual(["dark", "copper"]);
  // and the next load's pre-paint script starts from them
  expect(localStorage.getItem(schemeStorageKey(ME.id))).toBe("dark");
  expect(localStorage.getItem(accentStorageKey(ME.id))).toBe("copper");
});

/** One pick per render: jsdom has no layout, so the popover hides itself after the first. */
async function pick(name: string) {
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Appearance" }));
  await user.click(await screen.findByRole("button", { name }));
}

test("a pick in the appearance menu is saved to the server", async () => {
  const sent: unknown[] = [];
  signedInApi(sampleUi, {
    "PUT /app/me/preferences": async (r) => {
      sent.push(await r.json());
      return json({ color_scheme: null, accent: "copper" });
    },
  });
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  await pick("Accent: Copper");
  await vi.waitFor(() => expect(sent).toEqual([{ accent: "copper" }]));
  expect(primary()).toBe("copper");
});

test("a pick the server refuses still applies here, and says it wasn't saved", async () => {
  signedInApi(sampleUi, { "PUT /app/me/preferences": () => problem(500, "Boom") });
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  await pick("Accent: Plum");
  expect(await screen.findByText(/couldn't save your appearance to your account yet/)).toBeDefined();
  expect(primary()).toBe("plum");
});

const UNSYNCED = `zm:appearance-unsynced:${ME.id}`;
const refocus = () => window.dispatchEvent(new Event("visibilitychange")); // TanStack refetches /app/me

test("a pick that couldn't be saved survives the next /app/me, and a later retry saves it", async () => {
  const server = { color_scheme: null, accent: "copper" }; // saved from another device
  let up = false;
  const sent: unknown[] = [];
  signedInApi(sampleUi, {
    "GET /app/me": () => json({ ...ME, preferences: server }),
    "PUT /app/me/preferences": async (r) => {
      const body = (await r.json()) as object;
      sent.push(body);
      if (!up) return problem(503, "Down");
      Object.assign(server, body);
      return json(server);
    },
  });
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  await pick("Accent: Plum");
  await screen.findByText(/couldn't save your appearance/);

  refocus(); // still down: the server's copper must not replace plum here
  await vi.waitFor(() => expect(sent).toHaveLength(2));
  expect(localStorage.getItem(accentStorageKey(ME.id))).toBe("plum");
  expect(localStorage.getItem(UNSYNCED)).toBe("accent");

  up = true;
  refocus();
  await vi.waitFor(() => expect(localStorage.getItem(UNSYNCED)).toBeNull());
  expect(sent).toEqual([{ accent: "plum" }, { accent: "plum" }, { accent: "plum" }]);
  expect(server.accent).toBe("plum");
});

test("a choice this browser kept from before #93 is uploaded when the server has none", async () => {
  localStorage.setItem(accentStorageKey(ME.id), "plum");
  const sent: unknown[] = [];
  signedInApi(sampleUi, {
    "PUT /app/me/preferences": async (r) => {
      sent.push(await r.json());
      return json({ color_scheme: null, accent: "plum" });
    },
  });
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  await vi.waitFor(() => expect(sent).toEqual([{ accent: "plum" }])); // no scheme: none was picked here
  expect(primary()).toBe("plum");
});

test("a saved accent this shell doesn't know (neon) falls back to the client's, with a warning", async () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  signedInApi(sampleUi, saved({ color_scheme: null, accent: "neon" })); // the client's accent is teal
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  expect(primary()).toBe("teal");
  expect(warn).toHaveBeenCalledWith(expect.stringContaining('unknown accent "neon"'));
  warn.mockRestore();
});

const STUDIO = {
  persona: "legal:1",
  role: "Legal L1",
  personas: [
    { key: "legal:1", label: "Legal L1" },
    { key: "management:2", label: "Management L2" },
    { key: "initiator", label: "Initiator only" },
  ],
  release: "draft",
  seed: 0,
  placeholder_brand: true,
};

test("/preview#<token> shows the draft as Legal L1 under a banner; Sites and a Site page draw from fixture cases (#42)", async () => {
  Object.assign(blocks, { case_table: realBlocks.case_table, case_header: realBlocks.case_header });
  try {
    const asPreview = (body: unknown) => (r: Request) =>
      r.headers.get("authorization") === "Bearer p1" ? json(body) : problem(401, "Sign in again");
    const calls = api({
      "GET /app/me": asPreview({ ...ME, id: "00000000-0000-0000-0000-000000000000", email: "", name: "Legal L1", preview: true, preview_as: STUDIO }),
      "GET /app/ui": asPreview(sampleUi),
      "GET /app/tasks": asPreview([]),
      "GET /app/cases": asPreview(sampleCases),
      "GET /app/cases/MX-0001": asPreview(sampleCase()),
    });
    const banner = "Preview — draft of Matrix Retail as Legal L1";
    localStorage.setItem(accentStorageKey(ME.id), "copper"); // an earlier user's pick is not uploaded as the preview's

    renderAt("/preview#p1");
    expect(await screen.findByText(banner)).toBeDefined();
    expect(nav().getByText("Legal")).toBeDefined();

    cleanup();
    renderAt("/app/legal");
    const table = await screen.findByRole("table", { name: "Sites" });
    expect(await within(table).findByText("Indiranagar")).toBeDefined();
    expect(screen.getByText(banner)).toBeDefined();

    cleanup();
    renderAt("/app/cases/MX-0001");
    expect(await screen.findByRole("heading", { level: 1, name: "Indiranagar" })).toBeDefined();
    expect(screen.getByText(banner)).toBeDefined();

    // leaving forgets the preview token only: no /auth/logout, which would revoke the refresh
    // cookie of a real client user signed in in this browser
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Account: Legal L1" }));
    expect(screen.queryByRole("menuitem", { name: "Sign out" })).toBeNull();
    await user.click(await screen.findByRole("menuitem", { name: "Exit preview" }));
    expect(await screen.findByLabelText(/Workspace code/)).toBeDefined();

    // the token is the whole session: no refresh cookie is used, and nothing is written
    expect(calls).not.toContain("POST /auth/refresh");
    expect(calls.filter((c) => !c.startsWith("GET "))).toEqual([]);
  } finally {
    Object.assign(blocks, { case_table: testBlocks.case_table, case_header: testBlocks.case_header });
  }
});

test("S3-42: the banner switches the persona with no new link, and the look applies to the preview only", async () => {
  const asked: (string | null)[] = [];
  const me = (r: Request) => {
    asked.push(r.headers.get("x-preview-as"));
    const persona = r.headers.get("x-preview-as") ?? "legal:1";
    const role = persona === "management:2" ? "Management L2" : "Legal L1";
    return json({ ...ME, email: "", name: "Asha Rao", preview: true, preview_as: { ...STUDIO, persona, role } });
  };
  api({ "GET /app/me": me, "GET /app/ui": () => json(sampleUi), "GET /app/tasks": () => json([]), "GET /app/cases": () => json(sampleCases) });
  renderAt("/preview?theme=espresso&scheme=dark#p1");
  expect(await screen.findByText("Preview — draft of Matrix Retail as Legal L1")).toBeDefined();
  expect(document.documentElement.getAttribute("data-mantine-color-scheme")).toBe("dark");
  expect((screen.getByLabelText("Look") as HTMLSelectElement).value).toBe("espresso");
  expect(screen.getByText(/Logo: placeholder/)).toBeDefined();

  const user = userEvent.setup();
  await user.selectOptions(screen.getByLabelText("Persona"), "management:2");
  expect(await screen.findByText("Preview — draft of Matrix Retail as Management L2")).toBeDefined();
  expect(asked).toContain("management:2");
  await user.selectOptions(screen.getByLabelText("Look"), "quartz");
  expect((screen.getByLabelText("Look") as HTMLSelectElement).value).toBe("quartz");
  expect(localStorage.getItem(DEFAULT_SCHEME_KEY)).toBeNull(); // nothing of the preview's look is kept
});

test("S3-42: /preview reads the compare grid's persona, seed, release and look; anything malformed is left out", async () => {
  const { previewAskFrom } = await import("./session");
  expect(previewAskFrom("?as=legal:2&seed=3&release=live&theme=espresso&accent=blue&scheme=light")).toEqual({
    as: "legal:2",
    seed: 3,
    release: "live",
    look: { theme: "espresso", accent: "blue", scheme: "light" },
  });
  expect(previewAskFrom("?as=initiator")).toEqual({ as: "initiator" });
  expect(previewAskFrom("?as=Legal%20L1&seed=-1&release=v2&scheme=sepia")).toEqual({});
});

test("S3-42: only the owner console may frame the client app", () => {
  const [config] = Object.values(import.meta.glob<string>("../vercel.json", { query: "?raw", import: "default", eager: true }));
  const headers = (JSON.parse(config ?? "{}") as { headers: { source: string; headers: { key: string; value: string }[] }[] }).headers;
  const csp = headers.find((h) => h.source === "/(.*)")?.headers.find((h) => h.key === "Content-Security-Policy")?.value;
  expect(csp).toBe("frame-ancestors https://test-console.retailexpansion.in https://console.retailexpansion.in");
});

test("/preview without a token goes to the landing page", async () => {
  api({});
  renderAt("/preview");
  expect(await screen.findByLabelText(/Workspace code/)).toBeDefined();
});

// --- S3-34: the lead's Team page ------------------------------------------------------------------

const LEAD = { ...ME, memberships: [{ department: "legal", level: 2, scope: "department" }] };
const teamRow = (changes: Record<string, unknown>) => ({
  id: "t1",
  name: "Check invoice",
  flow: "store_launch",
  case_code: "MX-0001",
  stage: "legal",
  created: "2026-10-20T09:00:00Z",
  assignee: "u-asha",
  assignee_name: "Asha Rao",
  form_key: "zm:check",
  age_hours: 80,
  ...changes,
});

test("S3-34: Team lists open steps with reassign", async () => {
  let rows = [teamRow({}), teamRow({ id: "t2", name: "Sign off", assignee: null, assignee_name: null, age_hours: 5 })];
  const sent: unknown[] = [];
  signedInApi(sampleUi, {
    "GET /app/me": () => json(LEAD),
    "GET /app/team/tasks": () => json(rows),
    "GET /app/tasks/t1/assignee/candidates": () =>
      json({
        department: "Legal",
        people: [{ id: "u-ravi", name: "Ravi Kumar", email: "ravi@x.demo" }],
        holder_name: "Asha Rao",
        moves_field: false,
        reason_required: true,
        has_group: true,
      }),
    "POST /app/tasks/t1/assignee": async (r) => {
      sent.push(await r.json());
      rows = [teamRow({ assignee: "u-ravi", assignee_name: "Ravi Kumar" }), teamRow({ id: "t2", name: "Sign off", assignee: null, assignee_name: null, age_hours: 5 })];
      return json({ task_id: "t1", assignee: "u-ravi", assignee_name: "Ravi Kumar" });
    },
    "POST /app/tasks/t1/unclaim": () => json({ task_id: "t1", assignee: null, assignee_name: null }),
  });
  renderAt("/app");
  await screen.findByRole("region", { name: "task_inbox" });
  const user = userEvent.setup();
  await user.click(nav().getByRole("button", { name: "Team" }));
  const table = await screen.findByRole("table", { name: "Team steps" });
  expect(within(table).getByText("Asha Rao")).toBeDefined();
  expect(within(table).getByText("Unassigned")).toBeDefined();
  expect(within(table).getByText("3d")).toBeDefined(); // 80 hours
  expect(within(table).getByText("5h")).toBeDefined();
  expect(within(table).getAllByRole("button", { name: /^Release/ })).toHaveLength(1); // only a held step
  expect(nav().getByRole("button", { name: "Team" }).getAttribute("aria-current")).toBe("page");

  await user.click(within(table).getByRole("button", { name: "Reassign Check invoice" }));
  const dialog = await screen.findByRole("dialog", { name: "Reassign Check invoice" });
  expect(await within(dialog).findByText("Now with Asha Rao.")).toBeDefined();
  await user.click(within(dialog).getByRole("combobox", { name: /Who takes it/ }));
  await user.click(await screen.findByRole("option", { name: /Ravi Kumar/, hidden: true })); // the shell's own regions hide it from the tree
  await user.type(within(dialog).getByRole("textbox", { name: "Why" }), "Asha is out");
  await user.click(within(dialog).getByRole("button", { name: "Reassign" }));
  await waitFor(() => expect(sent).toEqual([{ user_id: "u-ravi", reason: "Asha is out" }]));
  expect(await within(await screen.findByRole("table", { name: "Team steps" })).findByText("Ravi Kumar")).toBeDefined();

  await user.click(screen.getByRole("button", { name: "Release Check invoice" }));
  expect(await screen.findByText("Check invoice is back with its group.")).toBeDefined();
});

test("Team: nothing open, and the page is for leads only", async () => {
  signedInApi(sampleUi, { "GET /app/me": () => json(LEAD), "GET /app/team/tasks": () => json([]) });
  renderAt("/app/team");
  expect(await screen.findByText("No open steps in your departments.")).toBeDefined();

  cleanup();
  forget();
  signedInApi(sampleUi);
  renderAt("/app/team");
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeDefined();
  expect(nav().queryByRole("button", { name: "Team" })).toBeNull();
});

test("Team: a failed load retries, and a refused release says why", async () => {
  let fail = true;
  signedInApi(sampleUi, {
    "GET /app/me": () => json(LEAD),
    "GET /app/team/tasks": () => (fail ? problem(500, "down") : json([teamRow({})])),
    "POST /app/tasks/t1/unclaim": () => problem(403, "Only whoever holds this step, or a supervisor, can release it"),
  });
  renderAt("/app/team");
  expect(await screen.findByText("Couldn't load the team's steps.")).toBeDefined();
  fail = false;
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Retry" }));
  await user.click(await screen.findByRole("button", { name: "Release Check invoice" }));
  expect(await screen.findByText("Only whoever holds this step, or a supervisor, can release it")).toBeDefined();
});

// S3-56: the client admin's Lists page
const CITIES = { key: "cities", label: "Cities", columns: [{ key: "name", label: "Name", type: "text" }, { key: "pop", label: "Population", type: "number" }], active_rows: 53 };
const cityRow = (i: number, active = true) => ({ id: `row-${i}`, values: { name: `Town ${i}`, pop: i }, active, updated_at: "2026-12-01T00:00:00Z" });

function listsApi(routes: Record<string, Handler> = {}): Request[] {
  return adminApi({
    "GET /app/admin/lists": () => json([CITIES]),
    "GET /app/admin/lists/cities/rows": (r) => {
      const page = Number(new URL(r.url).searchParams.get("page") ?? 1);
      const rows = Array.from({ length: page === 1 ? 50 : 3 }, (_, i) => cityRow((page - 1) * 50 + i));
      return json({ rows, total: 53, page, per_page: 50 });
    },
    ...routes,
  });
}

test("Lists shows 50 rows a page, and deactivates the rows picked", async () => {
  const seen = listsApi({ "POST /app/admin/lists/cities/deactivate": () => json({ count: 3 }) });
  renderAt("/app/admin/lists");
  const table = await screen.findByRole("table", { name: "Cities" });
  expect(await within(table).findByText("Town 0")).toBeDefined();
  expect(within(table).getAllByRole("row")).toHaveLength(51);
  expect(screen.getByText("1–50 of 53")).toBeDefined();
  const user = userEvent.setup();
  for (const name of ["Town 1", "Town 2", "Town 3"]) await user.click(within(table).getByRole("checkbox", { name: `Select ${name}` }));
  await user.click(screen.getByRole("button", { name: "Deactivate 3" }));
  await vi.waitFor(async () => expect(await bodies(seen, "POST")).toEqual([{ ids: ["row-1", "row-2", "row-3"], active: false }]));
  await user.click(screen.getByRole("button", { name: "Next page" }));
  expect(await within(screen.getByRole("table", { name: "Cities" })).findByText("Town 52")).toBeDefined();
});

test("adding a row sends its values; a value the API refuses shows on its field", async () => {
  let refused = true;
  const seen = listsApi({
    "POST /app/admin/lists/cities/rows": () =>
      refused
        ? json({ type: "about:blank", title: "Unprocessable", status: 422, detail: "Invalid", request_id: "r", errors: [{ path: "/values/pop", message: "Enter a number" }] }, 422)
        : json(cityRow(99), 201),
  });
  renderAt("/app/admin/lists");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Add row" }));
  const dialog = within(await screen.findByRole("dialog", { name: "Add to Cities" }));
  await user.type(dialog.getByLabelText("Name"), "Mysuru");
  await user.type(dialog.getByLabelText("Population"), "920550");
  await user.click(dialog.getByRole("button", { name: "Add row" }));
  expect(await dialog.findByText("Enter a number")).toBeDefined();
  refused = false;
  await user.click(dialog.getByRole("button", { name: "Add row" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog", { name: "Add to Cities" })).toBeNull());
  expect((await bodies(seen, "POST")).at(-1)).toEqual({ values: { name: "Mysuru", pop: 920550 } });
});

test("a row opens to edit, and deactivated rows can be shown and brought back", async () => {
  const seen = listsApi({
    "PATCH /app/admin/lists/cities/rows/row-0": () => json(cityRow(0)),
    "POST /app/admin/lists/cities/deactivate": () => json({ count: 1 }),
  });
  renderAt("/app/admin/lists");
  const user = userEvent.setup();
  await user.click(await screen.findByText("Town 0"));
  const dialog = within(await screen.findByRole("dialog", { name: "Edit row of Cities" }));
  await user.clear(dialog.getByLabelText("Name"));
  await user.type(dialog.getByLabelText("Name"), "Hubli");
  await user.click(dialog.getByRole("button", { name: "Save" }));
  await vi.waitFor(async () => expect(await bodies(seen, "PATCH")).toEqual([{ values: { name: "Hubli", pop: 0 } }]));
  await user.click(screen.getByLabelText("Show deactivated rows"));
  await vi.waitFor(() => expect(seen.some((r) => new URL(r.url).searchParams.get("inactive") === "true")).toBe(true));
  await user.click(await screen.findByRole("checkbox", { name: "Select Town 4" }));
  await user.click(screen.getByRole("button", { name: "Reactivate 1" }));
  await vi.waitFor(async () => expect((await bodies(seen, "POST")).at(-1)).toEqual({ ids: ["row-4"], active: true }));
});

test("issue 248: Bulk actions holds every Bengaluru case in Legal with a reason, and sends a broadcast step to them", async () => {
  const seen = adminApi({
    "GET /app/admin/broadcasts": () => json([{ flow: "store_launch", key: "fssai", label: "Re-check FSSAI", stages: ["legal"] }]),
    "POST /app/admin/bulk/select": () => json({ cases: ["MX-0001", "MX-0002"] }),
    "POST /app/admin/bulk/hold": () => json({ action: "hold", cases: ["MX-0001", "MX-0002"], skipped: [] }),
    "POST /app/admin/broadcasts/fssai": () => json({ broadcast: "fssai", cases: ["MX-0001"] }),
  });
  renderAt("/app/admin/bulk");
  const user = userEvent.setup();
  expect(await screen.findByRole("heading", { name: "Bulk actions" })).toBeDefined();
  await user.click(screen.getByRole("combobox", { name: "Stage (optional)" }));
  await user.click(await screen.findByRole("option", { name: "Legal", hidden: true }));
  await user.type(screen.getByRole("textbox", { name: "City (optional)" }), "Bengaluru");
  await user.click(screen.getByRole("button", { name: "Show matching cases" }));
  expect(await screen.findByText(/2 cases match/)).toBeDefined();
  await user.type(screen.getByRole("textbox", { name: /Why/ }), "City launch freeze");
  await user.click(screen.getByRole("button", { name: "Put on hold" }));
  expect(await screen.findByText("2 cases put on hold")).toBeDefined();
  await user.click(screen.getByRole("combobox", { name: "Step" }));
  await user.click(await screen.findByRole("option", { name: "Re-check FSSAI", hidden: true }));
  await user.click(screen.getByRole("button", { name: "Send to the matching cases" }));
  expect(await screen.findByText("The step opened in MX-0001.")).toBeDefined();
  const filter = { flow: "store_launch", stage: "legal", fields: { city: "Bengaluru" } };
  const posts = await bodies(seen, "POST");
  expect(posts).toEqual([filter, { filter, reason: "City launch freeze" }, filter]);
});

// S3-59: the client admin's Import wizard
const SHEET = {
  id: "imp-1",
  kind: "cases",
  target: "store_launch",
  file_name: "sites.xlsx",
  status: "ready",
  total: 2,
  imported: 0,
  skipped: 0,
  failed: 0,
  headers: ["Site ID", "Site", "Status"],
  sample: [{ "Site ID": "S-01", Site: "Indiranagar", Status: "LOI signed" }],
  values: { Status: ["LOI signed", "Launched"] },
  fields: [{ key: "site_name", label: "Site name", type: "text", required: false }],
  stages: [
    { key: "bd_qualification", name: "BD qualification" },
    { key: "legal", name: "Legal" },
  ],
  mapping: {
    columns: { Site: "site_name" },
    id_column: "Site ID",
    status_column: "Status",
    statuses: { "LOI signed": { outcome: "open", stages: ["legal"] }, Launched: { outcome: "completed", stages: [] } },
    dates: {},
  },
  created_at: "2026-12-01T00:00:00Z",
};
const DRY = {
  rows: [
    { row: 2, ref: "S-01", action: "import", outcome: "open", stages: ["legal"], errors: [] },
    { row: 3, ref: "S-02", action: "refuse", outcome: null, stages: [], errors: ["The status 'On hold' isn't mapped to a stage"] },
  ],
  ready: 1,
  skipped: 0,
  refused: 1,
  warnings: ["1 row lacks Monthly rent, which a rule uses"],
};
const progress = (position: number, done: boolean) => ({
  status: done ? "done" : "running",
  total: 2,
  position,
  imported: position - 1,
  skipped: 0,
  failed: 1,
  errors: ["Row 3: no status"],
  done,
});

test("S3-59: Import uploads a sheet, dry-runs the mapping, imports in batches and undoes", { timeout: 20_000 }, async () => {
  let runs = 0;
  const seen = adminApi({
    "GET /app/admin/lists": () => json([CITIES]),
    "POST /app/admin/imports": () => json(SHEET, 201),
    "POST /app/admin/imports/imp-1/dry-run": () => json(DRY),
    "POST /app/admin/imports/imp-1/run": () => json(++runs === 1 ? progress(1, false) : progress(2, true)),
    "POST /app/admin/imports/imp-1/undo": () => json({ count: 1 }),
  });
  renderAt("/app/admin/import");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("combobox", { name: "What to import" }));
  await user.click(await screen.findByRole("option", { name: "Sites (Store launch)", hidden: true }));
  await user.upload(screen.getByLabelText("Sheet"), new File(["a,b\n1,2\n"], "sites.csv", { type: "text/csv" }));
  expect(await screen.findByText("sites.xlsx: 2 rows.")).toBeDefined();
  await user.click(screen.getByRole("button", { name: "Dry run" }));
  expect(await screen.findByText("1 to import, 0 imported before, 1 refused.")).toBeDefined();
  expect(screen.getByText("The status 'On hold' isn't mapped to a stage")).toBeDefined();
  expect(screen.getByText("1 row lacks Monthly rent, which a rule uses")).toBeDefined();
  const [upload, mapping] = (await bodies(seen, "POST")) as [{ kind: string; target: string; content: string }, unknown];
  expect([upload.kind, upload.target, atob(upload.content)]).toEqual(["cases", "store_launch", "a,b\n1,2\n"]);
  expect(mapping).toEqual(SHEET.mapping);
  await user.click(screen.getByRole("button", { name: "Import 1 rows" }));
  expect(await screen.findByText("1 imported, 0 skipped, 1 failed of 2.")).toBeDefined();
  expect(runs).toBe(2);
  await user.click(screen.getByRole("button", { name: "Undo this import" }));
  expect(await screen.findByText("Undone: 1 removed.")).toBeDefined();
  await user.click(screen.getByRole("button", { name: "Start over" }));
  expect(await screen.findByLabelText("Sheet")).toBeDefined();
});

test("S3-59: a status's picks become where the case is", async () => {
  const { statusOf } = await import("./Import");
  expect(statusOf([])).toBeNull();
  expect(statusOf(["legal", "finance"])).toEqual({ outcome: "open", stages: ["legal", "finance"] });
  expect(statusOf(["legal", "completed"])).toEqual({ outcome: "completed", stages: [] });
  expect(statusOf(["closed:legal"])).toEqual({ outcome: "closed", stages: ["legal"] });
});

// S3-58: the client admin's Holidays page
const DIWALI = { id: 1, date: "2026-11-08", name: "Diwali", region: null };
const RAJYOTSAVA = { id: 2, date: "2026-11-01", name: "Rajyotsava", region: "ka" };

test("S3-58: with no regions the Holidays page has no region column; a holiday is added and removed", async () => {
  let refused = true;
  const seen = adminApi({
    "GET /app/admin/holidays": () => json({ holidays: [DIWALI], regions: [], timezone: "Asia/Kolkata" }),
    "POST /app/admin/holidays": () =>
      refused
        ? json({ type: "about:blank", title: "Unprocessable", status: 422, detail: "Invalid", request_id: "r", errors: [{ path: "/date", message: "There is already a holiday that day" }] }, 422)
        : json({ id: 3, date: "2026-08-15", name: "Independence Day", region: null }, 201),
    "DELETE /app/admin/holidays/1": () => new Response(null, { status: 204 }),
  });
  renderAt("/app/admin/holidays");
  const table = await screen.findByRole("table", { name: "Holidays" });
  expect(await within(table).findByText("Diwali")).toBeDefined();
  expect(within(table).getByText("Sun, 8 Nov 2026")).toBeDefined();
  expect(within(table).queryByRole("columnheader", { name: /Region/ })).toBeNull();
  expect(screen.queryByLabelText("Region")).toBeNull();
  expect(screen.getByText(/in Asia\/Kolkata time/)).toBeDefined();
  const user = userEvent.setup();
  await user.type(screen.getByLabelText(/^Date/), "2026-08-15");
  await user.type(screen.getByLabelText(/^Name/), "Independence Day");
  await user.click(screen.getByRole("button", { name: "Add holiday" }));
  expect(await screen.findByText("There is already a holiday that day")).toBeDefined();
  refused = false;
  await user.click(screen.getByRole("button", { name: "Add holiday" }));
  await vi.waitFor(async () => expect((await bodies(seen, "POST")).at(-1)).toEqual({ date: "2026-08-15", name: "Independence Day", region: null }));
  await user.click(within(table).getByRole("button", { name: "Remove Diwali" }));
  await vi.waitFor(() => expect(seen.some((r) => r.method === "DELETE")).toBe(true));
});

test("S3-58: with regions the Holidays page shows a region column and picks a region", async () => {
  const seen = adminApi({
    "GET /app/admin/holidays": () => json({ holidays: [RAJYOTSAVA, DIWALI], regions: [{ key: "ka", name: "Karnataka" }], timezone: "Asia/Kolkata" }),
    "POST /app/admin/holidays": () => json({ ...RAJYOTSAVA, id: 4, date: "2027-11-01" }, 201),
  });
  renderAt("/app/admin/holidays");
  const table = await screen.findByRole("table", { name: "Holidays" });
  expect(await within(table).findByRole("columnheader", { name: /Region/ })).toBeDefined();
  expect(within(table).getByText("Karnataka")).toBeDefined();
  expect(within(table).getByText("All")).toBeDefined();
  const user = userEvent.setup();
  await user.type(screen.getByLabelText(/^Date/), "2027-11-01");
  await user.type(screen.getByLabelText(/^Name/), "Rajyotsava");
  await user.click(screen.getByLabelText("Region", { selector: "input" }));
  await user.click(await screen.findByRole("option", { name: "Karnataka", hidden: true }));
  await user.click(screen.getByRole("button", { name: "Add holiday" }));
  await vi.waitFor(async () => expect((await bodies(seen, "POST")).at(-1)).toEqual({ date: "2027-11-01", name: "Rajyotsava", region: "ka" }));
});

test("#245: an admin's nav counts the stuck cases; the page says where each stopped, and Retry tries it again", async () => {
  let stuck = [
    { id: "i1", case_code: "MX-0007", flow: "store_launch", stage: "Legal", step: null, since: "2026-12-13T08:00:00Z", message: null },
    { id: "i2", case_code: "MX-0009", flow: "store_launch", stage: "BD", step: "Open the vendor", since: "2026-12-13T09:00:00Z", message: "No such flow" },
  ];
  const seen = adminApi({
    "GET /app/admin/attention": () => json(stuck),
    "POST /app/admin/attention/i1/retry": () => {
      stuck = stuck.slice(1);
      return new Response(null, { status: 204 });
    },
    "POST /app/admin/attention/i2/retry": () => json({ detail: "The engine didn't answer" }, 502),
  });
  renderAt("/app");
  const user = userEvent.setup();
  await screen.findByRole("navigation", { name: "Main" });
  await user.click(await nav().findByRole("button", { name: /Needs attention.*2/ }));
  const table = await screen.findByRole("table", { name: "Stuck cases" });
  expect(await within(table).findByText("Couldn't start")).toBeDefined();
  expect(within(table).getByText("Open the vendor didn't finish")).toBeDefined();
  expect(within(table).getByText("No such flow")).toBeDefined();
  expect(within(table).getByRole("link", { name: "MX-0007" }).getAttribute("href")).toBe("/app/cases/MX-0007");

  await user.click(within(table).getByRole("button", { name: "Retry MX-0007" }));
  expect(await screen.findByText(/MX-0007 moves on if it works/)).toBeDefined();
  await vi.waitFor(() => expect(within(table).queryByText("MX-0007")).toBeNull());
  await user.click(within(table).getByRole("button", { name: "Retry MX-0009" }));
  expect(await screen.findByText("The engine didn't answer")).toBeDefined();
  expect(seen.filter((r) => r.method === "POST").length).toBe(2);
});

test("#245: a connector's failed step is done by hand with the values it would have filled", async () => {
  const by_hand = [
    { key: "vendor_code", label: "Vendor code", type: "text", options: [] },
    { key: "active", label: "Active", type: "yes_no", options: [] },
  ];
  let stuck = [{ id: "i1", case_code: "MX-0007", flow: "f", stage: "Legal", step: "Create vendor", since: "2026-12-13T08:00:00Z", message: "erp answered 503", by_hand }];
  let refuse = true;
  const seen = adminApi({
    "GET /app/admin/attention": () => json(stuck),
    "POST /app/admin/attention/i1/by-hand": () => {
      if (refuse) return json({ detail: "The form isn't valid", errors: [{ path: "/vendor_code", message: "Vendor code is too short" }] }, 422);
      stuck = [];
      return new Response(null, { status: 204 });
    },
  });
  renderAt("/app/admin/attention");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Do MX-0007 by hand" }));
  const dialog = within(await screen.findByRole("dialog", { name: "Create vendor: MX-0007" }));
  const done = dialog.getByRole("button", { name: "Mark done" });
  expect((done as HTMLButtonElement).disabled).toBe(true); // the code is missing
  await user.type(dialog.getByRole("textbox", { name: "Vendor code" }), "V");
  await user.click(done);
  expect((await dialog.findByRole("alert")).textContent).toBe("Vendor code is too short");
  refuse = false;
  await user.click(done);
  expect(await screen.findByText("MX-0007 moves on.")).toBeDefined();
  expect((await bodies(seen, "POST")).at(-1)).toEqual({ values: { vendor_code: "V", active: false } });
});

test("#245: every admin page is the current one in the nav", async () => {
  adminApi({ "GET /app/admin/holidays": () => json({ holidays: [], regions: [], timezone: "Asia/Kolkata" }), "GET /app/admin/attention": () => json([]) });
  renderAt("/app/admin/holidays");
  await screen.findByRole("table", { name: "Holidays" });
  expect(nav().getByRole("button", { name: "Holidays" }).getAttribute("aria-current")).toBe("page");
  expect(nav().getByRole("button", { name: "Needs attention" })).toBeDefined(); // nothing stuck: no count
});
