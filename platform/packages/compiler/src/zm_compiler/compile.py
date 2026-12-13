"""`workflow.json` → `Release` (#19, S1-08a), ported from the prototype's compiler
(`compile_main` :408, `compile_module` :352, `add_task` :379 in platform/prototype/matrix.py).

Pure and deterministic: no network, no clock, and the same document gives byte-identical output.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import replace

from zm_compiler.bpmn import CompileError, End, Proc, set_var
from zm_compiler.conditions import fields_read, juel
from zm_compiler.dmn import decision_key, dmn
from zm_compiler.forms import build_form
from zm_compiler.release import FormSpec, Group, Release
from zm_schema import WorkflowV1, flat_stage_models, group_id, role_group, validate
from zm_schema.approvals import manager_var, step_ids, up_var
from zm_schema.blocks import count_var
from zm_schema.groups import level_groups, region_group
from zm_schema.models import (
    PRIORITY_VALUES,
    Broadcast,
    Condition,
    Decision,
    DeptLevel,
    DueField,
    FieldApprover,
    FieldPerformer,
    Flow,
    ForEachBlock,
    InitiatorPerformer,
    IntegrationStep,
    LegacyRule,
    LevelPerformer,
    ManagerApprover,
    Outcome,
    Parallel,
    PeopleFromFieldPerformer,
    PriorityRule,
    RegionApprover,
    RejectTo,
    RelativeApprover,
    RolePerformer,
    RuleApprover,
    RuleStep,
    Sla,
    Stage,
    StageItem,
    StartCaseStep,
    SubflowUse,
    Task,
    TimeoutTo,
    WaitStep,
    Watch,
)
from zm_schema.rules import default_row
from zm_schema.rules import var as rule_var
from zm_schema.semantics import (
    BROADCAST_PREFIX,
    ESCALATE_MESSAGE,
    ESCALATE_NODE,
    ESCALATION_TASK,
    FIELD_KEY,
    GROUP_ID,
    Place,
    broadcast_message,
    duration_seconds,
    stage_fills,
    stage_items,
    stage_tasks,
    watch_end,
    watch_flag,
    watch_node,
    watch_start,
    watched_fields,
)

SLUG = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
IDENT = re.compile(r"\b[a-z][a-z0-9_]*\b")
CLOSED = End("Closed", error="CLOSED")
CLOSING = [("stage", "Closing (cleanup)")]
"""Issue 247: what the case shows while its finished stages' cleanup runs."""


def send_back_outcome(task_id: str) -> str:
    """The outcome of sending an approval back to one of several targets (#52)."""
    return f"send_back__{task_id}"


BREACH_COMMENTS = {
    "approve": "Auto-approved after SLA",
    "reject": "Auto-rejected after SLA",
    "send_back": "Auto-sent back after SLA",
}

APPROVAL_OUTCOMES = {
    "approve": "Approve",
    "send_back": "Send back",
    "reject": "Reject",
}


START_CASE_TOPIC = "zm-start-case"


def connector_topic(connector: str) -> str:
    """The external-task topic of a connector's steps (#245)."""
    return f"zm.{connector}"


def connector_error(connector: str) -> str:
    """The BPMN error the worker reports when the other side refuses the data."""
    return f"ZM_{connector}_FAILED"


ROOT = "execution.getProcessEngineServices().getRuntimeService()"
"""Reads and sets a variable of the case's main instance from a stage's (issue 249)."""


def child_done_message(step_id: str) -> str:
    """The message a worker correlates when the case a waiting step opened has ended (#223)."""
    return f"zm_child_done__{step_id}"


def withdraw_message(process_key: str) -> str:
    """The message that withdraws a case of the process (issue 220): one name per process key, as
    the engine wants a message start event's name unique and expression-free."""
    return f"zm_withdraw__{process_key}"


def event_message(event_key: str) -> str:
    """The message a wait for an event from outside catches (issue 244); the API correlates it
    by the case code, which every stage instance carries as its business key."""
    return f"zm_{event_key}"


def cleanup_process_key(main_key: str, stage_key: str) -> str:
    """The process of a stage's cleanup steps (issue 247)."""
    return f"{main_key}__{stage_key}__cleanup"


def process_key(client_slug: str, flow_key: str) -> str:
    return f"zm_{client_slug.replace('-', '_')}__{flow_key}"


def subflow_process_key(client_slug: str, subflow_key: str) -> str:
    """The process of a shared sub-flow (S3-54); `sub` is not a valid flow key, so no clash."""
    return f"{process_key(client_slug, 'sub')}__{subflow_key}"


def form_key(form_id: str) -> str:
    key = f"zm:{form_id}"
    if "${" in key:  # Operaton parses form keys as expressions (BpmnParse.java:2861-2869)
        raise CompileError(f"form key {key!r} must not contain an expression")
    return key


class _Compiler:
    def __init__(self, wf: WorkflowV1, client_slug: str) -> None:
        self.wf = wf
        self.slug = client_slug
        self.levels = {d.key: sorted(lv.n for lv in d.levels) for d in wf.org.departments}
        self.forms: dict[str, FormSpec] = {}
        self.routing: dict[str, list[str]] = {}
        every = [st for f in wf.flows for st in f.stages if isinstance(st, Stage)]
        every += [st for sub in wf.subflows.values() for st in sub.stages]
        self.results = any(
            st.run_if is not None
            or any(t.approval and t.approval.on_reject != "close_case" for t in _tasks(st))
            for st in every
        )
        """#216: stages set `<stage>_result`. Off when nothing reads or sets one, so such a
        draft compiles byte-identically to the compiler before it."""
        self.stage_key = ""
        """The stage being compiled, whose result an `end_stage` reject sets."""
        self.stage_dept = ""
        """Its department: a wait's follow-up task (issue 244) goes to it."""
        self.cleans = False
        """Issue 247: the flow being compiled has a stage with cleanup, so its closes and its
        withdraw first undo the finished stages. Off otherwise: byte-identical output."""
        self.for_each_fields = {
            item.for_each
            for st in every
            for item, _, _ in stage_items(st.tasks, "", Place(()))
            if isinstance(item, ForEachBlock)
        }
        """Issue 218: fields a for-each runs over; a form filling one sends `<field>_count`."""
        self.each_filled: dict[str, set[str]] = {}
        """Issue 218: of each task inside a for-each, the fields its block's tasks fill. Every
        item writes them to the one case, so the case's latest value may be another item's."""
        for st in every:
            for item, _, _ in stage_items(st.tasks, "", Place(())):
                if isinstance(item, ForEachBlock):
                    inside = [x for x, _, _ in stage_items(item.steps, "", Place(()))]
                    tasks = [x for x in inside if isinstance(x, Task)]
                    filled = {f for x in tasks for f in _filled(wf, x)}
                    for x in tasks:
                        self.each_filled.setdefault(x.id, set()).update(filled)

    def counts(self, form_id: str | None) -> list[str]:
        """The item counts a form's for-each fields send (issue 218)."""
        return [count_var(f) for f in self.form_fields(form_id) if f in self.for_each_fields]

    # ── helpers ──

    def groups_for(self, department: str, level: int, or_above: bool) -> list[str]:
        return level_groups(self.levels, department, level, or_above)

    def cond(self, rule: Condition) -> str:
        """A rule as JUEL (without `${}`), null-safe and escaped (#214)."""
        types = {k: f.type for k, f in self.wf.fields.items()}
        steps = {
            item.id
            for sub in self.wf.subflows.values()
            for st in sub.stages
            for item, _, _ in stage_items(st.tasks, "", Place(()))
            if isinstance(item, StartCaseStep)
        } | {
            item.id
            for flow in self.wf.flows
            for st in flow.stages
            if isinstance(st, Stage)
            for item, _, _ in stage_items(st.tasks, "", Place(()))
            if isinstance(item, StartCaseStep)
        }
        return juel(rule, types, self.levels, steps)

    def rule_fields(self, flow: Flow) -> list[str]:
        """Fields any rule or assignee of the flow reads: they must reach Operaton (D5)."""
        found: list[str] = []

        def add(key: str) -> None:
            if key in self.wf.fields and key not in found:
                found.append(key)

        calendar = self.wf.org.calendar
        if calendar is not None and calendar.region_field is not None:
            add(calendar.region_field)  # issue 257: the worker reads a case's region holidays
        for stage in flat_stage_models(self.wf, flow):
            for name in fields_read(stage.run_if) if stage.run_if is not None else []:
                add(name)  # #216: read at the main process's gateway
            for item, _, _ in stage_items(stage.tasks, "", Place(())):
                if isinstance(item, StartCaseStep):  # the worker reads the map's values
                    for name in item.start_case.map.values():
                        add(name)
                if isinstance(item, RuleStep):  # #228: the decision reads its inputs
                    for name in self.wf.rules[item.rule].inputs:
                        add(name)
                if isinstance(item, WaitStep) and item.wait.until is not None:  # issue 220
                    add(item.wait.until)
                if isinstance(item, ForEachBlock) and item.until is not None:  # issue 262
                    for name in fields_read(item.until):
                        add(name)
            for t in _tasks(stage):
                rules = [r.when for r in t.route] + ([t.skip_if] if t.skip_if is not None else [])
                if isinstance(t.priority, PriorityRule):  # read when the task is created (#250)
                    rules.append(t.priority.when)
                for rule in rules:
                    if isinstance(rule, LegacyRule):  # read as v1 did: any field key in the text
                        for name in IDENT.findall(rule.legacy):
                            add(name)
                    else:
                        for name in fields_read(rule):
                            add(name)
                if isinstance(t.performer, FieldPerformer):
                    add(t.performer.from_field)
                elif isinstance(t.performer, PeopleFromFieldPerformer):
                    add(t.performer.people_from_field)
                for sla in (t.sla, t.approval.sla if t.approval else None):
                    for key in _sla_fields(sla):  # a due date and a person to escalate to
                        add(key)
                for step in t.approval.chain if t.approval else []:  # #217
                    if step.when is not None:
                        for name in fields_read(step.when):
                            add(name)
                    if isinstance(step.approver, FieldApprover):
                        add(step.approver.from_field)
                    if isinstance(step.approver, RegionApprover):  # issue 256: in the group
                        add(step.approver.region_from)
            for item, _, _ in stage_items(stage.tasks, "", Place(())):
                for b in item.branches if isinstance(item, Decision) else []:  # #215
                    for name in fields_read(b.when):
                        add(name)
            for w in stage.watch:  # issue 249: a form's value reaches the stage's process
                for name in fields_read(w.when):
                    add(name)
        for w in flow.watch:
            for name in fields_read(w.when):
                add(name)
        return found

    def priority_args(self, t: Task) -> dict[str, object]:
        """`priority` for a user task (#250): a constant, or the one generated attribute
        expression, built only from a validated rule (never author text, #213)."""
        pr = t.priority
        if pr is None:
            return {}
        if isinstance(pr, PriorityRule):
            try:
                c = self.cond(pr.when)
            except CompileError as e:
                raise CompileError(f"priority of {t.id}: {e}") from e
            hi, lo = PRIORITY_VALUES[pr.then], PRIORITY_VALUES[pr.otherwise]
            return {"priority": f"${{({c}) ? {hi} : {lo}}}"}
        return {"priority": str(PRIORITY_VALUES[pr])}

    def form_fields(self, form_id: str | None) -> list[str]:
        if form_id is None:
            return []
        out: list[str] = []
        for s in self.wf.forms[form_id].sections:
            for row in s.rows:
                out += [c.field for c in row if c.field not in out]
        return out

    def sla_args(
        self, sla: Sla | None, tid: str, next_group: str | None, groups: list[str]
    ) -> dict[str, object]:
        """`due` and `timeouts` for a user task (#219). Every expression is built from ids that
        passed validation, never from author text (#213): groups and field keys are re-checked.
        `groups`: the task's own candidate groups, which a `reassign` removes."""
        if sla is None:
            return {}
        due = (
            f"${{{sla.due.field}}}"
            if isinstance(sla.due, DueField)
            else sla_timer(sla, sla.due)
            if sla.due
            else None
        )
        timeouts: list[tuple[str, str, str]] = []

        def target(to: object) -> tuple[str, str]:
            """('user' | 'group', the id or variable name) an escalation hands the task to."""
            if to == "initiator" or isinstance(to, FieldPerformer):
                var = "initiator" if to == "initiator" else to.from_field
                if not FIELD_KEY.fullmatch(var) and var != "initiator":
                    raise CompileError(f"escalation target {var!r} of {tid} is not a field key")
                return "user", var
            if to == "next_level":
                group = next_group
            elif isinstance(to, DeptLevel):
                group = group_id(to.department, to.level)
            else:
                group = role_group(to.role)  # type: ignore[attr-defined]
            if group is None or not GROUP_ID.fullmatch(group):
                raise CompileError(f"escalation group {group!r} of {tid} is not allowed")
            return "group", group

        # issue 256: the worker adds the holder's manager; nothing for the engine to time
        escalate = [e for e in sla.escalate if e.to != "holders_manager"]
        targets = [target(e.to) for e in escalate]
        for i, e in enumerate(escalate):
            eid, (kind, who) = f"{tid}_esc{i}", targets[i]
            if e.action == "reassign":
                # the task is the target's alone: no assignee, and none of the links it has by
                # then (its own groups, and what escalations before this one added) can claim it
                timeouts.append((eid, sla_timer(sla, e.after), "${task.setAssignee(null)}"))
                mine = duration_seconds(e.after)
                gone = [("group", g) for g in groups] + [
                    targets[j]
                    for j, other in enumerate(escalate)
                    if j != i and duration_seconds(other.after) <= mine
                ]
                links = [x for k, x in enumerate(gone) if x != (kind, who) and x not in gone[:k]]
                for k, (gk, g) in enumerate(links):
                    call = "deleteCandidateGroup" if gk == "group" else "deleteCandidateUser"
                    arg = f"'{g}'" if gk == "group" else g
                    drop = f"${{task.{call}({arg})}}"
                    timeouts.append((f"{eid}_del{k}", sla_timer(sla, e.after), drop))
                eid += "_add"
            if kind == "user":
                call = "setAssignee" if e.action == "reassign" else "addCandidateUser"
                timeouts.append((eid, sla_timer(sla, e.after), f"${{task.{call}({who})}}"))
            else:
                group = f"${{task.addCandidateGroup('{who}')}}"
                timeouts.append((eid, sla_timer(sla, e.after), group))
        out: dict[str, object] = {"timeouts": timeouts}
        if due:
            out["due"] = due
        return out

    # ── main process per flow (compile_main) ──

    def main(self, flow: Flow) -> Proc:
        key = process_key(self.slug, flow.key)
        starters: list[str] = []
        for p in flow.start.performers:
            if isinstance(p, LevelPerformer):
                starters += [
                    g
                    for g in self.groups_for(p.department, p.level, p.or_above)
                    if g not in starters
                ]
            elif isinstance(p, RolePerformer) and role_group(p.role) not in starters:
                starters.append(role_group(p.role))
        p = Proc(key, flow.name, starters=starters or None)
        self.cleans = any(isinstance(s, Stage) and s.cleanup for s in flow.stages)
        p.node(
            "start",
            "start",
            f"New {flow.case_label.lower()}",
            form=form_key("start"),
            initiator=True,
            listeners=[
                ("start", set_var("stage", "Created")),
                ("start", set_var("case_status", "open")),
            ],
        )
        last = self.wire(p, key, flow.stages)
        p.flow(
            last,
            End("Completed", sets=[("stage", "Completed"), ("case_status", "completed")]),
            hint="completed",
        )
        if flow.controls is not None and flow.controls.withdraw is not None:
            # issue 220: an interrupting event subprocess; it cancels every running stage
            withdrawn = [("stage", "Withdrawn"), ("case_status", "withdrawn")]
            # issue 247: the finished stages' cleanup first; the case shows closing meanwhile
            cleanup = {"sets": CLOSING + [("case_status", "closing")], "cleanup": withdrawn}
            p.node(
                "withdraw",
                "withdraw",
                "Withdrawn",
                message=withdraw_message(key),
                **(cleanup if self.cleans else {"sets": withdrawn}),
            )

        start_form = self.wf.forms.get(flow.start.form)
        self.forms[f"start:{flow.key}"] = build_form(self.wf, start_form)
        rule_fields = self.rule_fields(flow)
        self.routing[f"start:{flow.key}"] = (
            ["initiator", "initiator_groups"]
            + [f for f in self.form_fields(flow.start.form) if f in rule_fields]
            + self.counts(flow.start.form)
        )
        return p

    def wire(
        self, p: Proc, key: str, stages: Sequence[Stage | SubflowUse], *, in_sub: bool = False
    ) -> str:
        """The call activities of a flow's (or a sub-flow's) stages, joined by their `after`;
        returns the node where the process ends. A use calls the shared sub-flow's process, and
        catches the close of each of its stages. Inside a sub-flow a close is re-thrown as
        `CLOSED_<stage>` for the using flow to catch. A stage with `run_if` sits between an
        exclusive gateway, whose default flow skips it, and an XOR merge (#216)."""
        preds = {s.key: list(s.after) for s in stages}
        succs = {k: [s.key for s in stages if k in preds[s.key]] for k in preds}
        guarded = {s.key for s in stages if isinstance(s, Stage) and s.run_if is not None}

        def entry(k: str) -> str:
            return f"run_{k}" if k in guarded else f"call_{k}"

        def inn(k: str) -> str:
            return f"join_{k}" if len(preds[k]) > 1 else entry(k)

        def out(k: str) -> str:
            if len(succs[k]) > 1:
                return f"split_{k}"
            return f"ran_{k}" if k in guarded else f"call_{k}"

        roots = [k for k in preds if not preds[k]]
        sinks = [k for k in preds if not succs[k]]
        first = "start"
        if len(roots) > 1:
            first = p.node("split_start", "par")
            p.flow("start", first)
        for k in roots:
            p.flow(first, inn(k))
        for s in stages:
            k = s.key
            if len(preds[k]) > 1:
                p.node(f"join_{k}", "par")
                p.flow(f"join_{k}", entry(k))
            if k in guarded:
                assert isinstance(s, Stage) and s.run_if is not None
                p.node(f"run_{k}", "xor", f"Run {s.name}?")
            if isinstance(s, SubflowUse):
                sub = self.wf.subflows[s.use]
                p.node(
                    f"call_{k}",
                    "call",
                    sub.name,
                    called=subflow_process_key(self.slug, s.use),
                    async_before=True,  # #261: as a stage start below
                )
                for inner in sub.stages:
                    p.node(
                        f"closed_{inner.key}",
                        "boundary",
                        "Closed",
                        host=f"call_{k}",
                        error=f"CLOSED_{inner.key}",
                    )
                    self.close(p, f"closed_{inner.key}", inner)
            else:
                p.node(
                    f"call_{k}",
                    "call",
                    s.name,
                    called=f"{key}__{k}",
                    # #261: the step that finished the last stage commits before this one starts,
                    # so a failure here is a retried job (then an incident), never the user's
                    # rollback
                    async_before=True,
                    listeners=[
                        ("start", set_var("stage", s.name)),
                        ("start", set_var(f"m_{k}", "in progress")),
                        ("end", set_var(f"m_{k}", "done")),
                    ],
                )
                p.node(f"closed_{k}", "boundary", "Closed", host=f"call_{k}", error="CLOSED")
                self.close(p, f"closed_{k}", s, rethrow=in_sub)
                if s.cleanup:
                    self.cleanup_handler(p, key, s)
            if k in guarded:
                assert isinstance(s, Stage) and s.run_if is not None
                p.flow(f"run_{k}", f"call_{k}", f"${{{self.cond(s.run_if)}}}", hint=f"run_{k}")
                skipped = [set_var(f"m_{k}", "skipped"), set_var(f"{k}_result", "skipped")]
                p.node(f"skip_{k}", "xor", "Skipped", listeners=[("start", x) for x in skipped])
                p.flow(f"run_{k}", f"skip_{k}", name="Skip", default=True)
                p.node(f"ran_{k}", "xor")
                p.flow(f"call_{k}", f"ran_{k}")
                p.flow(f"skip_{k}", f"ran_{k}")
            if len(succs[k]) > 1:
                p.node(f"split_{k}", "par")
                p.flow(f"ran_{k}" if k in guarded else f"call_{k}", f"split_{k}")
            for nxt in succs[k]:
                p.flow(out(k), inn(nxt))
        last = out(sinks[0])
        if len(sinks) > 1:
            last = p.node("join_end", "par")
            for s in sinks:
                p.flow(out(s), last)
        return last

    def close(self, p: Proc, boundary: str, stage: Stage, *, rethrow: bool = False) -> None:
        """A close caught at `boundary` ends the case. In a flow with cleanup (issue 247) it is
        thrown on as `CLOSING_<stage>` to an interrupting event subprocess, which cancels every
        running stage (so no second close can end the case mid-cleanup), then throws
        compensation: each finished stage's cleanup, and waits for them. Thrown there, the
        compensation reaches the process scope, as the withdraw's does."""
        if not self.cleans or rethrow:
            p.flow(boundary, self.closed(stage, rethrow=rethrow))
            return
        k = stage.key
        sets = CLOSING + [("case_status", f"closing:{k}")]
        p.flow(boundary, End(f"Close in {stage.name}", error=f"CLOSING_{k}", sets=sets))
        outer, p.scope = p.scope, p.node(f"close-{k}", "watch", f"Close in {stage.name}")
        p.node(f"close-{k}-start", "start", "Closed", error=f"CLOSING_{k}")
        p.node(f"close-{k}-cleanup", "compensate", "Clean up")  # a stage key has no "-"
        p.flow(f"close-{k}-start", f"close-{k}-cleanup")
        p.flow(
            f"close-{k}-cleanup", replace(self.closed(stage), terminate=False), hint=f"close-{k}"
        )
        p.scope = outer

    def cleanup_handler(self, p: Proc, key: str, stage: Stage) -> None:
        """Issue 247: the stage's call activity gets a compensation boundary, whose handler calls
        the stage's cleanup process. The engine starts a compensation handler in the closing
        step's transaction, ignoring asyncBefore: the cleanup process's start is async instead."""
        k = stage.key
        handler = p.node(
            f"cleanup-{k}",
            "call",
            f"Clean up {stage.name}",
            called=cleanup_process_key(key, k),
            for_compensation=True,
        )
        p.node(f"undo-{k}", "boundary", "Clean up", host=f"call_{k}", handler=handler)

    def cleanup(self, flow: Flow, stage: Stage) -> Proc:
        """A stage's cleanup steps, in order, as a process of their own (issue 247)."""
        key = cleanup_process_key(process_key(self.slug, flow.key), stage.key)
        p = Proc(key, f"Clean up {stage.name}", startable=False)
        self.stage_key = stage.key
        skips = {t.id for t in stage.cleanup if t.skip_if is not None}
        # a job of its own (issue 261): a failing start is retried, then an incident, never a
        # rollback of the reject or withdraw that closed the case
        p.node("start", "start", "Start", async_before=True)
        p.flow("start", self.entry(stage.cleanup[0]))
        p.node("done", "end", "Done")
        self.seq(p, stage.cleanup, "done", self.rule_fields(flow), skips)
        return p

    @staticmethod
    def closed(stage: Stage, *, rethrow: bool = False) -> End:
        """Where a close in `stage` ends: the case (flow), or its code thrown on (sub-flow)."""
        if rethrow:
            return End(f"Closed in {stage.name}", error=f"CLOSED_{stage.key}")
        return End(
            f"Closed in {stage.name}",
            terminate=True,
            sets=[("stage", f"Closed in {stage.name}"), ("case_status", f"closed:{stage.key}")],
        )

    def subflow(self, sub_key: str) -> Proc:
        """A shared sub-flow: `main` without the start form and `case_status` (S3-54)."""
        sub = self.wf.subflows[sub_key]
        key = subflow_process_key(self.slug, sub_key)
        p = Proc(key, sub.name, startable=False)
        p.node("start", "start", "Start")
        last = self.wire(p, key, sub.stages, in_sub=True)
        p.flow(last, End("Done"), hint="done")
        return p

    # ── one process per stage (compile_module + add_task) ──

    def stage(self, flow: Flow | str, stage: Stage) -> Proc:
        """A stage's process; `flow` is its flow, or the key of the sub-flow that holds it."""
        if isinstance(flow, Flow):
            key = f"{process_key(self.slug, flow.key)}__{stage.key}"
            rule_fields = self.rule_fields(flow)
        else:
            key = f"{subflow_process_key(self.slug, flow)}__{stage.key}"
            users = [f for f in self.wf.flows if any(_uses(e, flow) for e in f.stages)]
            rule_fields = list(dict.fromkeys(x for f in users for x in self.rule_fields(f)))
        p = Proc(key, stage.name, startable=False)
        self.stage_key, self.stage_dept = stage.key, stage.department
        skips = {t.id for t in _tasks(stage) if t.skip_if is not None}
        p.node("start", "start", "Start")
        p.flow("start", self.entry(stage.tasks[0]))
        done = [("start", set_var(f"{stage.key}_result", "completed"))] if self.results else []
        p.node("done", "end", "Done", **({"listeners": done} if done else {}))
        self.seq(p, stage.tasks, "done", rule_fields, skips)
        for w in self.watches(flow, stage):
            self.watch(p, w, rule_fields, skips)
        if self.escalates(flow):  # issue 248: only a flow that opts in, so others stay identical
            self.escalation(p)
        if isinstance(flow, Flow):
            for b in flow.broadcasts:
                if stage.key in b.stages:
                    self.broadcast(p, flow, b, stage, rule_fields, skips)
        return p

    def escalates(self, flow: Flow | str) -> bool:
        """Issue 248: the flow (or a flow using the sub-flow) lets steps be escalated by hand."""
        if isinstance(flow, Flow):
            return flow.escalate_to is not None
        return any(
            f.escalate_to is not None and any(_uses(e, flow) for e in f.stages)
            for f in self.wf.flows
        )

    def escalation(self, p: Proc) -> None:
        """Issue 248: a non-interrupting message event subprocess (`zm_escalate`) that opens an
        "Escalation" task beside the stage's own steps, which carry on. The API correlates the
        message to the stage's instance with the target's candidate groups (`zm_esc_groups`), the
        task's name (`zm_esc_name`), the reason (`zm_esc_reason`, the task's description) and the
        escalation's id (`zm_esc_id`, kept on the task); the correlation creates the task in the
        same transaction, so a later escalation's values can't reach it. Each value is the API's
        data, read as a variable: never an expression built from it."""
        p.node(ESCALATE_NODE, "watch", "Escalation")
        outer, p.scope = p.scope, ESCALATE_NODE
        start = p.node(f"{ESCALATE_NODE}__start", "start", "Escalated", message=ESCALATE_MESSAGE)
        p.node(
            ESCALATION_TASK,
            "task",
            "Escalation",
            form=form_key(ESCALATION_TASK),
            groups="${zm_esc_groups}",
            task_listeners=[
                ("create", "${task.setName(zm_esc_name)}"),
                ("create", "${task.setDescription(zm_esc_reason)}"),
                ("create", "${task.setVariableLocal('zm_escalation', zm_esc_id)}"),
            ],
        )
        p.flow(start, ESCALATION_TASK)
        p.flow(ESCALATION_TASK, End("Answered"), hint=ESCALATE_NODE)
        p.scope = outer
        self.forms[ESCALATION_TASK] = build_form(
            self.wf, None, outcome_var=None, outcomes=[], show=[]
        )
        self.routing[ESCALATION_TASK] = []

    def broadcast(
        self,
        p: Proc,
        flow: Flow,
        b: Broadcast,
        stage: Stage,
        rule_fields: list[str],
        skips: set[str],
    ) -> None:
        """Issue 248: a non-interrupting message event subprocess that opens the broadcast's step
        beside the stage's own; the stage waits for it too. One message per stage
        (`broadcast_message`): the API sends it to every waiting instance (no filter) or to each
        selected case by its business key."""
        sid = f"{BROADCAST_PREFIX}{b.key}"
        p.node(sid, "watch", b.label)
        outer, p.scope = p.scope, sid
        start = p.node(
            f"{sid}__start", "start", b.label, message=broadcast_message(flow.key, b.key, stage.key)
        )
        end = p.node(f"{sid}__end", "end", "Done")
        p.flow(start, self.entry(b.step))
        self.task(p, b.step, end, rule_fields, skips)
        p.scope = outer

    def watches(self, flow: Flow | str, stage: Stage) -> list[Watch]:
        """The stage's own watches, then the flow's that read a field the stage's forms fill."""
        if not isinstance(flow, Flow):  # shortcut: a flow's watch skips sub-flow stages
            return list(stage.watch)
        fills = stage_fills(self.wf, stage)
        return [*stage.watch, *(w for w in flow.watch if watched_fields(w) & fills)]

    def watch(self, p: Proc, w: Watch, rule_fields: list[str], skips: set[str]) -> None:
        """A non-interrupting conditional event subprocess (issue 249): it starts when a write of
        a field it reads leaves `when` holding (or `when` holds as the stage starts). Once per
        case unless `repeat`: it sets its flag first, and the rule reads the flag. The flag is
        the case's main instance's: a stage's own would reach the main one only when the stage
        ends, so a flow's watch in two stages at once would fire in each."""
        sid, flag = watch_node(w.key), watch_flag(w.key)
        cond = self.cond(w.when)
        on_case = f"{ROOT}.getVariable(execution.getRootProcessInstanceId(), '{flag}')"
        if not w.repeat:
            cond = f"({cond}) && {on_case} != 'true'"
        set_flag = (
            f"${{{ROOT}.setVariable(execution.getRootProcessInstanceId(), '{flag}', 'true')}}"
        )
        read = fields_read(w.when)
        p.node(
            sid,
            "watch",
            f"Watch {w.key}",
            listeners=[] if w.repeat else [("start", set_flag)],
        )
        outer, p.scope = p.scope, sid
        start = p.node(
            watch_start(w.key),
            "start",
            "Value changed",
            condition=f"${{{cond}}}",
            # the engine takes one name: a rule over several fields runs on every write
            variable=read[0] if len(read) == 1 else None,
        )
        end = p.node(watch_end(w.key), "end", "Done")
        step = w.then.add_step
        if step is None:  # notify: the worker reads the start event from history
            p.flow(start, end)
        else:
            p.flow(start, self.entry(step))
            self.task(p, step, end, rule_fields, skips)
        p.scope = outer

    @staticmethod
    def entry(
        item: StageItem,
    ) -> str:
        """Where the flow enters a step or block (#215)."""
        if isinstance(item, Parallel | Decision | ForEachBlock):
            return item.key
        if isinstance(item, StartCaseStep | WaitStep | RuleStep | IntegrationStep):
            return item.id
        return f"{item.id}_skip" if item.skip_if is not None else item.id

    def seq(
        self,
        p: Proc,
        items: Sequence[StageItem],
        nxt: str,
        rule_fields: list[str],
        skips: set[str],
    ) -> str:
        """A sequence of steps and blocks that goes on to `nxt` (flows into it come first, for a
        stable output); returns where it is entered."""
        for i, item in enumerate(items):
            after = self.entry(items[i + 1]) if i + 1 < len(items) else nxt
            if isinstance(item, Parallel):
                self.parallel(p, item, after, rule_fields, skips)
            elif isinstance(item, Decision):
                self.decision(p, item, after, rule_fields, skips)
            elif isinstance(item, StartCaseStep):
                self.start_case(p, item, after)
            elif isinstance(item, ForEachBlock):
                self.for_each(p, item, after, rule_fields, skips)
            elif isinstance(item, WaitStep):
                self.wait(p, item, after, skips)
            elif isinstance(item, RuleStep):
                self.rule_step(p, item, after)
            elif isinstance(item, IntegrationStep):
                self.integration(p, item, after, rule_fields, skips)
            else:
                self.task(p, item, after, rule_fields, skips)
        return self.entry(items[0]) if items else nxt

    def parallel(
        self, p: Proc, b: Parallel, nxt: str, rule_fields: list[str], skips: set[str]
    ) -> None:
        """Lanes at once (#215). An XOR merge first: a parallel gateway with two incoming flows (a
        skip rule, or two buttons to the next step) is a join, and would wait forever for both;
        each lane ends in an XOR merge too, so it brings the join one token, however it ran."""
        k = b.key
        p.node(k, "xor")
        p.node(f"{k}__split", "par")
        p.node(f"{k}__join", "par")
        p.flow(k, f"{k}__split")
        for li, lane in enumerate(b.lanes):
            end = p.node(f"{k}__lane{li}", "xor")
            p.flow(f"{k}__split", self.entry(lane[0]))
            self.seq(p, lane, end, rule_fields, skips)
            p.flow(end, f"{k}__join")
        p.flow(f"{k}__join", nxt)

    def decision(
        self, p: Proc, b: Decision, nxt: str, rule_fields: list[str], skips: set[str]
    ) -> None:
        """`first`: an exclusive gateway, the first branch that holds in order, else its default
        flow, `otherwise`. `all`: a parallel split into one lane per branch, each behind its own
        rule (and `otherwise` behind none of them holding), joined; no inclusive gateway, whose
        join can wait on tokens elsewhere in the process (#215)."""
        k = b.key
        conds = [self.cond(br.when) for br in b.branches]
        if b.mode == "first":
            p.node(k, "xor", b.name)
            for bi, (br, c) in enumerate(zip(b.branches, conds, strict=True)):
                p.flow(k, self.entry(br.steps[0]), f"${{{c}}}", br.label, hint=f"{k}_b{bi}")
                self.seq(p, br.steps, nxt, rule_fields, skips)
            p.flow(
                k,
                self.entry(b.otherwise[0]) if b.otherwise else nxt,
                name="Otherwise",
                default=True,
            )
            self.seq(p, b.otherwise, nxt, rule_fields, skips)
            return
        p.node(k, "xor", b.name)  # a merge, as before a parallel block
        p.node(f"{k}__split", "par")
        p.node(f"{k}__join", "par")
        p.flow(k, f"{k}__split")
        lanes = [(br.label, c, br.steps) for br, c in zip(b.branches, conds, strict=True)]
        if b.otherwise:
            lanes.append(("Otherwise", " && ".join(f"!({c})" for c in conds), b.otherwise))
        for li, (label, c, steps) in enumerate(lanes):
            gw = p.node(f"{k}__b{li}", "xor", f"{label}?")
            end = p.node(f"{k}__b{li}_end", "xor")
            p.flow(f"{k}__split", gw)
            p.flow(gw, self.entry(steps[0]), f"${{{c}}}", label)
            self.seq(p, steps, end, rule_fields, skips)
            p.flow(gw, end, name="Not needed", default=True)
            p.flow(end, f"{k}__join")
        p.flow(f"{k}__join", nxt)

    def for_each(
        self, p: Proc, b: ForEachBlock, nxt: str, rule_fields: list[str], skips: set[str]
    ) -> None:
        """Issue 218: an embedded sub-process, parallel multi-instance, one instance per item. The
        cardinality is `<field>_count`, which the API sends with the form that fills the field
        (a collection would have to be a `java.util.Collection`,
        MultiInstanceActivityBehavior.java:110-131 at v2.2.2); null (never filled) runs none.
        Each instance has its `loopCounter`, by which the API names the item on its tasks.
        Issue 262: `sequential` runs one instance at a time; `until` is the completion condition,
        checked as each instance ends."""
        if not FIELD_KEY.fullmatch(b.for_each):
            raise CompileError(f"{b.for_each!r} of {b.key} is not a field key")
        n = count_var(b.for_each)
        label = self.wf.fields[b.for_each].label
        until = f"${{{self.cond(b.until)}}}" if b.until is not None else None
        seq = {"sequential": True} if b.order == "sequential" else {}
        p.node(b.key, "sub", f"For each: {label}", mi=(f"${{{n} == null ? 0 : {n}}}", until), **seq)
        outer, p.scope = p.scope, b.key
        # issue 262: what `until` reads of the block starts null on each item, so a field an
        # item leaves blank can't stop the loop with an earlier item's (or an earlier run's) value
        inside = [x for x, _, _ in stage_items(b.steps, "", Place(())) if isinstance(x, Task)]
        filled = {f for x in inside for f in _filled(self.wf, x)}
        reset = [f for f in fields_read(b.until) if f in filled] if b.until is not None else []
        listeners = [("start", f"${{execution.setVariable('{f}', null)}}") for f in reset]
        p.node(f"{b.key}__fe_start", "start", "Item", **({"listeners": listeners} if reset else {}))
        end = p.node(f"{b.key}__fe_end", "end", "Item done")
        p.flow(f"{b.key}__fe_start", self.entry(b.steps[0]))
        self.seq(p, b.steps, end, rule_fields, skips)
        p.scope = outer
        p.flow(b.key, nxt)

    def start_case(self, p: Proc, step: StartCaseStep, nxt: str) -> None:
        """A step the worker runs: it opens a case of another flow (#223), and with `wait` the
        stage then waits for the message the worker correlates when that case ends."""
        sid = step.id
        p.node(sid, "external", step.name, topic=START_CASE_TOPIC)
        self.routing[sid] = [f"{sid}_child", f"{sid}_result"]
        if not step.start_case.wait:
            p.flow(sid, nxt)
            return
        p.node(f"{sid}_wait", "message", step.name, message=child_done_message(sid))
        p.flow(sid, f"{sid}_wait")
        p.flow(f"{sid}_wait", nxt)

    def integration(
        self, p: Proc, step: IntegrationStep, nxt: str, rule_fields: list[str], skips: set[str]
    ) -> None:
        """A connector the worker runs (#245). With `on_error`, the worker's BPMN error (the other
        side refused the data) takes the case to that step of the stage; without, it is an incident,
        as a failure that is out of tries is."""
        sid, it = step.id, step.integration
        p.node(sid, "external", step.name, topic=connector_topic(it.connector))
        self.routing[sid] = [f for f in it.outputs.values() if f in rule_fields]
        p.flow(sid, nxt)
        if it.on_error is not None:
            error = connector_error(it.connector)
            p.node(f"{sid}__refused", "boundary", "Refused", host=sid, error=error)
            to = it.on_error.to
            p.flow(f"{sid}__refused", f"{to}_skip" if to in skips else to)

    def rule_step(self, p: Proc, step: RuleStep, nxt: str) -> None:
        """A business rule task (#228): the release's decision for the table, each output into
        `<rule>__<output>` for routing and approvers."""
        table = self.wf.rules[step.rule]
        outputs = [(rule_var(step.rule, o.key), o.key) for o in table.outputs]
        p.node(
            step.id,
            "rule",
            step.name,
            decision=decision_key(self.slug, step.rule),
            outputs=outputs,
            # #261: work after the user's step, so a decision that throws is a retried job (then
            # an incident on this step), never a rollback of the submit before it
            async_before=True,
        )
        p.flow(step.id, nxt)

    def wait(self, p: Proc, step: WaitStep, nxt: str, skips: set[str]) -> None:
        """A timer the stage waits on (issue 220): a date field's value (`timeDate`, an ISO date
        string) or a duration from reaching it. An empty date doesn't wait (`PT0S`, which the
        engine's due-date calendar reads as a duration): a null `timeDate` would fail the
        transaction and leave the case stuck. An event (issue 244) is a message catch, or with a
        timeout an event-based gateway: whichever comes first, the message or the timer."""
        if step.wait.event is not None:
            self.wait_event(p, step, nxt, skips)
            return
        if step.wait.until is not None:
            f = step.wait.until
            p.node(step.id, "timer", step.name, date=f"${{empty {f} ? 'PT0S' : {f}}}")
        else:
            p.node(step.id, "timer", step.name, duration=step.wait.after)
        p.flow(step.id, nxt)

    def wait_event(self, p: Proc, step: WaitStep, nxt: str, skips: set[str]) -> None:
        w, sid = step.wait, step.id
        assert w.event is not None
        message = event_message(w.event)
        if w.timeout is None:
            p.node(sid, "message", step.name, message=message)
            p.flow(sid, nxt)
            return
        label = next(e.label for e in self.wf.events if e.key == w.event)
        if w.on_timeout == "remind":
            self.wait_remind(p, step, label, message, nxt)
            return
        p.node(sid, "evgw", step.name)
        got = p.node(f"{sid}__event", "message", label, message=message)
        late = p.node(f"{sid}__timeout", "timer", "Timed out", duration=w.timeout)
        p.flow(sid, got)
        p.flow(sid, late)
        p.flow(got, nxt)
        on = w.on_timeout
        if on == "close_case":
            p.flow(late, CLOSED)
        else:
            assert isinstance(on, TimeoutTo)  # a step of the stage, as a route's `to`
            p.flow(late, f"{on.to}_skip" if on.to in skips else on.to)

    def wait_remind(self, p: Proc, step: WaitStep, label: str, message: str, nxt: str) -> None:
        """`on_timeout: remind`: an embedded sub-process whose message catch stays armed while a
        lane beside it gives the stage's department a follow-up each timeout. The event ends
        the sub-process (a terminate end, which cancels an open follow-up too)."""
        sid, timeout = step.id, step.wait.timeout
        p.node(sid, "sub", step.name)
        outer, p.scope = p.scope, sid
        p.node(f"{sid}__start", "start", "Wait")
        p.node(f"{sid}__split", "par")
        got = p.node(f"{sid}__event", "message", label, message=message)
        late = p.node(f"{sid}__timeout", "timer", "Timed out", duration=timeout)
        rid = f"{sid}__remind"
        groups = ",".join(self.groups_for(self.stage_dept, 1, True))
        p.node(rid, "task", f"Follow up: {step.name}", form=form_key(rid), groups=groups)
        self.forms[rid] = build_form(self.wf, None, outcome_var=None, outcomes=[], show=[])
        self.routing[rid] = []
        p.flow(f"{sid}__start", f"{sid}__split")
        p.flow(f"{sid}__split", got)
        p.flow(f"{sid}__split", late)
        p.flow(got, End("Received", terminate=True))
        p.flow(late, rid)
        p.flow(rid, late)  # followed up: wait another timeout
        p.scope = outer
        p.flow(sid, nxt)

    def task(
        self,
        p: Proc,
        t: Task,
        nxt: str,
        rule_fields: list[str],
        skips: frozenset[str] | set[str] = frozenset(),
    ) -> None:
        tid = t.id
        approval_ids = self.approval_ids(t)
        after = self.approval_entry(t, approval_ids, 0) if approval_ids else nxt

        def target(to: str | None) -> str | End:
            if to is None:
                return after
            if to == "@end":
                return "done"
            if to == "@close":
                return CLOSED
            return f"{to}_skip" if to in skips else to  # a route still honours the skip rule

        if t.skip_if is not None:
            c = self.cond(t.skip_if)
            p.node(tid + "_skip", "xor", "Skip?")
            p.flow(tid + "_skip", tid, f"${{!({c})}}")
            p.flow(tid + "_skip", nxt, f"${{{c}}}", "Skip")
        perf = t.performer
        if isinstance(perf, InitiatorPerformer):
            who = {"assignee": "${initiator}"}
        elif isinstance(perf, FieldPerformer):
            who = {"assignee": f"${{{perf.from_field}}}"}
        elif isinstance(perf, PeopleFromFieldPerformer):
            if not FIELD_KEY.fullmatch(perf.people_from_field):
                raise CompileError(f"{perf.people_from_field!r} of {tid} is not a field key")
            who = {"users": f"${{{perf.people_from_field}}}"}
        elif isinstance(perf, RolePerformer):
            who = {"groups": role_group(perf.role)}
        else:
            who = {"groups": ",".join(self.groups_for(perf.department, perf.level, perf.or_above))}
        next_group = None
        if isinstance(perf, LevelPerformer):
            next_group = group_id(perf.department, perf.level + 1)
        p.node(
            tid,
            "task",
            t.name,
            form=form_key(tid),
            **who,
            **self.sla_args(
                t.sla,
                tid,
                next_group,
                [g for g in str(who.get("groups", "")).split(",") if g],
            ),
            **self.priority_args(t),
        )
        if t.sla is not None and t.sla.on_breach is not None:  # close_case, checked by the schema
            p.node(
                f"{tid}_breach",
                "boundary",
                "SLA breached",
                host=tid,
                timer=sla_timer(t.sla, t.sla.on_breach.after),
            )
            p.flow(f"{tid}_breach", CLOSED)

        outcome_var = f"{tid}_outcome" if t.outcomes else None
        form = self.wf.forms.get(t.form) if t.form else None
        self.forms[tid] = build_form(
            self.wf, form, outcome_var=outcome_var, outcomes=list(t.outcomes), show=list(t.show)
        )
        routing = [f for f in self.form_fields(t.form) if f in rule_fields] + self.counts(t.form)
        if t.outcomes:
            routing += [f"{tid}_outcome", f"{tid}_comment"]
        self.routing[tid] = routing

        outs, routes = t.outcomes, t.route
        if not outs and not routes:
            p.flow(tid, after)
        elif len(outs) == 1:
            # one button: no gateway (a single conditional flow is refused by the engine, #213);
            # the form still shows its label and sets `<task>_outcome`
            p.flow(tid, target(outs[0].to), name=outs[0].label, hint=f"{tid}_{outs[0].id}")
        else:
            self.branches(p, t, after, target)
        if approval_ids:
            self.approvals(p, t, approval_ids, nxt)

    def branches(
        self, p: Proc, t: Task, after: str, target: Callable[[str | None], str | End]
    ) -> None:
        tid, outs, routes = t.id, t.outcomes, t.route
        p.node(tid + "_gw", "xor")
        p.flow(tid, tid + "_gw")
        for o in outs:
            p.flow(
                tid + "_gw",
                target(o.to),
                f"${{{tid}_outcome == '{o.id}'}}",
                o.label,
                hint=f"{tid}_{o.id}",
            )
        if routes and not outs:
            conds = [self.cond(r.when) for r in routes]
            for i, (r, c) in enumerate(zip(routes, conds, strict=True)):
                p.flow(tid + "_gw", target(r.to), f"${{{c}}}", r.label, hint=f"{tid}_r{i}")
            p.flow(tid + "_gw", after, name="Otherwise", default=True)

    @staticmethod
    def approval_ids(t: Task) -> list[str]:
        chain = t.approval.chain if t.approval else []
        return step_ids(t.id, [s.approver.model_dump() for s in chain])

    @staticmethod
    def approval_entry(t: Task, ids: list[str], i: int) -> str:
        """Where the flow enters approval step `i`: its `when` gateway, or the step itself."""
        assert t.approval is not None
        return f"{ids[i]}_when" if t.approval.chain[i].when is not None else ids[i]

    def approver(self, t: Task, a: object) -> tuple[str, dict[str, str]]:
        """An approval step's task name and its candidate groups or assignee (#217)."""
        if isinstance(a, RelativeApprover):
            up = "one level" if a.up == 1 else f"{a.up} levels"
            # the group is the case's own: the API sets it at start from the initiator's level
            return f"{t.name}: approval {up} above the initiator", {
                "groups": f"${{{up_var(a.up)}}}"
            }
        if isinstance(a, FieldApprover):
            label = self.wf.fields[a.from_field].label
            who = a.from_field if any(e in label for e in ("${", "#{")) else label
            return f"{t.name}: approval by {who}", {"assignee": f"${{{a.from_field}}}"}
        if isinstance(a, ManagerApprover):  # issue 256: the person the API looked up
            var = manager_var(a.manager_of, a.up)
            if not FIELD_KEY.fullmatch(var):
                raise CompileError(f"manager variable {var!r} of {t.id} is not allowed")
            who = (
                "the initiator"
                if a.manager_of == "initiator"
                else self.wf.fields[a.manager_of].label
            )
            if any(e in who for e in ("${", "#{")):
                who = a.manager_of
            boss = "manager" if a.up == 1 else "manager's manager"
            name = f"{t.name}: approval by the {boss} of {who}"
            if a.fallback is None:
                return name, {"users": f"${{{var}}}"}
            group = group_id(a.fallback.department, a.fallback.level)
            if not GROUP_ID.fullmatch(group):
                raise CompileError(f"fallback group {group!r} of {t.id} is not allowed")
            # no manager: the API set the variable to '', and the fallback level gets the step
            return name, {
                "task_listeners": [
                    (
                        "create",
                        f"${{{var} != '' ? task.addCandidateUser({var})"
                        f" : task.addCandidateGroup('{group}')}}",
                    )
                ]
            }
        if isinstance(a, RegionApprover):  # issue 256: the region's group, from the case
            if not FIELD_KEY.fullmatch(a.region_from):
                raise CompileError(f"region field {a.region_from!r} of {t.id} is not a field key")
            dept = next(d for d in self.wf.org.departments if d.key == a.department)
            group = region_group(a.department, a.level, f"${{{a.region_from}}}")
            return f"{t.name}: {dept.name} L{a.level} approval (by region)", {"groups": group}
        if isinstance(a, RuleApprover):  # #228: the group the table gave, set by its rule step
            table = self.wf.rules[a.rule]
            row = default_row(table)
            assert row is not None  # the validator's rule
            # unset (the step was skipped, or the case moved here past it) or null: the default
            got = f"execution.getVariable('{rule_var(a.rule, a.output)}')"
            groups = f"${{{got} != null ? {got} : '{row.then[a.output]}'}}"
            return f"{t.name}: approval by {table.name}", {"groups": groups}
        assert isinstance(a, DeptLevel)
        dept = next(d for d in self.wf.org.departments if d.key == a.department)
        return (
            f"{t.name}: {dept.name} L{a.level} approval",
            {"groups": group_id(a.department, a.level)},
        )

    def judged(self, t: Task) -> list[str]:
        """An approval step's read-only panel: what `t` was shown, then what `t` filled (its
        answers and documents), so the approver sees, and can open, what they approve. Inside a
        for-each (issue 218) it leaves out what the block fills: the panel reads the case's
        latest value, which may be another item's, so the approver sees the item's name (the
        task's label) and what was filled before the block, never another item's answers."""
        each = self.each_filled.get(t.id, set())
        return [f for f in dict.fromkeys([*t.show, *_filled(self.wf, t)]) if f not in each]

    def stage_tasks(self, t: Task) -> list[Task]:
        """Every task of the stage that holds `t` (send-back targets are among them)."""
        every = [st for sub in self.wf.subflows.values() for st in sub.stages]
        every += [st for flow in self.wf.flows for st in flow.stages if isinstance(st, Stage)]
        for stage in every:
            found = _tasks(stage)
            if any(x.id == t.id for x in found):
                return found
        return []

    def rejected(self, on_reject: str | RejectTo) -> str | End:
        """Where an approval's reject goes (#216): the case's close, the stage's end with the
        result `rejected` (a terminate end: lanes still open in the stage end too), or a task
        of the stage, straight, as a send-back."""
        if isinstance(on_reject, RejectTo):
            return on_reject.to
        if on_reject == "end_stage":
            return End("Rejected", terminate=True, sets=[(f"{self.stage_key}_result", "rejected")])
        return CLOSED

    def approvals(self, p: Proc, t: Task, ids: list[str], nxt: str) -> None:
        """One user task + gateway per approval chain entry after `t` (send back, reject)."""
        assert t.approval is not None
        chain = t.approval.chain
        # one target (default: the approved task) keeps the plain `send_back` outcome; several
        # are the approver's choice, one outcome each, `send_back__<task>` (#52, S3-D6)
        back = t.approval.send_back_to or t.id
        # a send-back goes straight to the task, past its skip rule: the approver asked for it
        # to be done again, so it must not be skipped (routes and outcomes use `target()`)
        backs = None if isinstance(back, str) else list(back)
        counted: dict[str, tuple[str, str]] = {}
        for i, (aid, step) in enumerate(zip(ids, chain, strict=True)):
            approve_to = self.approval_entry(t, ids, i + 1) if i + 1 < len(ids) else nxt
            if step.when is not None:  # a conditional step (#217): skipped when it doesn't hold
                c = self.cond(step.when)
                p.node(aid + "_when", "xor", "Needed?")
                p.flow(aid + "_when", aid, f"${{{c}}}")
                p.flow(aid + "_when", approve_to, f"${{!({c})}}", "Not needed")
            name, who = self.approver(t, step.approver)
            many: dict[str, object] = {}
            if step.mode != "one":  # issue 218: N of M, each a different person (the API's check)
                assert step.of is not None
                k = step.of if step.mode == "all" else step.k
                name += f" (all {step.of})" if step.mode == "all" else f" ({k} of {step.of})"
                ap, rj, out = f"{aid}_ap", f"{aid}_rj", f"{aid}_outcome"
                many = {
                    # checked on the instance that just ended
                    # (ParallelMultiInstanceActivityBehavior.java:101 at v2.2.2): enough
                    # approvals, or any other answer, ends the step, and the gateway reads that
                    # last answer
                    "mi": (str(step.of), f"${{{ap} >= {k} || {rj} >= 1}}"),
                    "task_listeners": [
                        (
                            "complete",
                            f"${{execution.setVariable('{ap}', {ap} + "
                            f"({out} == 'approve' ? 1 : 0))}}",
                        ),
                        (
                            "complete",
                            f"${{execution.setVariable('{rj}', {rj} + "
                            f"({out} == 'approve' ? 0 : 1))}}",
                        ),
                    ],
                }
                counted[aid] = (ap, rj)
            sla, next_group, own = t.approval.sla, None, []
            if isinstance(step.approver, DeptLevel):
                dept_level = step.approver
                next_group = group_id(dept_level.department, dept_level.level + 1)
                own = [group_id(dept_level.department, dept_level.level)]
            elif sla is not None:
                # a relative or by-field step has no fixed level above it: no `next_level`
                keep = [e for e in sla.escalate if e.to != "next_level"]
                sla = sla.model_copy(update={"escalate": keep})
            p.node(
                aid,
                "task",
                name,
                form=form_key(aid),
                **who,
                **self.sla_args(sla, aid, next_group, own),
                **many,
            )
            gw = aid + "_gw"
            p.node(gw, "xor")
            p.flow(aid, gw)
            breach = t.approval.sla.on_breach if t.approval.sla else None
            if breach is not None:
                assert t.approval.sla is not None  # it holds the breach
                timer = sla_timer(t.approval.sla, breach.after)
                p.node(f"{aid}_breach", "boundary", "SLA breached", host=aid, timer=timer)
                if breach.do == "close_case":
                    p.flow(f"{aid}_breach", CLOSED)
                else:
                    oid = breach.do
                    if oid == "send_back" and backs is not None:
                        oid = send_back_outcome(backs[0])  # one target, checked by the schema
                    p.flow(
                        f"{aid}_breach",
                        gw,
                        listeners=[
                            ("take", set_var(f"{aid}_outcome", oid)),
                            ("take", set_var(f"{aid}_comment", BREACH_COMMENTS[breach.do])),
                        ],
                    )
            p.flow(
                gw, approve_to, f"${{{aid}_outcome == 'approve'}}", "Approve", hint=f"{aid}_approve"
            )
            outcomes = [Outcome(id="approve", label=APPROVAL_OUTCOMES["approve"])]
            if backs is None:
                assert isinstance(back, str)
                p.flow(
                    gw,
                    back,
                    f"${{{aid}_outcome == 'send_back'}}",
                    "Send back",
                    hint=f"{aid}_send_back",
                )
                outcomes.append(
                    Outcome(
                        id="send_back", label=APPROVAL_OUTCOMES["send_back"], comment_required=True
                    )
                )
            else:
                names = {x.id: x.name for x in self.stage_tasks(t)}
                for target in backs:
                    oid = send_back_outcome(target)
                    label = f"Send back to {names.get(target, target)}"
                    p.flow(gw, target, f"${{{aid}_outcome == '{oid}'}}", label, hint=f"{aid}_{oid}")
                    outcomes.append(Outcome(id=oid, label=label, comment_required=True))
            if t.approval.allow_reject:
                p.flow(
                    gw,
                    self.rejected(t.approval.on_reject),
                    f"${{{aid}_outcome == 'reject'}}",
                    "Reject",
                    hint=f"{aid}_reject",
                )
                outcomes.append(
                    Outcome(id="reject", label=APPROVAL_OUTCOMES["reject"], comment_required=True)
                )
            self.forms[aid] = build_form(
                self.wf, None, outcome_var=f"{aid}_outcome", outcomes=outcomes, show=self.judged(t)
            )
            self.routing[aid] = [f"{aid}_outcome", f"{aid}_comment"]
        # an N-of-M step's counters start at 0 on each way in (a send-back's rework comes again)
        for f in p.flows:
            if f["tgt"] in counted:
                f["listeners"] += [
                    ("take", f"${{execution.setVariable('{v}', 0)}}") for v in counted[f["tgt"]]
                ]


DORMANT = "P3650D"
"""Issue 257: a working-day SLA timer's duration until the worker sets its real due date
(`zm_worker.working_days`): it never fires early, even with the worker down."""


def sla_timer(sla: Sla, duration: str) -> str:
    """An SLA duration as the engine times it: as written, or dormant for `count: working`."""
    return DORMANT if sla.count == "working" else duration


def _sla_fields(sla: Sla | None) -> list[str]:
    """Field keys an SLA reads: a due date, a person to escalate to."""
    if sla is None:
        return []
    keys = [sla.due.field] if isinstance(sla.due, DueField) else []
    return keys + [e.to.from_field for e in sla.escalate if isinstance(e.to, FieldPerformer)]


def _filled(wf: WorkflowV1, t: Task) -> list[str]:
    """The fields `t`'s own form asks for, in layout order: what an approver of `t` judges."""
    form = wf.forms.get(t.form) if t.form else None
    out: list[str] = []
    for section in form.sections if form else []:
        for row in section.rows:
            for cell in row:
                f = wf.fields[cell.field]
                if not f.hidden and f.type != "info" and cell.field not in out:
                    out.append(cell.field)
    return out


def _uses(entry: Stage | SubflowUse, subflow: str) -> bool:
    return isinstance(entry, SubflowUse) and entry.use == subflow


def _tasks(stage: Stage) -> list[Task]:
    return [t for t, _, _ in stage_tasks(stage, "")]


def compile(wf: WorkflowV1, client_slug: str, *, rules: bool = True) -> Release:  # noqa: A001
    """Compile a validated document for one client into a release. `rules=False` accepts
    `legacy` rules (`zm_schema.validate`): only for releases already live (the deploy gate)."""
    if not SLUG.fullmatch(client_slug):
        raise CompileError(f"client slug {client_slug!r} must match {SLUG.pattern}")
    errors = validate(wf.model_dump(mode="json", by_alias=True, exclude_unset=True), rules=rules)
    if errors:
        raise CompileError("invalid workflow: " + "; ".join(str(e) for e in errors))
    c = _Compiler(wf, client_slug)
    bpmn: dict[str, bytes] = {}
    keys: dict[str, str] = {}
    subflow_keys: dict[str, str] = {}

    def add(proc: Proc) -> None:
        name = f"{proc.pid}.bpmn"
        if name in bpmn:  # two processes with one key: the second would silently replace the first
            raise CompileError(f"two processes would have the key {proc.pid!r}")
        bpmn[name] = proc.xml().encode()

    for flow in wf.flows:
        main = c.main(flow)
        keys[flow.key] = main.pid
        add(main)
        for stage in flow.stages:
            if isinstance(stage, Stage):
                proc = c.stage(flow, stage)
                add(proc)
                if stage.cleanup:
                    add(c.cleanup(flow, stage))
    read = {f for fl in wf.flows for f in c.rule_fields(fl)}
    for ev in wf.events:  # issue 244: a delivery's routing values, as a form's (D5)
        c.routing[f"event:{ev.key}"] = [s.field for s in ev.sets if s.field in read]
    used = {u.use for f in wf.flows for u in f.stages if isinstance(u, SubflowUse)}
    for sub_key, sub in wf.subflows.items():
        if sub_key not in used:
            continue
        subflow_keys[sub_key] = subflow_process_key(client_slug, sub_key)
        sproc = c.subflow(sub_key)
        add(sproc)
        for stage in sub.stages:
            proc = c.stage(sub_key, stage)
            add(proc)
    types = dict(wf.fields)
    for key, table in wf.rules.items():  # #228: one decision each, in the same deployment
        name = decision_key(client_slug, key)
        bpmn[f"{name}.dmn"] = dmn(name, table, types)
    groups = [
        Group(group_id(d.key, lv.n), f"{d.name} L{lv.n} · {lv.name}")
        for d in wf.org.departments
        for lv in sorted(d.levels, key=lambda lv: lv.n)
    ]
    groups += [Group(role_group(r.key), r.name) for r in wf.org.roles]
    groups += [  # issue 256: only when the client set regions
        Group(region_group(d.key, lv.n, rg.key), f"{d.name} L{lv.n} · {lv.name} · {rg.name}")
        for d in wf.org.departments
        for lv in sorted(d.levels, key=lambda lv: lv.n)
        for rg in wf.org.regions
    ]
    return Release(
        bpmn=bpmn,
        forms=c.forms,
        ui=wf.apps.model_dump(mode="json", by_alias=True),
        groups=groups,
        routing_vars=c.routing,
        process_keys=keys,
        subflow_keys=subflow_keys,
    )
