"""Approvals (#52, S2-11): reject reasons, a choice of where to send back, and chain progress.

An approval is a chain of steps the compiler adds after a task (`zm_compiler.compile.approvals`):
step `<task>__appr_<dept>_L<n>` (a repeat gets `_<i>`), each with outcome `approve`, `reject`
(if allowed) and `send_back`, or, when the approval lists several targets, `send_back__<task>`
for each (S3-D6). A decision is its submission (S3-D5): outcome, comment and, for a rejection
with reasons, `app.submissions.reason`.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from zm_api.errors import FieldError, FormInvalid
from zm_schema import approvals as policy
from zm_schema import flat_stages
from zm_schema.blocks import stage_steps, tasks_in

SEND_BACK = "send_back"
SEND_BACK_TO = "send_back__"
LABELS = {"approve": "Approve", "send_back": "Send back", "reject": "Reject"}


def _tasks(workflow: Mapping[str, Any]) -> Iterable[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """Each task with the tasks of its stage."""
    for flow in workflow.get("flows", []):
        for stage in flat_stages(workflow, flow):
            found = list(tasks_in(stage_steps(stage)))
            for t in found:
                yield t, found


def step_ids(task: Mapping[str, Any]) -> list[str]:
    """The approval steps of `task`, in chain order, named as the compiler names them."""
    return policy.step_ids(task["id"], (task.get("approval") or {}).get("chain", []))


@dataclass(frozen=True)
class Step:
    """An approval step: the task it approves, its stage's tasks, and the chain's step ids."""

    task: dict[str, Any]
    stage_tasks: list[dict[str, Any]]
    ids: list[str]
    rules: dict[str, str] = field(default_factory=dict)
    """Each rule table's name by key (#228), for a rule approver's name."""

    @property
    def approval(self) -> dict[str, Any]:
        return self.task["approval"]

    @property
    def reasons(self) -> list[dict[str, str]]:
        return list(self.approval.get("reject_reasons") or [])

    def targets(self) -> list[dict[str, str]]:
        """Where Send back can go, with each task's name."""
        back = self.approval.get("send_back_to") or self.task["id"]
        names = {t["id"]: t["name"] for t in self.stage_tasks}
        return [
            {"task_id": b, "name": names.get(b, b)}
            for b in ([back] if isinstance(back, str) else back)
        ]


def step_of(workflow: Mapping[str, Any], task_def_key: str) -> Step | None:
    """The approval `task_def_key` is a step of; None for any other task."""
    base, sep, _ = task_def_key.partition("__appr_")
    if not sep:
        return None
    for t, stage_tasks in _tasks(workflow):
        if t["id"] == base and t.get("approval"):
            ids = step_ids(t)
            rules = {k: r["name"] for k, r in (workflow.get("rules") or {}).items()}
            return Step(t, stage_tasks, ids, rules) if task_def_key in ids else None
    return None


def check_reason(step: Step | None, outcome: str | None, reason: str | None) -> None:
    """A rejection with reasons needs one of them; nothing else takes a reason (422)."""
    if reason is not None and (step is None or outcome != "reject"):
        raise FormInvalid([FieldError(path="/reason", message="Only a rejection takes a reason")])
    if step is None or outcome != "reject" or not step.reasons:
        return
    if reason is None:
        raise FormInvalid([FieldError(path="/reason", message="Pick a reason")])
    if reason not in {r["id"] for r in step.reasons}:
        raise FormInvalid(
            [FieldError(path="/reason", message="Not one of this approval's reasons")]
        )


Status = Literal["approved", "pending", "sent_back", "rejected", "skipped"]


@dataclass(frozen=True)
class Link:
    name: str
    """Who approves, in words: "Legal L2", "One level above the initiator", a field's label."""
    department: str | None
    department_name: str | None
    level: int | None
    status: Status
    by: UUID | None = None
    by_name: str | None = None
    at: datetime | None = None


def status_of(outcome: str | None) -> Status:
    if outcome == "approve":
        return "approved"
    if outcome == "reject":
        return "rejected"
    if outcome == SEND_BACK or (outcome or "").startswith(SEND_BACK_TO):
        return "sent_back"
    return "pending"


def approver_name(
    link: Mapping[str, Any],
    names: Mapping[str, str],
    fields: Mapping[str, str],
    rules: Mapping[str, str] | None = None,
) -> str:
    a = policy.approver(link)
    if "manager_of" in a:  # issue 256
        whose = (
            "the initiator"
            if a["manager_of"] == "initiator"
            else fields.get(a["manager_of"], a["manager_of"])
        )
        return f"Manager of {whose}" if a.get("up", 1) == 1 else f"Manager's manager of {whose}"
    if "region_from" in a:  # issue 256
        name = names.get(a["department"], a["department"])
        return f"{name} L{a['level']} of the {fields.get(a['region_from'], a['region_from'])}"
    if "department" in a:
        return f"{names.get(a['department'], a['department'])} L{a['level']}"
    if "relative" in a:
        up = int(a["up"])
        return "One level above the initiator" if up == 1 else f"{up} levels above the initiator"
    if "rule" in a:  # issue 228: the group a rule table gave
        return f"Chosen by {(rules or {}).get(a['rule'], a['rule'])}"
    return fields.get(a["from_field"], a["from_field"])


def this_round(step: Step, decisions: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The decisions after the approved task's last submission: a send back, and the task
    again, starts a new round."""
    seen = list(decisions)
    starts = [i for i, d in enumerate(seen) if d["task_def_key"] == step.task["id"]]
    return seen[starts[-1] + 1 :] if starts else seen


def ends_step(
    step: Step, key: str, decisions: Iterable[Mapping[str, Any]], submission_id: Any
) -> bool:
    """Issue 218: whether approval `submission_id` on step `key` ends it: always for mode one;
    for an N-of-M step only the round's k-th approval (the engine then closes the others). An
    approval still `pending` (the engine hasn't taken it, and may refuse it) doesn't count
    before this one."""
    link = step.approval["chain"][step.ids.index(key)]
    if policy.mode(link) == "one":
        return True
    approves = [
        d["id"]
        for d in this_round(step, decisions)
        if d["task_def_key"] == key
        and d["outcome"] == "approve"
        and (d["id"] == submission_id or d.get("status") != "pending")
    ]
    return submission_id in approves and approves.index(submission_id) == policy.needed(link) - 1


def chain(
    step: Step,
    decisions: Iterable[Mapping[str, Any]],
    names: Mapping[str, str] | None = None,
    fields: Mapping[str, str] | None = None,
    current_step: str | None = None,
) -> list[Link]:
    """Each approver's state in the current round: the decisions after the approved task's last
    submission (a send back, and the task again, starts a new round). An N-of-M step (issue 218)
    is pending until its k-th approval or its first other decision. `decisions`: the case's
    submissions the engine took or may have taken (not failed), oldest first, with
    `task_def_key`, `outcome`, `submitted_by`, `name`, `created_at`. `current_step`: the open
    step, so the conditional steps before it that were never decided show as skipped."""
    links = step.approval["chain"]
    current = this_round(step, decisions)
    latest: dict[str, Mapping[str, Any]] = {}
    for aid, link in zip(step.ids, links, strict=True):
        mine = [d for d in current if d["task_def_key"] == aid]
        if mine and policy.mode(link) == "one":
            latest[aid] = mine[-1]
            continue
        approves = [d for d in mine if d["outcome"] == "approve"]
        ending = next((d for d in mine if d["outcome"] != "approve"), None)
        if ending is None and len(approves) >= policy.needed(link):
            ending = approves[policy.needed(link) - 1]  # issue 218: decided at the k-th approve
        if ending is not None:
            latest[aid] = ending
    reached = step.ids.index(current_step) if current_step in step.ids else 0
    out = []
    for i, (aid, link) in enumerate(zip(step.ids, links, strict=True)):
        d = latest.get(aid)
        fixed = policy.dept_level(link)
        status: Status = status_of(d["outcome"]) if d else "pending"
        # a conditional step (#217) a later one already decided past was skipped
        if (
            d is None
            and link.get("when")
            and (i < reached or any(x in latest for x in step.ids[i + 1 :]))
        ):
            status = "skipped"
        out.append(
            Link(
                name=approver_name(link, names or {}, fields or {}, step.rules),
                department=fixed["department"] if fixed else None,
                department_name=(names or {}).get(fixed["department"]) if fixed else None,
                level=fixed["level"] if fixed else None,
                status=status,
                by=d["submitted_by"] if d else None,
                by_name=d["name"] if d else None,
                at=d["created_at"] if d else None,
            )
        )
    return out


CONNECTOR_LABELS = {"done": "Done", "refused": "Refused", "by_hand": "Done by hand"}
"""A connector step's outcomes (#245, `zm_api.connections`)."""


def outcome_label(
    workflow: Mapping[str, Any], task_def_key: str, outcome: str | None
) -> str | None:
    """How the case history names a decision: an approval's outcomes as the compiler labels them
    ("Send back to Due diligence"), a task's own outcomes by their label."""
    if outcome is None:
        return None
    step = step_of(workflow, task_def_key)
    if step is not None:
        if outcome.startswith(SEND_BACK_TO):
            target = outcome.removeprefix(SEND_BACK_TO)
            name = next((t["name"] for t in step.targets() if t["task_id"] == target), target)
            return f"Send back to {name}"
        return LABELS.get(outcome, outcome)
    for t, _ in _tasks(workflow):
        if t["id"] == task_def_key:
            return next((o["label"] for o in t.get("outcomes", []) if o["id"] == outcome), outcome)
    return CONNECTOR_LABELS.get(outcome, outcome)


def reason_label(workflow: Mapping[str, Any], task_def_key: str, reason: str | None) -> str | None:
    if reason is None:
        return None
    step = step_of(workflow, task_def_key)
    reasons = {r["id"]: r["label"] for r in (step.reasons if step else [])}
    return reasons.get(reason, reason)
