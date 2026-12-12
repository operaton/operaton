import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoAxeViolations, renderWithZm } from "@zm/ui/test";
import { expect, test, vi } from "vitest";
import { sampleApproval as APPR } from "./samples";
import type { FormSchema } from "./validate";
import { ZmForm, type ZmFormProps } from "./ZmForm";

// S2-11: an approval step's outcomes as the ApprovalBar, on the compiled QSR Legal L3 approval form.
const OUTCOME = "qsr_licences__appr_legal_L3_outcome";
const COMMENT = "qsr_licences__appr_legal_L3_comment";
const REASONS = [
  { id: "title", label: "Title not clear" },
  { id: "zoning", label: "Zoning doesn't allow it" },
];

/** The same form with one outcome per send-back target, as the compiler makes it for a list (S3-D6). */
function withTargets(): FormSchema {
  const options = [
    { id: "approve", label: "Approve" },
    { id: "send_back__qsr_licences", label: "Send back to Statutory licences" },
    { id: "send_back__qsr_dd", label: "Send back to Due diligence" },
    { id: "reject", label: "Reject" },
  ];
  const ids = options.map((o) => o.id);
  return {
    ...APPR,
    properties: { ...APPR.properties, [OUTCOME]: { ...APPR.properties[OUTCOME], enum: ids, "x-zm-options": options } },
    if: { properties: { [OUTCOME]: { enum: ids.filter((i) => i !== "approve") } }, required: [OUTCOME] },
  } as FormSchema;
}

function render(props: Partial<ZmFormProps> = {}) {
  const onSubmit = vi.fn<ZmFormProps["onSubmit"]>(async () => undefined);
  const view = renderWithZm(<ZmForm schema={APPR} layout={[]} onSubmit={onSubmit} approval={{ reasons: [] }} {...props} />);
  return { ...view, onSubmit, user: userEvent.setup() };
}

test("Approve sends the outcome; without reasons, Reject is a plain button", async () => {
  const { user, onSubmit } = render();
  await user.click(screen.getByRole("button", { name: "Approve" }));
  expect(onSubmit).toHaveBeenCalledWith({ [OUTCOME]: "approve" });
  expect(screen.getByRole("button", { name: "Reject" })).toBeDefined();
  expect(screen.getByRole("button", { name: "Send back" })).toBeDefined();
});

test("Reject ▾ asks for a reason, then sends it with the comment", async () => {
  const { user, onSubmit } = render({ approval: { reasons: REASONS } });
  await user.type(screen.getByLabelText(/Comment/), "Title is disputed");
  await user.click(screen.getByRole("button", { name: "Reject ▾" }));
  const dialog = await screen.findByRole("radiogroup", { name: "Why reject it?" });
  await user.click(screen.getByRole("button", { name: "Reject" }));
  expect(await screen.findByText("Pick a reason")).toBeDefined();
  expect(onSubmit).not.toHaveBeenCalled();

  // still open: pick a reason and reject
  await user.click(within(dialog).getByRole("radio", { name: "Title not clear" }));
  await user.click(screen.getByRole("button", { name: "Reject" }));
  await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({ [OUTCOME]: "reject", [COMMENT]: "Title is disputed" }, { reason: "title" }));
});

test("a rejection with a reason but no comment is refused by the form, the comment focused", async () => {
  const { user, onSubmit } = render({ approval: { reasons: REASONS } });
  await user.click(screen.getByRole("button", { name: "Reject ▾" }));
  const dialog = await screen.findByRole("radiogroup", { name: "Why reject it?" });
  await user.click(within(dialog).getByRole("radio", { name: "Zoning doesn't allow it" }));
  await user.click(screen.getByRole("button", { name: "Reject" }));
  await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText(/Comment/)));
  // and it stays there: the closing reasons don't take focus back to their button (Mantine does so 10 ms later)
  await new Promise((done) => setTimeout(done, 50));
  expect(document.activeElement).toBe(screen.getByLabelText(/Comment/));
  expect(onSubmit).not.toHaveBeenCalled();
});

test("several send-back targets: Send back ▾ lists each, and the one picked is the outcome", async () => {
  const { user, onSubmit } = render({ schema: withTargets() });
  await user.type(screen.getByLabelText(/Comment/), "Wrong survey number");
  await user.click(screen.getByRole("button", { name: "Send back ▾" }));
  await user.click(await screen.findByRole("menuitem", { name: "Send back to Due diligence" }));
  await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({ [OUTCOME]: "send_back__qsr_dd", [COMMENT]: "Wrong survey number" }));
});

test("sending back without the required comment is refused by the form, nothing sent", async () => {
  const { user, onSubmit } = render({ schema: withTargets() });
  await user.click(screen.getByRole("button", { name: "Send back ▾" }));
  await user.click(await screen.findByRole("menuitem", { name: "Send back to Statutory licences" }));
  expect(onSubmit).not.toHaveBeenCalled();
});

test.each(["light", "dark"] as const)("axe passes with the reasons open (%s)", async (scheme) => {
  const onSubmit = vi.fn<ZmFormProps["onSubmit"]>(async () => undefined);
  const { container } = renderWithZm(<ZmForm schema={withTargets()} layout={[]} onSubmit={onSubmit} approval={{ reasons: REASONS }} />, { scheme });
  await userEvent.setup().click(screen.getByRole("button", { name: "Reject ▾" }));
  await screen.findByRole("radiogroup", { name: "Why reject it?" });
  await expectNoAxeViolations(container);
});

test("the comment's hint names a decision once, however many steps it can send back to", () => {
  renderWithZm(<ZmForm schema={withTargets()} layout={[]} onSubmit={vi.fn()} approval={{ reasons: REASONS }} />);
  expect(screen.getByText("Required to send back or reject")).toBeDefined();
});
