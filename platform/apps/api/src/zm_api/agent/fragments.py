"""`import_fragment` (#227): the patch that copies a flow or one stage, with what it needs, from
a source workflow into a draft. Pure: `plan` reads two documents and returns an RFC 6902 patch
(the caller applies it with `drafts.apply_change`, which validates the merged draft, logs it and
makes it undoable), so an invalid import changes nothing.

Copied with the pick: every task's form and the fields of those forms; the fields rules
(`route`, `skip_if`) and performers read; the departments and roles it names, only when the
draft lacks them (an existing key is reused, never remapped); a sub-flow a pick uses; the rule
tables (#228) its rule steps, approvers and conditions name, with their input fields and the
groups they give. An id (stage, task, field, form, sub-flow, rule table) the draft has already
with a *different* definition is renamed `<prefix>_<id>` everywhere the copy refers to it; a
field, form, sub-flow or rule table with the same definition is reused.
"""

import copy
import re
from dataclasses import dataclass
from typing import Any

from zm_api.errors import Conflict, NotFound, UnprocessableContent
from zm_compiler.compile import IDENT
from zm_schema import approvals as policy
from zm_schema import flat_stages
from zm_schema.blocks import (
    blocks_in,
    is_block,
    is_step,
    sequences,
    stage_steps,
    steps_in,
    tasks_in,
)
from zm_schema.connectors import PLACEHOLDER, input_fields

Doc = dict[str, Any]
_PUBLISH_MARKS = ("since", "required_from_version")
"""Set by publish, so they say nothing about a field's definition and never travel with a copy."""


@dataclass
class Imported:
    patch: list[Doc]
    added: list[str]
    """What came along with the pick, e.g. `field city`, `department legal`."""
    remaps: dict[str, str]
    """Old id → new id of every renamed id."""
    dropped: list[str] | None = None
    """`show` keys left out because the target doesn't fill them before the stage."""


@dataclass
class _Maps:
    fields: dict[str, str]
    forms: dict[str, str]
    subflows: dict[str, str]
    stages: dict[str, str]
    tasks: dict[str, str]
    rules: dict[str, str]
    watches: dict[str, str]


def _tasks(stage: Doc) -> list[Doc]:
    """Every task of a stage, those in blocks (#215) included."""
    return list(tasks_in(stage_steps(stage)))


_TOKEN = re.compile(r"""'[^']*'|"[^"]*"|\b[a-z][a-z0-9_]*\b""")
"""A quoted JUEL string literal, or an identifier outside one."""


def _idents(rule: Any) -> list[str]:
    """The identifiers of a JUEL rule, never those inside a string literal."""
    if not isinstance(rule, str):
        return []
    return [m for m in _TOKEN.findall(rule) if IDENT.fullmatch(m)]


def _rule_fields(rule: Any) -> list[str]:
    """The fields a rule reads: the identifiers of a JUEL one (a formula, a v1 rule), or of a
    typed `Condition` its `{field}` leaves, a `{field}` value and a `legacy` rule's, nested in
    all/any/not."""
    if isinstance(rule, str):
        return _idents(rule)
    if not isinstance(rule, dict):
        return []
    out = [rule["field"]] if isinstance(rule.get("field"), str) else []
    for c in [*(rule.get("all") or []), *(rule.get("any") or []), rule.get("not")]:
        out += _rule_fields(c)
    if isinstance(rule.get("value"), dict):
        out += _rule_fields(rule["value"])
    return out + _idents(rule.get("legacy"))


def _sub(rule: Any, fields: dict[str, str], tasks: dict[str, str] | None = None) -> Any:
    """`rule` with the fields of `fields` renamed, wherever `_rule_fields` finds them; with
    `tasks`, the task of each `{outcome: {task, is}}` too (issue 262's `until`)."""
    if not fields and not tasks:
        return rule
    if isinstance(rule, str):
        return _TOKEN.sub(lambda m: fields.get(m.group(), m.group()), rule)
    if not isinstance(rule, dict):
        return rule
    out = dict(rule)
    if isinstance(out.get("field"), str):
        out["field"] = fields.get(out["field"], out["field"])
    if tasks and isinstance(out.get("outcome"), dict):
        task = out["outcome"].get("task")
        out["outcome"] = {**out["outcome"], "task": tasks.get(task, task)}
    for key in ("all", "any"):
        if isinstance(out.get(key), list):
            out[key] = [_sub(c, fields, tasks) for c in out[key]]
    for key, kind in (("not", dict), ("value", dict), ("legacy", str)):
        if isinstance(out.get(key), kind):
            out[key] = _sub(out[key], fields, tasks)
    return out


def _rule_refs(node: Any) -> list[Doc]:
    """Every rule step, rule approver and rule-output condition (#228) in `node`: the dicts
    naming a rule table under `rule`."""
    out, stack = [], [node]
    while stack:
        x = stack.pop()
        if isinstance(x, list):
            stack += x
        elif isinstance(x, dict):
            if isinstance(x.get("rule"), str):
                out.append(x)
            stack += x.values()
    return out


def _performers(value: Any) -> list[Doc]:
    return [p for p in value if isinstance(p, dict)] if isinstance(value, list) else []


class _Needs:
    """What a pick refers to in `src`."""

    def __init__(self, src: Doc) -> None:
        self.src = src
        self.fields: list[str] = []
        self.forms: list[str] = []
        self.departments: list[str] = []
        self.roles: list[str] = []
        self.levels: list[tuple[str, int]] = []
        """(department, level) pairs the pick names."""
        self.rules: list[str] = []
        self._depts = {d["key"] for d in src["org"]["departments"]}
        self._roles = {r["key"]: r for r in src["org"].get("roles", [])}

    def field(self, key: Any) -> None:
        if key in self.src.get("fields", {}) and key not in self.fields:
            self.fields.append(key)

    def department(self, key: Any) -> None:
        if key in self._depts and key not in self.departments:
            self.departments.append(key)

    def role(self, key: Any) -> None:
        if key in self._roles and key not in self.roles:
            self.roles.append(key)
            self.department(self._roles[key].get("department"))

    def level(self, p: Any) -> None:
        d, n = p.get("department"), p.get("level")
        self.department(d)
        if d in self._depts and isinstance(n, int) and (d, n) not in self.levels:
            self.levels.append((d, n))

    def performer(self, p: Doc) -> None:
        self.level(p)
        self.role(p.get("role"))
        self.field(p.get("from_field"))

    def audience(self, entries: Any) -> None:
        for a in entries or []:
            self.department(str(a).split(":")[0])

    def rule(self, rule: Any) -> None:
        for name in _rule_fields(rule):
            self.field(name)
        stack = [rule]
        while stack:  # an `initiator_at_least` level, nested in all/any/not too
            c = stack.pop()
            if isinstance(c, dict):
                self.level(c.get("initiator_at_least") or {})
                stack += [*(c.get("all") or []), *(c.get("any") or []), c.get("not")]

    def rule_table(self, key: str) -> None:
        table = self.src.get("rules", {}).get(key)
        if table is None or key in self.rules:
            return
        self.rules.append(key)
        for name in table["inputs"]:
            self.field(name)
        groups = {o["key"] for o in table["outputs"] if o["type"] == "group"}
        for row in table["rows"]:
            for g in (str(row["then"].get(o, "")) for o in groups):
                if g.startswith("role__"):
                    self.role(g.removeprefix("role__"))
                elif (d := g.rpartition("__L"))[1] and d[2].isdigit():
                    self.level({"department": d[0], "level": int(d[2])})

    def form(self, key: Any) -> None:
        form = self.src.get("forms", {}).get(key)
        if form is None or key in self.forms:
            return
        self.forms.append(key)
        for s in form["sections"]:
            if s.get("hidden_below_level"):
                self.level(s["hidden_below_level"])
            self.audience(s.get("visible_to"))
            for row in s["rows"]:
                for cell in row:
                    self.field(cell["field"])

    def stage(self, stage: Doc) -> None:
        self.department(stage.get("department"))
        for t in _tasks(stage):
            self.performer(t["performer"])
            self.form(t.get("form"))
            for key in t.get("show", []):
                self.field(key)
            for r in [t.get("skip_if"), *(r["when"] for r in t.get("route", []))]:
                self.rule(r)
            for step in (t.get("approval") or {}).get("chain", []):
                approver = policy.approver(step)  # #217: a step is {approver, when}
                self.level(approver)
                self.field(approver.get("from_field"))
                self.rule(step.get("when"))
        for step in _connectors(stage):
            it = step["integration"]
            for key in [f for v in it["inputs"].values() for f in input_fields(v)]:
                self.field(key)
            for key in (it.get("outputs") or {}).values():
                self.field(key)
        for b in blocks_in(stage["tasks"]):  # a decision's branch rules (#215)
            for br in b.get("branches", []):
                self.rule(br.get("when"))
            self.field(b.get("for_each"))  # issue 218: the list it runs over
            self.rule(b.get("until"))  # issue 262: its early stop
        for ref in _rule_refs(stage):
            self.rule_table(ref["rule"])
        for w in stage.get("watch", []):
            self.watch(w)

    def watch(self, w: Doc) -> None:
        """A watch's rule and whom it notifies (issue 249); its step is one of `_tasks`."""
        self.rule(w.get("when"))
        for n in (w.get("then") or {}).get("notify") or []:
            if isinstance(n.get("to"), dict):
                self.performer(n["to"])

    def flow_policy(self, flow: Doc) -> None:
        for p in _performers(flow.get("repair_by")) + _performers(flow.get("correct_by")):
            self.performer(p)
        by = (flow.get("reassign") or {}).get("by")
        for p in _performers(by):
            self.performer(p)
        for w in flow.get("watch", []):
            self.watch(w)

    def close_fields(self) -> None:
        """Fields a copied field reads (`seed_from`, a computed `formula`)."""
        for key in self.fields:  # grows while it runs
            f = self.src["fields"][key]
            self.field(f.get("seed_from"))
            for name in _idents(f.get("formula")):
                self.field(name)


def _rename_stage(stage: Doc, m: _Maps, *, after: bool) -> Doc:
    """`stage` (a copy) with every id of `m` rewritten; `after` too when it names the pick's own
    stages (a flow's, a sub-flow's), not the draft's."""
    out = copy.deepcopy(stage)
    if "use" in out:
        out["use"] = m.subflows.get(out["use"], out["use"])
    out["key"] = m.stages.get(out["key"], out["key"])
    if after:
        out["after"] = [m.stages.get(k, k) for k in out.get("after", [])]
    for t in _tasks(out) if "tasks" in out else []:
        _rename_task(t, m)
    for step in steps_in(out.get("tasks")):
        if is_step(step):
            step["id"] = m.tasks.get(step["id"], step["id"])
    for step in _connectors(out):
        _rename_connector(step["integration"], m)
    for ref in _rule_refs(out):
        ref["rule"] = m.rules.get(ref["rule"], ref["rule"])
    for w in out.get("watch", []):
        _rename_watch(w, m)
    for b in blocks_in(out["tasks"]) if "tasks" in out else []:
        if "for_each" in b:  # issue 218
            b["for_each"] = m.fields.get(b["for_each"], b["for_each"])
            if b.get("until") is not None:  # issue 262
                b["until"] = _sub(b["until"], m.fields, m.tasks)
    return out


def _connectors(stage: Doc) -> list[Doc]:
    """The stage's steps a connector runs (#245)."""
    return [s for s in steps_in(stage.get("tasks")) if "integration" in s]


def _rename_connector(it: Doc, m: _Maps) -> None:
    """The fields it reads, in a text's `{{field}}` too, and fills; its `on_error` task. Its
    `connection` keeps its name: the owner sets it up for each client."""
    for key, value in it["inputs"].items():
        if isinstance(value, dict):
            value["field"] = m.fields.get(value["field"], value["field"])
        elif isinstance(value, str):
            it["inputs"][key] = PLACEHOLDER.sub(
                lambda x: "{{" + m.fields.get(x[1], x[1]) + "}}", value
            )
    it["outputs"] = {k: m.fields.get(f, f) for k, f in (it.get("outputs") or {}).items()}
    if it.get("on_error"):
        to = it["on_error"]["to"]
        it["on_error"]["to"] = m.tasks.get(to, to)


def _rename_watch(w: Doc, m: _Maps) -> None:
    """Its key, the fields its typed rule reads, a notice's `from_field` (its step is a task)."""
    w["key"] = m.watches.get(w["key"], w["key"])
    w["when"] = _sub(w["when"], m.fields)
    for n in (w.get("then") or {}).get("notify") or []:
        _rename_performer(n.get("to"), m)


def _watch_keys(doc: Doc) -> set[str]:
    """Every watch key of a draft: they are unique in the whole document."""
    units = [*doc["flows"], *(doc.get("subflows") or {}).values()]
    return {
        w["key"]
        for u in units
        for w in [*u.get("watch", []), *(w for s in u["stages"] for w in s.get("watch", []))]
    }


def _rename_task(t: Doc, m: _Maps) -> None:
    t["id"] = m.tasks.get(t["id"], t["id"])
    if t.get("form") is not None:
        t["form"] = m.forms.get(t["form"], t["form"])
    t["show"] = [m.fields.get(k, k) for k in t.get("show", [])]
    if not t["show"]:
        t.pop("show")
    _rename_performer(t["performer"], m)
    if t.get("skip_if") is not None:
        t["skip_if"] = _sub(t["skip_if"], m.fields)
    for r in t.get("route", []):
        r["when"] = _sub(r["when"], m.fields)
        r["to"] = m.tasks.get(r["to"], r["to"])
    for o in t.get("outcomes", []):
        if o.get("to") is not None:
            o["to"] = m.tasks.get(o["to"], o["to"])
    approval = t.get("approval")
    for step in (approval or {}).get("chain", []):
        _rename_performer(policy.approver(step), m)
        if step.get("when") is not None:
            step["when"] = _sub(step["when"], m.fields)
    if approval and approval.get("send_back_to") is not None:
        back = approval["send_back_to"]
        approval["send_back_to"] = (
            [m.tasks.get(k, k) for k in back] if isinstance(back, list) else m.tasks.get(back, back)
        )


def _rename_performer(p: Any, m: _Maps) -> None:
    if isinstance(p, dict) and "from_field" in p:
        p["from_field"] = m.fields.get(p["from_field"], p["from_field"])


def _rename_form(form: Doc, fields: dict[str, str]) -> Doc:
    out = copy.deepcopy(form)
    for s in out["sections"]:
        for row in s["rows"]:
            for cell in row:
                cell["field"] = fields.get(cell["field"], cell["field"])
    return out


def _definition(field: Doc) -> Doc:
    return {k: v for k, v in field.items() if k not in _PUBLISH_MARKS}


def _escape(key: str) -> str:
    return key.replace("~", "~0").replace("/", "~1")


def _find(items: list[Doc], key: str) -> int | None:
    return next((i for i, x in enumerate(items) if x["key"] == key), None)


def _cells(doc: Doc, form: Any) -> set[str]:
    sections = (doc.get("forms", {}).get(form) or {"sections": []})["sections"]
    return {c["field"] for s in sections for row in s["rows"] for c in row}


def _filled_by(doc: Doc, entry: Doc) -> set[str]:
    """The fields the forms and connectors of a stage (or of a sub-flow use) fill."""
    stages = (
        doc.get("subflows", {}).get(entry["use"], {}).get("stages", [])
        if "use" in entry
        else [entry]
    )
    found = {f for s in stages for t in _tasks(s) for f in _cells(doc, t.get("form"))}
    for s in stages:
        for c in _connectors(s):
            found |= set((c["integration"].get("outputs") or {}).values())
    return found


def _drop_show(doc: Doc, src: Doc, target: Doc, entry: Doc, after: list[str]) -> list[str]:
    """Remove from the copy of one stage the `show` keys nothing fills before it: the target
    flow's start form, the stages before it (`after`, transitively) or the stage's own earlier
    tasks. A target field the copy would rename is no use either. The dropped keys, in order."""
    by_key = {e["key"]: e for e in target["stages"]}
    seen: set[str] = set()
    todo = list(after)
    while todo:
        k = todo.pop()
        if k not in seen and k in by_key:
            seen.add(k)
            todo.extend(by_key[k].get("after", []))
    have = doc.get("fields", {})
    before = {
        f
        for f in _cells(doc, (target.get("start") or {}).get("form")).union(
            *(_filled_by(doc, by_key[k]) for k in seen)
        )
        if f not in src.get("fields", {})
        or f not in have
        or _definition(have[f]) == _definition(src["fields"][f])
    }
    dropped: list[str] = []

    def walk(items: list[Any], before: set[str]) -> set[str]:
        """Drops what a sequence shows before it is filled; returns what is filled after it. A
        block's sequences each see what came before it; after a parallel block every lane's work
        is done, after a decision only what every way through it did (#215)."""
        before = set(before)
        for item in items:
            if is_block(item):
                ends = [walk(seq, before) for seq in sequences(item)]
                if "for_each" in item:  # issue 218: with no items, none of it ran
                    continue
                before = set.intersection(*ends) if "branches" in item else before.union(*ends)
            elif "integration" in item:  # #245: it fills its outputs
                before |= set((item["integration"].get("outputs") or {}).values())
            elif not is_step(item):
                keep = [k for k in item.get("show", []) if k in before]
                for k in item.get("show", []):
                    if k not in before and k not in dropped:
                        dropped.append(k)
                if keep:
                    item["show"] = keep
                else:
                    item.pop("show", None)
                before |= _cells(src, item.get("form"))
        return before

    walk(entry["tasks"], before)
    return dropped


def plan(doc: Doc, src: Doc, pick: Any, into: Any, prefix: str | None) -> Imported:
    """The import as a patch of `doc`. `pick` has `.flow` or `.stage` (`.flow`, `.key`); `into`
    has `.flow` and `.after`. 404 for a missing pick or target, 422 for a stage inside a sub-flow
    or an impossible `into`, 409 for ids the draft has, with no `prefix`."""
    src_subflows = src.get("subflows") or {}
    dropped: list[str] = []
    start: Doc | None = None
    target = -1
    if pick.flow is not None:
        i = _find(src["flows"], pick.flow)
        if i is None:
            raise NotFound(f"No flow '{pick.flow}' to copy")
        flow = src["flows"][i]
        if _find(doc["flows"], into.flow) is not None:
            raise Conflict(f"Flow '{into.flow}' exists already: name a flow that doesn't")
        if into.after:
            raise UnprocessableContent("A copied flow has no 'after': leave it empty")
        entries = copy.deepcopy(flow["stages"])
        start = copy.deepcopy(flow["start"])
    else:
        found = _find(src["flows"], pick.stage.flow)
        if found is None:
            raise NotFound(f"No flow '{pick.stage.flow}' to copy from")
        flow = src["flows"][found]
        entry = next((e for e in flow["stages"] if e["key"] == pick.stage.key), None)
        if entry is None:
            for e in flow["stages"]:
                if "use" in e and any(
                    s["key"] == pick.stage.key
                    for s in src_subflows.get(e["use"], {}).get("stages", [])
                ):
                    raise UnprocessableContent(
                        f"Stage '{pick.stage.key}' is inside sub-flow '{e['key']}':"
                        f" pick '{e['key']}'"
                    )
            raise NotFound(f"No stage '{pick.stage.key}' in flow '{pick.stage.flow}'")
        target_at = _find(doc["flows"], into.flow)
        if target_at is None:
            raise NotFound(f"No flow '{into.flow}' to copy into")
        target = target_at
        entries = [copy.deepcopy(entry)]
        if "tasks" in entries[0]:
            dropped = _drop_show(doc, src, doc["flows"][target], entries[0], list(into.after))

    # the sub-flows a pick uses come with it
    used: dict[str, Doc] = {}
    for e in entries:
        if "use" in e:
            if e["use"] not in src_subflows:
                raise NotFound(f"No sub-flow '{e['use']}' to copy")
            used[e["use"]] = copy.deepcopy(src_subflows[e["use"]])

    needs = _Needs(src)
    if start is not None:
        needs.form(start["form"])
        for p in _performers(start["performers"]):
            needs.performer(p)
        needs.flow_policy(flow)
    for e in entries:
        if "tasks" in e:
            needs.stage(e)
    for sub in used.values():
        for s in sub["stages"]:
            needs.stage(s)
    needs.close_fields()

    have_levels = {d["key"]: {lv["n"] for lv in d["levels"]} for d in doc["org"]["departments"]}
    for dept_key, n in needs.levels:
        if dept_key in have_levels and n not in have_levels[dept_key]:
            raise UnprocessableContent(f"Department {dept_key} here has no level {n}; add it first")

    # --- collisions: an id the draft has with another definition -----------------------------
    collided: list[str] = []
    have_fields, have_forms = doc.get("fields", {}), doc.get("forms", {})
    have_subs = doc.get("subflows") or {}
    have_rules = doc.get("rules") or {}
    maps = _Maps({}, {}, {}, {}, {}, {}, {})

    def taken(kind: dict[str, str], old: str) -> None:
        collided.append(old)
        kind[old] = f"{prefix}_{old}" if prefix else old

    for key in needs.fields:
        if key in have_fields and _definition(have_fields[key]) != _definition(src["fields"][key]):
            taken(maps.fields, key)
    for key in needs.forms:
        form = _rename_form(src["forms"][key], maps.fields)
        if key in have_forms and have_forms[key] != form:
            taken(maps.forms, key)
    for key in needs.rules:
        if key in have_rules and have_rules[key] != _rename_table(src["rules"][key], maps):
            taken(maps.rules, key)
    reused: set[str] = set()
    for key, sub in used.items():
        renamed = {**sub, "stages": [_rename_stage(s, maps, after=False) for s in sub["stages"]]}
        if key in have_subs and have_subs[key] == renamed:
            reused.add(key)
        elif key in have_subs:
            taken(maps.subflows, key)
    stage_keys = {k for f in doc["flows"] for k in _keys(doc, f)}
    # a rule, wait or start-case step's id is a task id too (#228), and so is a watch's step's
    task_ids = {
        t["id"] for f in doc["flows"] for s in flat_stages(doc, f) for t in steps_in(stage_steps(s))
    }
    fresh = list(entries) + [s for k, sub in used.items() if k not in reused for s in sub["stages"]]
    for s in fresh:
        if s["key"] in stage_keys:
            taken(maps.stages, s["key"])
        for t in steps_in(stage_steps(s)):
            if t["id"] in task_ids:
                taken(maps.tasks, t["id"])
    watch_keys = _watch_keys(doc)
    picked = flow.get("watch", []) if pick.flow is not None else []
    for w in [*picked, *(w for s in fresh for w in s.get("watch", []))]:
        if w["key"] in watch_keys:
            taken(maps.watches, w["key"])
    if collided and not prefix:
        raise Conflict(f"These ids exist already: {', '.join(collided)}. Pass a prefix")
    # a generated name must be free too: an `add` would replace what is there
    existing = (
        (maps.fields, have_fields),
        (maps.forms, have_forms),
        (maps.subflows, have_subs),
        (maps.rules, have_rules),
        (maps.stages, stage_keys),
        (maps.tasks, task_ids),
        (maps.watches, watch_keys),
    )
    clash = [new for kind, have in existing for new in kind.values() if new in have]
    if clash:
        raise Conflict(f"These names exist already: {', '.join(clash)}. Pass another prefix")

    # --- the copies, renamed -----------------------------------------------------------------
    fields = {
        maps.fields.get(k, k): _rename_field(src["fields"][k], maps)
        for k in needs.fields
        if k not in have_fields or k in maps.fields
    }
    forms = {
        maps.forms.get(k, k): _rename_form(src["forms"][k], maps.fields)
        for k in needs.forms
        if k not in have_forms or k in maps.forms
    }
    subflows = {
        maps.subflows.get(k, k): {
            **sub,
            "stages": [_rename_stage(s, maps, after=True) for s in sub["stages"]],
        }
        for k, sub in used.items()
        if k not in reused
    }
    rules = {
        maps.rules.get(k, k): _rename_table(src["rules"][k], maps)
        for k in needs.rules
        if k not in have_rules or k in maps.rules
    }
    new_entries = [_rename_stage(e, maps, after=pick.flow is not None) for e in entries]
    depts = [d for d in src["org"]["departments"] if d["key"] in needs.departments]
    have_depts = {d["key"] for d in doc["org"]["departments"]}
    roles = [r for r in src["org"].get("roles", []) if r["key"] in needs.roles]
    have_roles = {r["key"] for r in doc["org"].get("roles", [])}
    new_depts = [copy.deepcopy(d) for d in depts if d["key"] not in have_depts]
    new_roles = [copy.deepcopy(r) for r in roles if r["key"] not in have_roles]

    patch: list[Doc] = []
    patch += [{"op": "add", "path": "/org/departments/-", "value": d} for d in new_depts]
    if new_roles and "roles" not in doc["org"]:
        patch.append({"op": "add", "path": "/org/roles", "value": new_roles})
    else:
        patch += [{"op": "add", "path": "/org/roles/-", "value": r} for r in new_roles]
    for section, values, have in (
        ("fields", fields, doc.get("fields")),
        ("forms", forms, doc.get("forms")),
        ("subflows", subflows, doc.get("subflows")),
        ("rules", rules, doc.get("rules")),
    ):
        if values and have is None:
            patch.append({"op": "add", "path": f"/{section}", "value": values})
        else:
            for k, v in values.items():
                patch.append({"op": "add", "path": f"/{section}/{_escape(k)}", "value": v})
    if pick.flow is not None:
        new_flow = copy.deepcopy(flow)
        new_flow["key"] = into.flow
        new_flow["start"] = _rename_start(start, maps)  # type: ignore[arg-type]
        new_flow["stages"] = new_entries
        for w in new_flow.get("watch", []):
            _rename_watch(w, maps)
        patch.append({"op": "add", "path": "/flows/-", "value": new_flow})
    else:
        for e in new_entries:
            e["after"] = list(into.after)
        patch += [
            {"op": "add", "path": f"/flows/{target}/stages/-", "value": e} for e in new_entries
        ]

    added = (
        [f"field {k}" for k in fields]
        + [f"form {k}" for k in forms]
        + [f"department {d['key']}" for d in new_depts]
        + [f"role {r['key']}" for r in new_roles]
        + [f"subflow {k}" for k in subflows]
        + [f"rule table {k}" for k in rules]
    )
    remaps = {
        **maps.fields,
        **maps.forms,
        **maps.subflows,
        **maps.rules,
        **maps.stages,
        **maps.tasks,
        **maps.watches,
    }
    return Imported(patch, added, {k: v for k, v in remaps.items() if k != v}, dropped)


def _keys(doc: Doc, flow: Doc) -> list[str]:
    """Stage keys of a flow as the draft has them, sub-flow uses included."""
    return [s["key"] for s in flat_stages(doc, flow)] + [
        e["key"] for e in flow["stages"] if "use" in e
    ]


def _rename_field(field: Doc, m: _Maps) -> Doc:
    out = {k: copy.deepcopy(v) for k, v in field.items() if k not in _PUBLISH_MARKS}
    if out.get("seed_from") is not None:
        out["seed_from"] = m.fields.get(out["seed_from"], out["seed_from"])
    if out.get("formula") is not None:
        out["formula"] = _sub(out["formula"], m.fields)
    return out


def _rename_table(table: Doc, m: _Maps) -> Doc:
    out = copy.deepcopy(table)
    out["inputs"] = [m.fields.get(k, k) for k in out["inputs"]]
    return out


def _rename_start(start: Doc, m: _Maps) -> Doc:
    out = copy.deepcopy(start)
    out["form"] = m.forms.get(out["form"], out["form"])
    for p in out["performers"]:
        _rename_performer(p, m)
    return out


_LOOK = ("theme", "accent")


def reset_doc(
    src: Doc, current: Doc, published: list[Doc], *, keep_look: bool
) -> tuple[Doc, list[str]]:
    """`src` as the new draft of a client with releases: every published field `src` lacks stays,
    hidden (the union over `published`, newest definition wins), and a published field whose type
    `src` changes keeps its published definition. With `keep_look` (a copy from another client)
    the look stays `current`'s: its theme, accent and any brand or logo key under `apps`.
    Returns the document and what to tell the owner."""
    doc, notes = copy.deepcopy(src), []
    union: Doc = {}
    for fields in published:
        union.update(fields)
    fields = doc.setdefault("fields", {})
    for key, published_def in union.items():
        if key not in fields:
            fields[key] = {**copy.deepcopy(published_def), "hidden": True}
        elif fields[key].get("type") != published_def.get("type"):
            fields[key] = copy.deepcopy(published_def)
            notes.append(f"kept published field {key} (type {published_def['type']})")
    if keep_look:
        mine = current.get("apps", {})
        apps = doc.setdefault("apps", {})
        for key in _LOOK:
            if key in mine:
                apps[key] = copy.deepcopy(mine[key])
            else:
                apps.pop(key, None)
        for key, value in mine.items():
            if "brand" in key or "logo" in key:
                apps[key] = copy.deepcopy(value)
        notes.append("kept this draft's look")
    return doc, notes
