import { SegmentedControl, Stack, Text, Timeline } from "@mantine/core";
import { useState } from "react";
import { useFieldHistory } from "../../src/FieldHistory";
import { Failed, flowOf, Loading, startFieldText, WithCase, type CaseDetail } from "../../src/cases";
import type { BlockProps } from "../../src/registry";
import type { FieldSchema } from "@zm/forms";

type CaseEvent = CaseDetail["events"][number];
const ENDS = { stage_started: "started", stage_done: "done", stage_closed: "closed" } as const;

const BREACHES = { approve: "Auto-approved", reject: "Auto-rejected", send_back: "Auto-sent back" } as const;

const REPAIRS = { move: "Moved to", skip: "Skipped", reopen: "Reopened at" } as const;

/** how a connector's step ended (issue 245) */
const CONNECTOR = { done: "done", refused: "refused: sent back to a person", by_hand: "done by hand" } as const;

const CONTROLS = { withdrawn: "Withdrawn", held: "Put on hold", resumed: "Resumed" } as const;

/** "Changes" (S3-53): who changed which field and at which step, without values. */
function Changes({ code }: { code: string }) {
  const found = useFieldHistory(code, undefined);
  if (found.isPending) return <Loading />;
  if (found.isError) return <Failed message="Couldn't load the changes." onRetry={() => void found.refetch()} />;
  return (
    <Timeline role="list" aria-label="Changes" bulletSize={12} lineWidth={2}>
      {found.data.map((e, i) => (
        <Timeline.Item key={i} role="listitem" title={`${e.by_name ?? "The system"} changed ${e.label}${e.step_name ? ` at ${e.step_name}` : ""}`}>
          <Text size="sm" c="dimmed">
            <time dateTime={e.at}>{new Date(e.at).toLocaleString()}</time>
          </Text>
        </Timeline.Item>
      ))}
    </Timeline>
  );
}

/** case_activity v1 (S2-29, #94): the case's events from `GET /app/cases/{code}`, oldest first:
 * what, who and when; the API sends no values (a reassignment's names only to those who may see
 * the person field). */
export function CaseActivity({ ui, page }: BlockProps) {
  const flow = flowOf(ui, page.flow);
  const stageName = (key: string | null | undefined) => flow?.stages.find((s) => s.key === key)?.name ?? key;
  // a corrected field's schema, from the case's sections (a step form's field isn't on the start form), so its values
  // read by type (S3-55)
  const fieldOf = (c: CaseDetail, key: string) => c.sections.flatMap((s) => s.fields).find((f) => f.key === key);
  const title = (e: CaseEvent, label: string, c: CaseDetail) => {
    if (e.kind === "created") return `${label} created`;
    if (e.kind === "submitted") return `${e.task_name ?? e.task} ${e.connector ? CONNECTOR[e.connector] : "submitted"}`;
    // S3-12: names only when the user may see the person field; else just that it moved
    if (e.kind === "reassigned") return `${e.task_name ?? e.task} reassigned${e.to_name ? ` ${e.from_name ? `from ${e.from_name} ` : ""}to ${e.to_name}` : ""}`;
    if (e.kind === "repaired") return `${REPAIRS[e.action ?? "move"]} ${stageName(e.stage)}${e.reason ? `: ${e.reason}` : ""}`;
    // S3-61: "Rent corrected from 120000 to 12000 by Asha: typo in LOI"; no values when the field is hidden from the user
    if (e.kind === "corrected") {
      const key = e.field ?? "";
      const f = fieldOf(c, key);
      const text = (v: unknown) => startFieldText(flow, key, v, f?.property as FieldSchema | null | undefined, f?.type);
      const values = e.old !== null && e.old !== undefined && e.new !== null && e.new !== undefined ? ` from ${text(e.old)} to ${text(e.new)}` : "";
      return `${e.label ?? key} corrected${values}${e.by_name ? ` by ${e.by_name}` : ""}${e.reason ? `: ${e.reason}` : ""}`;
    }
    if (e.kind === "sla_breach") {
      const what = e.task_name ?? e.task;
      return e.outcome && e.outcome !== "close_case" ? `${BREACHES[e.outcome]} after SLA: ${what}` : `Closed after SLA: ${what}`;
    }
    // issue 220: withdraw, hold and resume, with the reason when one was given
    if (e.kind === "withdrawn" || e.kind === "held" || e.kind === "resumed") return `${CONTROLS[e.kind]}${e.reason ? `: ${e.reason}` : ""}`;
    // issue 248: an escalation by hand (the step stays open) and a broadcast step
    if (e.kind === "escalated") return `${e.task_name ?? e.task} escalated to ${e.to_name ?? "the next level"}${e.by_name ? ` by ${e.by_name}` : ""}${e.reason ? `: ${e.reason}` : ""}`;
    if (e.kind === "broadcast") return `${e.label ?? "A step"} sent to ${stageName(e.stage)}${e.by_name ? ` by ${e.by_name}` : ""}`;
    // issue 247: a finished stage's cleanup, run as the case closes
    if (e.kind === "cleanup_started" || e.kind === "cleanup_done") return `Cleanup of ${stageName(e.stage)} ${e.kind === "cleanup_done" ? "done" : "started"}`;
    return `${stageName(e.stage)} ${ENDS[e.kind]}`;
  };
  const [view, setView] = useState<"All" | "Changes">("All");
  return (
    <WithCase ui={ui} page={page}>
      {(c, label) => (
        <Stack gap="md">
          <SegmentedControl aria-label="Activity filter" data={["All", "Changes"]} value={view} onChange={(v) => setView(v === "Changes" ? "Changes" : "All")} />
          {view === "Changes" ? (
            <Changes code={c.code} />
          ) : (
            <Timeline role="list" aria-label="Activity" bulletSize={12} lineWidth={2}>
              {c.events.map((e, i) => (
                <Timeline.Item key={i} role="listitem" title={title(e, label, c)}>
                  <Text size="sm" c="dimmed">
                    {e.by_name && `${e.by_name} · `}
                    <time dateTime={e.at}>{new Date(e.at).toLocaleString()}</time>
                  </Text>
                </Timeline.Item>
              ))}
            </Timeline>
          )}
        </Stack>
      )}
    </WithCase>
  );
}
