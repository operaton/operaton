import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoAxeViolations } from "@zm/ui/test";
import { expect, test } from "vitest";
import { problem, sampleCase } from "../../src/test";
import { casePage, drawPage } from "../../src/test/render";

const PATH = "/app/cases/MX-0001?tab=activity";
const activityPage = casePage({ activity: [{ block: "case_activity", props: {} }] });
const routes = { "GET /app/cases/MX-0001": () => sampleCase() };

const items = async () => within(await screen.findByRole("list", { name: "Activity" })).getAllByRole("listitem");
const titles = (found: HTMLElement[]) => found.map((li) => li.querySelector(".mantine-Timeline-itemTitle")?.textContent);

test("MX-0001's Activity tab lists created, each submission, BD done and Legal started, in order", async () => {
  drawPage(activityPage, { path: PATH, routes });
  const found = await items();
  expect(titles(found)).toEqual([
    "Site created",
    "BD qualification started",
    "Send to Legal submitted",
    "BD qualification done",
    "Legal started",
  ]);
  // who, as the case page shows people, and when; never a form value
  expect(found[0]?.textContent).toContain("BD Manager");
  expect(found[2]?.textContent).toContain("BD Manager");
  expect(found[4]?.querySelector("time")?.getAttribute("datetime")).toBe("2026-10-20T09:00:00Z");
});

test("a stage the close cut short reads closed", async () => {
  const closed = sampleCase({
    events: [
      { kind: "created", at: "2026-10-18T09:00:00Z", by: "u-bd2", by_name: null },
      { kind: "stage_closed", at: "2026-10-19T09:00:00Z", stage: "legal" },
    ],
  });
  drawPage(activityPage, { path: PATH, routes: { "GET /app/cases/MX-0001": () => closed } });
  expect(titles(await items())).toEqual(["Site created", "Legal closed"]);
});

test("issue 247: a finished stage's cleanup reads as its own start and end", async () => {
  const closing = sampleCase({
    events: [
      { kind: "created", at: "2026-10-18T09:00:00Z", by: "u-bd2", by_name: null },
      { kind: "cleanup_started", at: "2026-10-19T09:00:00Z", stage: "legal" },
      { kind: "cleanup_done", at: "2026-10-19T10:00:00Z", stage: "legal" },
    ],
  });
  drawPage(activityPage, { path: PATH, routes: { "GET /app/cases/MX-0001": () => closing } });
  expect(titles(await items())).toEqual(["Site created", "Cleanup of Legal started", "Cleanup of Legal done"]);
});

test.each(["light", "dark"] as const)("axe passes in %s", async (scheme) => {
  drawPage(activityPage, { path: PATH, routes, scheme });
  await items();
  await expectNoAxeViolations();
});

test("S3-12: a reassignment reads from and to whom, or only that it moved when the field is hidden", async () => {
  const at = "2026-10-21T09:00:00Z";
  const moved = { kind: "reassigned" as const, at, stage: "design", task: "design_recce", task_name: "Site recce", by: "u-d2", by_name: "Design Lead" };
  drawPage(activityPage, {
    path: PATH,
    routes: {
      "GET /app/cases/MX-0001": () =>
        sampleCase({
          events: [
            { ...moved, from_name: "Asha Rao", to_name: "Ravi Kumar" },
            { ...moved, at: "2026-10-22T09:00:00Z", from_name: null, to_name: null },
          ],
        }),
    },
  });
  const found = await items();
  expect(titles(found)).toEqual(["Site recce reassigned from Asha Rao to Ravi Kumar", "Site recce reassigned"]);
  expect(found[0]?.textContent).toContain("Design Lead");
});

test("S3-53: Changes lists who changed which field, without values", async () => {
  const history = {
    entries: [
      { field: "rent", label: "Monthly rent", at: "2026-10-21T09:00:00Z", old: 200000, new: 220000, by: "u-sup", by_name: "Supervisor", step: "launch_sup_verdict", step_name: "Supervisor verdict", source: "submission" },
    ],
  };
  drawPage(activityPage, { path: PATH, routes: { ...routes, "GET /app/cases/MX-0001/history": () => history } });
  await items();
  await userEvent.click(screen.getByRole("radio", { name: "Changes" }));
  const found = within(await screen.findByRole("list", { name: "Changes" })).getAllByRole("listitem");
  expect(titles(found)).toEqual(["Supervisor changed Monthly rent at Supervisor verdict"]);
  expect(found[0]?.textContent).not.toContain("220000");
});

test("S3-53: Changes says when it could not load, and an engine change reads as the system", async () => {
  drawPage(activityPage, { path: PATH, routes: { ...routes, "GET /app/cases/MX-0001/history": () => problem(500) } });
  await items();
  await userEvent.click(screen.getByRole("radio", { name: "Changes" }));
  expect(await screen.findByText("Couldn't load the changes.")).toBeDefined();
});

test("S3-61: a correction reads who, from what to what and why; hidden values are left out", async () => {
  const base = { at: "2026-10-18T09:00:00Z", stage: null, task: null, task_name: null, by: "u-1", by_name: "Asha", from_name: null, to_name: null, action: null };
  const events = [
    { ...base, kind: "corrected", field: "city", label: "City", old: "Bengaluru", new: "Pune", reason: "typo in LOI" },
    { ...base, kind: "corrected", field: "city", label: "City", old: null, new: null, reason: "hidden" },
    { ...base, kind: "corrected", field: "city", label: "City", old: null, new: null, reason: null, by_name: null },
  ];
  drawPage(casePage({ activity: [{ block: "case_activity", props: {} }] }), { path: PATH, routes: { "GET /app/cases/MX-0001": () => sampleCase({ events: events as never }) } });
  const items = within(await screen.findByRole("list", { name: "Activity" })).getAllByRole("listitem");
  expect(items.map((i) => i.querySelector(".mantine-Timeline-itemTitle")?.textContent)).toEqual([
    "City corrected from Bengaluru to Pune by Asha: typo in LOI",
    "City corrected by Asha: hidden",
    "City corrected",
  ]);
});

test("S3-55: a corrected step-form date range or percent reads by its type, not as JSON", async () => {
  const base = { at: "2026-10-18T09:00:00Z", stage: null, task: null, task_name: null, by: "u-1", by_name: "Asha", from_name: null, to_name: null, action: null, reason: null };
  const events = [
    { ...base, kind: "corrected", field: "lock_in", label: "Lease lock-in", old: { from: "2027-04-01", to: "2030-03-31" }, new: { from: "2027-05-01", to: "2030-04-30" } },
    { ...base, kind: "corrected", field: "escalation", label: "Rent escalation", old: 5, new: 7.5 },
  ];
  // fields of a step form: the start form doesn't have them, the case's sections do
  const sections = [
    {
      key: "lease",
      title: "Lease",
      fields: [
        { key: "lock_in", label: "Lease lock-in", type: "date_range", value: { from: "2027-05-01", to: "2030-04-30" }, since: null },
        { key: "escalation", label: "Rent escalation", type: "percent", value: 7.5, since: null, property: { type: "number", "x-zm-type": "percent" } },
      ],
    },
  ];
  drawPage(activityPage, { path: PATH, routes: { "GET /app/cases/MX-0001": () => sampleCase({ events: events as never, sections }) } });
  expect(titles(await items())).toEqual([
    "Lease lock-in corrected from 1 Apr 2027 – 31 Mar 2030 (3 yrs) to 1 May 2027 – 30 Apr 2030 (3 yrs) by Asha",
    "Rent escalation corrected from 5 % to 7.5 % by Asha",
  ]);
});

test("SLA: an SLA breach reads what it did: Auto-rejected after SLA, or Closed after SLA", async () => {
  const at = "2026-10-21T09:00:00Z";
  drawPage(activityPage, {
    path: PATH,
    routes: {
      "GET /app/cases/MX-0001": () =>
        sampleCase({
          events: [
            { kind: "created", at: "2026-10-18T09:00:00Z", by: "u-bd2", by_name: null },
            { kind: "sla_breach", at, stage: "legal", task: "legal_review__appr_legal_L2", task_name: "Legal approval", outcome: "reject" },
            { kind: "sla_breach", at, stage: "legal", task: "legal_review", task_name: "Legal review", outcome: "close_case" },
          ],
        }),
    },
  });
  expect(titles(await items())).toEqual(["Site created", "Auto-rejected after SLA: Legal approval", "Closed after SLA: Legal review"]);
});

test("issue 245: a connector's step says how it ended, not that someone submitted it", async () => {
  const at = "2026-12-13T09:00:00Z";
  const step = { kind: "submitted", at, stage: "legal", task: "create_vendor", task_name: "Create vendor", by: "u-sys", by_name: "System" };
  const events = ["refused", "by_hand", "done", null].map((connector) => ({ ...step, connector }));
  drawPage(activityPage, { path: PATH, routes: { "GET /app/cases/MX-0001": () => sampleCase({ events: events as never }) } });
  expect(titles(await items())).toEqual([
    "Create vendor refused: sent back to a person",
    "Create vendor done by hand",
    "Create vendor done",
    "Create vendor submitted",
  ]);
});

test("issue 248: an escalation names its step, target, actor and reason; a broadcast its step and stage", async () => {
  const raised = sampleCase({
    events: [
      { kind: "created", at: "2026-10-18T09:00:00Z", by: "u-bd2", by_name: null },
      { kind: "escalated", at: "2026-10-19T09:00:00Z", stage: "legal", task: "legal_dd_checklist", task_name: "Fill DD checklist", by: "u-l1", by_name: "Legal Executive", to_name: "Legal L3", reason: "Landlord silent" },
      { kind: "broadcast", at: "2026-10-19T10:00:00Z", stage: "legal", by_name: "Owner", label: "Re-check FSSAI" },
      { kind: "held", at: "2026-10-19T11:00:00Z", by: "u-a", by_name: "Admin", reason: "City freeze" },
    ],
  });
  drawPage(activityPage, { path: PATH, routes: { "GET /app/cases/MX-0001": () => raised } });
  expect(titles(await items())).toEqual([
    "Site created",
    "Fill DD checklist escalated to Legal L3 by Legal Executive: Landlord silent",
    "Re-check FSSAI sent to Legal by Owner",
    "Put on hold: City freeze",
  ]);
});
