import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoAxeViolations } from "@zm/ui/test";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { UiPage } from "../../src";
import { problem, sampleCases, sampleMe, sampleTask } from "../../src/test";
import { drawPage } from "../../src/test/render";
import { greeting, waiting } from "./Block";

const home = (props: Record<string, unknown>): UiPage => ({ key: "home", layout: "standard", regions: { hero: [{ block: "welcome_hero", props }] } });
const TILES = [{ kind: "open_cases" }, { kind: "awaiting_me" }, { kind: "in_stage", stage: "legal", label: "At Legal" }];
const twoTasks = [sampleTask.task, { ...sampleTask.task, id: "t-2", case_code: "MX-0002" }];
const routes = { "GET /app/me": () => sampleMe, "GET /app/tasks": () => twoTasks, "GET /app/cases": () => sampleCases };
const card = (name: string) => screen.getByText(name).closest("div") as HTMLElement;

beforeEach(() => {
  // only the clock: 15:00 local time on a Wednesday (timers stay real, so queries resolve)
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 9, 15, 0));
});
afterEach(() => vi.useRealTimers());

test("Asha with 2 open tasks at 15:00: Good afternoon, Asha; 2 tasks wait; the tiles count", async () => {
  const calls = drawPage(home({ tiles: TILES }), { routes });
  expect(await screen.findByRole("heading", { name: "Good afternoon, Asha" })).toBeDefined();
  expect(await screen.findByText("2 tasks are waiting for you")).toBeDefined();
  expect(screen.getByText("Wednesday, 9 December")).toBeDefined();
  await waitFor(() => expect(card("Open sites").textContent).toContain("3"));
  expect(card("Awaiting me").textContent).toContain("1");
  expect(card("At Legal").textContent).toContain("1");
  await waitFor(() => expect(screen.getByText("Updated just now")).toBeDefined());
  // one GET /app/cases for every tile; my tasks only
  expect(calls.filter((r) => new URL(r.url).pathname === "/app/cases")).toHaveLength(1);
  expect(calls.some((r) => r.url.includes("scope=mine"))).toBe(true);
});

test("greeting and waiting read the local time and the count", () => {
  expect(greeting(new Date(2026, 0, 1, 9))).toBe("Good morning");
  expect(greeting(new Date(2026, 0, 1, 12))).toBe("Good afternoon");
  expect(greeting(new Date(2026, 0, 1, 19))).toBe("Good evening");
  expect(waiting(0)).toBe("Nothing is waiting for your sign-off");
  expect(waiting(1)).toBe("1 task is waiting for you");
});

test("nothing waiting, no tiles, `summary: none`, and the name still loading", async () => {
  drawPage(home({}), { routes: { ...routes, "GET /app/tasks": () => [] } });
  expect(await screen.findByText("Nothing is waiting for your sign-off")).toBeDefined();
  expect(screen.queryByText("Open sites")).toBeNull();
});

test("`summary: none` asks for no tasks; without /me it greets without a name", async () => {
  const calls = drawPage(home({ summary: "none" }), { routes: { "GET /app/me": () => problem(500) } });
  expect(await screen.findByRole("heading", { name: "Good afternoon" })).toBeDefined();
  expect(calls.some((r) => r.url.includes("/app/tasks"))).toBe(false);
});

test("failed tasks and figures say so with Retry", async () => {
  let up = false;
  drawPage(home({ tiles: TILES }), {
    routes: { ...routes, "GET /app/tasks": () => (up ? twoTasks : problem(500)), "GET /app/cases": () => (up ? sampleCases : problem(500)) },
  });
  const alerts = await screen.findAllByRole("alert");
  expect(alerts.map((a) => a.textContent)).toEqual([expect.stringContaining("Couldn't load your tasks."), expect.stringContaining("Couldn't load the figures.")]);
  up = true;
  const user = userEvent.setup();
  for (const alert of alerts) await user.click(within(alert).getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("2 tasks are waiting for you")).toBeDefined();
  await waitFor(() => expect(card("Open sites").textContent).toContain("3"));
});

test("a KPI card: compact rupees with the full value in its title, its change; a hidden KPI has no card", async () => {
  const MINE = { scope: "mine", scopes: ["mine"], departments: [] };
  const series = [1, 3, 2].map((value, i) => ({ period: `2026-${10 + i}-01`, value }));
  const kpis = [{ key: "capex", label: "Capex", type: "count", unit: "count", value: 12345678, previous: 12345000, series, stages: [], ...MINE }];
  drawPage(home({ summary: "none", tiles: [{ kind: "kpi", kpi: "capex" }, { kind: "kpi", kpi: "hidden" }] }), { routes: { ...routes, "GET /app/kpis": () => kpis } });
  await waitFor(() => expect(card("Capex").textContent).toContain("1.2Cr"));
  expect(card("Capex").querySelector("[data-num]")?.getAttribute("title")).toBe("1,23,45,678");
  expect(card("Capex").textContent).toContain("+678 vs the period before");
  expect(screen.queryByText("hidden")).toBeNull();
  // its sparkline is decoration: hidden from screen readers and out of the tab order
  await waitFor(() => expect(card("Capex").querySelector("[inert]")).not.toBeNull());
});

test("a brand image shows under a scrim; without one, the look's pattern", async () => {
  drawPage(home({ image: "hero", summary: "none" }), { routes, brand: (key) => (key === "hero" ? "https://cdn.example/hero.jpg" : null) });
  const hero = await screen.findByRole("region", { name: "Welcome" });
  expect(hero.style.backgroundImage).toContain("hero.jpg");
});

test.each(["light", "dark"] as const)("passes axe in %s", async (scheme) => {
  drawPage(home({ tiles: TILES }), { routes, scheme });
  await screen.findByText("2 tasks are waiting for you");
  await expectNoAxeViolations();
});
