"""Agent tools v1 (#36, and #39's UI tools): one row per tool through `tools.call`, with the
vault's draft row and change log held in memory; bad arguments of every kind; the strict schemas.
The same rows then run against the pilot vault's real log (`pytest -m integration` after
dev-up.sh)."""

import asyncio
import copy
import hashlib
import json
import random
import re
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, get_args

import jsonpatch
import pytest

from zm_api import connections, decisions, drafts, releases, sandbox
from zm_api.agent import tools
from zm_api.templates import load_templates
from zm_compiler import compile as compile_release
from zm_schema import migrate
from zm_schema.blocks import blocks_in, tasks_in
from zm_schema.models import FieldType

from ..test_catalogue import manifests
from ..test_draft import (  # noqa: F401 (pilot: the vault fixture)
    CANT_FILL,
    CHANGES,
    SHOP_ADDRESS,
    canonical,
    pilot,
)
from ..test_publish import Clients, Stack, clients, vault_sql  # noqa: F401
from ..test_publish_unit import matrix_retail

Doc = dict[str, Any]
OWNER = uuid.uuid4()
ZM_FORM = Path(__file__).resolve().parents[4] / "packages" / "zm-forms" / "src" / "ZmForm.tsx"
READ = "<draft_sha256 of the last read>"
"""Stands for the draft's sha256 in an edit's arguments; `agent` puts the one it last got there."""


def stage(doc: Doc, key: str) -> Doc:
    return next(s for s in doc["flows"][0]["stages"] if s["key"] == key)


def ids(doc: Doc, key: str) -> list[Any]:
    """A stage's task ids in order, a block's (#215) as a list."""
    return [
        [t["id"] for t in tasks_in([i])] if "lanes" in i or "branches" in i else i["id"]
        for i in stage(doc, key)["tasks"]
    ]


def task(doc: Doc, task_id: str) -> Doc:
    return next(t for _, t in tools._tasks(doc) if t["id"] == task_id)


def dept(doc: Doc, key: str) -> Doc:
    return next(d for d in doc["org"]["departments"] if d["key"] == key)


def page(doc: Doc, key: str) -> Doc:
    return next(p for p in doc["apps"]["pages"] if p["key"] == key)


def qsr() -> Doc:
    return next(t.workflow for t in load_templates() if t.key == "qsr")


def sent(tool: str, args: Doc) -> Doc:
    """`args` as Claude sends them: an edit also names the draft it read."""
    return {**args, "draft_sha256": READ} if tools.TOOLS[tool].edit else args


MANAGER = {"department": "management", "level": 1, "or_above": False}
SLOT = {
    "accept": ["pdf"],
    "max_mb": 25,
    "required": False,
    "keep_versions": True,
    "required_if": None,
    "min_files": None,
    "max_files": None,
    "section": None,
}


def new(task_id: str) -> Doc:
    """A new task for a block tool (#215)."""
    return {
        "id": task_id,
        "name": task_id.title(),
        "performer": {"initiator": True},
        "form": None,
        "show": [],
    }


def blk(doc: Doc, key: str) -> Doc:
    """A stage block by key (#215)."""
    stages = [s for f in doc["flows"] for s in f["stages"] if "tasks" in s]
    return next(b for s in stages for b in blocks_in(s["tasks"]) if b["key"] == key)


def lane_ids(block: Doc) -> list[list[str]]:
    return [[t["id"] for t in tasks_in(lane)] for lane in block["lanes"]]


SIGNOFF = "nso_signoff_lanes"
BIG = {"field": "site_name", "op": "is_set"}
DECISION = {
    "key": "big",
    "name": "Big site?",
    "mode": "first",
    "branches": [
        {
            "label": "Big",
            "when": BIG,
            "steps": [{"id": "nso_cfo", "name": "Cfo", "performer": {"initiator": True}}],
        }
    ],
}
PAIR = {
    "key": "pair",
    "lanes": [
        [{"id": "nso_a", "name": "A", "performer": {"initiator": True}}],
        [{"id": "nso_b", "name": "B", "performer": {"initiator": True}}],
    ],
}


def _nso(d: Doc) -> list[Doc]:
    return stage(d, "nso")["tasks"]


CIVIL_HIGH = {"field": "bud_civil", "op": "gt", "value": 5000000}
CFO_STEP = {"id": "cfo_ok", "name": "CFO approval", "performer": MANAGER, "form": None, "show": []}
REFUND_STEP = {
    "id": "refund_deposit",
    "name": "Refund deposit",
    "performer": MANAGER,
    "form": None,
    "show": [],
}
RECHECK_STEP = {  # issue 248: a broadcast's step
    "id": "legal_recheck",
    "name": "Re-check licences",
    "performer": MANAGER,
    "form": None,
    "show": [],
}
WATCH = {
    "key": "civil_high",
    "when": CIVIL_HIGH,
    "then": {"add_step": {k: v for k, v in CFO_STEP.items() if v is not None}},
}


def _watching(d: Doc) -> None:
    stage(d, "pe_budget")["watch"] = [copy.deepcopy(WATCH)]


PREP: dict[str, Callable[[Doc], None]] = {
    "update_watch": _watching,  # issue 249: a watch the template doesn't have
    "remove_watch": _watching,
    # #215: blocks the template doesn't have
    "remove_lane": lambda d: blk(d, SIGNOFF)["lanes"].append([dict(PAIR["lanes"][0][0])]),
    "update_decision": lambda d: _nso(d).insert(3, copy.deepcopy(DECISION)),
    "remove_step_block": lambda d: _nso(d).insert(3, copy.deepcopy(PAIR)),
    # an edit that removes what the template always uses finds its target here, so such a row
    # runs on its own (`test_each_edit...`) but not in the one-after-another run, which has none
    "remove_department": lambda d: d["org"]["departments"].append(
        {"key": "ops", "name": "Operations", "levels": [{"n": 1, "name": "Ops Executive"}]}
    ),
    "remove_stage": lambda d: d["flows"][0]["stages"].append(
        {
            "key": "scratch",
            "name": "Scratch",
            "department": "bd",
            "tasks": [{"id": "scratch_task", "name": "Scratch", "performer": {"initiator": True}}],
        }
    ),
    "set_sets_status": lambda d: d["flows"][0].update(  # needs a status of the flow to name
        statuses=[{"key": "vendor_changes", "label": "Vendor requested changes"}]
    ),
    "remove_form": lambda d: d["forms"].update(
        {"scratch": {"sections": [{"key": "s", "title": "S", "rows": [[{"field": "site_name"}]]}]}}
    ),
    "remove_page": lambda d: d["apps"]["pages"].append(
        {"key": "scratch", "layout": "standard", "regions": {}}
    ),
    # issue 218: a list field the start form fills, for a for-each to run over
    "add_for_each": lambda d: (
        d["fields"].update(stores={"type": "multi_select", "label": "Stores", "options": STORES}),
        d["forms"][d["flows"][0]["start"]["form"]]["sections"][0]["rows"].append(
            [{"field": "stores"}]
        ),
    ),
}
STORES = [{"id": "s1", "label": "Pune"}, {"id": "s2", "label": "Goa"}]

# issue 228: a rule table on a Matrix Retail field, a kiosk going to management L1. No number
# cell: a fraction is a valid number, so a malformed call could still pass
RENT_TABLE: Doc = {
    "name": "Rent approver",
    "inputs": ["store_model"],
    "outputs": [{"key": "level", "type": "group"}],
    "hit": "first",
    "rows": [
        {"when": [{"op": "eq", "value": "kiosk"}], "then": {"level": "management__L1"}},
        {"when": [{"op": "any"}], "then": {"level": "bd__L2"}},
    ],
}

# (tool, arguments as Claude sends them, where to look in the draft after it, what is there)
EDITS: list[tuple[str, Doc, Callable[[Doc], Any], Any]] = [
    (
        "add_department",
        {"key": "ops", "name": "Operations", "levels": ["Ops Executive", "Ops Head"]},
        lambda d: dept(d, "ops")["levels"],
        [{"n": 1, "name": "Ops Executive"}, {"n": 2, "name": "Ops Head"}],
    ),
    (
        "add_role",
        {"key": "cfo", "name": "CFO", "department": "bd"},
        lambda d: d["org"]["roles"],
        [{"key": "cfo", "name": "CFO", "department": "bd"}],
    ),
    (  # issue 256: opt-in regions
        "set_regions",
        {"regions": [{"key": "west", "name": "West"}, {"key": "east", "name": "East"}]},
        lambda d: d["org"]["regions"],
        [{"key": "west", "name": "West"}, {"key": "east", "name": "East"}],
    ),
    (
        "set_rule_table",
        {"key": "rent_matrix", "table": RENT_TABLE},
        lambda d: d["rules"],
        {"rent_matrix": RENT_TABLE},
    ),
    (
        "update_department",
        {"department": "legal", "name": "Legal and compliance"},
        lambda d: dept(d, "legal")["name"],
        "Legal and compliance",
    ),
    (
        "set_levels",
        {
            "department": "legal",
            "levels": [
                {"name": "Legal Executive", "scope": "own"},
                {"name": "Legal Supervisor", "scope": "department"},
                {"name": "Legal Head", "scope": None},  # a new level: all
            ],
        },
        lambda d: dept(d, "legal")["levels"],
        [
            {"n": 1, "name": "Legal Executive", "scope": "own"},
            {"n": 2, "name": "Legal Supervisor", "scope": "department"},
            {"n": 3, "name": "Legal Head"},  # `all` is the default: left out
        ],
    ),
    (
        "renumber_levels",  # L1 and L2 swap places (a third level, if there is one, stays)
        {
            "department": "legal",
            "mapping": [{"from_n": 1, "to_n": 2}, {"from_n": 2, "to_n": 1}],
        },
        lambda d: (
            [lv["name"] for lv in dept(d, "legal")["levels"][:2]],
            task(d, "legal_dd_checklist")["performer"]["level"],
        ),
        (["Legal Supervisor", "Legal Executive"], 2),
    ),
    (
        "remove_department",  # one nothing uses (PREP)
        {"key": "ops"},
        lambda d: "ops" in [x["key"] for x in d["org"]["departments"]],
        False,
    ),
    (
        "add_stage",
        {
            "flow": "store_launch",
            "key": "handover",
            "name": "Handover",
            "department": "management",
            "after": ["closure"],
            "tasks": [
                {
                    "id": "handover_accept",
                    "name": "Accept the store",
                    "performer": MANAGER,
                    "form": None,
                    "show": [],
                }
            ],
        },
        lambda d: (stage(d, "handover")["after"], stage(d, "handover")["tasks"][0]["performer"]),
        (["closure"], MANAGER),
    ),
    (
        "remove_stage",  # one nothing runs after (PREP)
        {"flow": "store_launch", "stage": "scratch"},
        lambda d: "scratch" in [s["key"] for s in d["flows"][0]["stages"]],
        False,
    ),
    (
        "add_flow",
        {
            "key": "vendor_onboarding",
            "name": "Vendor onboarding",
            "case_label": "Vendor",
            "case_code": "VN-{seq:4}",
            "start_performers": [MANAGER],
            "start_form": "vendor_start",
            "first_stage": {
                "key": "vetting",
                "name": "Vetting",
                "department": "management",
                "tasks": [
                    {
                        "id": "vet_vendor",
                        "name": "Vet the vendor",
                        "performer": MANAGER,
                        "form": None,
                        "show": [],
                    }
                ],
            },
        },
        lambda d: (d["flows"][1]["key"], d["flows"][1]["start"], d["flows"][1]["case_code"]),
        (
            "vendor_onboarding",
            {"performers": [MANAGER], "form": "vendor_start"},
            {"pattern": "VN-{seq:4}"},
        ),
    ),
    (
        "update_flow",
        {"flow": "store_launch", "name": "Sites", "case_label": "Plot", "case_code": "PL-{seq:3}"},
        lambda d: [d["flows"][0][k] for k in ("name", "case_label", "case_code")],
        ["Sites", "Plot", {"pattern": "PL-{seq:3}"}],
    ),
    (
        "set_flow_start",
        {"flow": "store_launch", "performers": [MANAGER], "form": "start"},  # its fields stay
        lambda d: d["flows"][0]["start"],
        {"performers": [MANAGER], "form": "start"},
    ),
    (
        "set_after",
        {"flow": "store_launch", "stage": "launch", "after": ["nso", "project"]},
        lambda d: stage(d, "launch")["after"],
        ["nso", "project"],
    ),
    (
        "add_watch",
        {
            "flow": "store_launch",
            "stage": "pe_budget",
            "key": "civil_high",
            "when": CIVIL_HIGH,
            "add_step": CFO_STEP,
            "notify": None,
            "repeat": False,
        },
        lambda d: stage(d, "pe_budget")["watch"],
        [WATCH],
    ),
    (
        "update_watch",  # null keeps a value
        {
            "flow": "store_launch",
            "stage": "pe_budget",
            "key": "civil_high",
            "when": None,
            "add_step": None,
            "notify": [{"to": "initiator", "channel": "in_app"}],
            "repeat": True,
        },
        lambda d: stage(d, "pe_budget")["watch"],
        [
            {
                "key": "civil_high",
                "when": CIVIL_HIGH,
                "then": {"notify": [{"to": "initiator", "channel": "in_app"}]},
                "repeat": True,
            }
        ],
    ),
    (
        "remove_watch",
        {"flow": "store_launch", "stage": "pe_budget", "key": "civil_high"},
        lambda d: stage(d, "pe_budget")["watch"],
        [],
    ),
    (
        "update_stage",  # null keeps a value
        {
            "flow": "store_launch",
            "stage": "nso",
            "name": "NSO - Ready to open",
            "department": None,
            "sla_days": 5,
            "short": None,
            "icon": None,
            "run_if": None,
        },
        lambda d: (
            stage(d, "nso")["name"],
            stage(d, "nso")["department"],
            stage(d, "nso")["sla_days"],
        ),
        ("NSO - Ready to open", "nso", 5),
    ),
    (
        "add_task",
        {
            "flow": "store_launch",
            "stage": "bd_loi",
            "task": {
                "id": "bd_check_loi",
                "name": "Check the LOI",
                "performer": {"initiator": True},
                "form": None,
                "show": ["monthly_rent"],
            },
            "before": "bd_send_legal",
        },
        lambda d: ids(d, "bd_loi"),
        ["bd_upload_loi", "bd_check_loi", "bd_send_legal"],
    ),
    (
        "update_task",  # every value is set: a new name, the rest as get_task showed them
        {
            "task_id": "bd_review_draft",
            "name": "Review the draft site",
            "performer": {"department": "bd", "level": 2, "or_above": False},
            "form": None,
            "show": [],
        },
        lambda d: (task(d, "bd_review_draft")["name"], "outcomes" in task(d, "bd_review_draft")),
        ("Review the draft site", True),
    ),
    (
        "set_show",
        {"task_id": "bd_upload_loi", "show": ["monthly_rent", "site_name"]},
        lambda d: task(d, "bd_upload_loi")["show"],
        ["monthly_rent", "site_name"],
    ),
    (
        "set_flow_policy",
        {
            "flow": "store_launch",
            "reassign": {"by": "same_or_above", "reason_required": False},
        },
        lambda d: d["flows"][0]["reassign"],
        {"by": "same_or_above", "reason_required": False},
    ),
    (
        "set_flow_policy",  # issue 248: who a step may be escalated to by hand
        {
            "flow": "store_launch",
            "escalate_to": ["next_level", {"department": "legal", "level": 2}],
        },
        lambda d: d["flows"][0]["escalate_to"],
        ["next_level", {"department": "legal", "level": 2}],
    ),
    (
        "set_delegable",
        {"flow": "store_launch", "task": "bd_upload_loi", "delegable": False},
        lambda d: task(d, "bd_upload_loi")["delegable"],
        False,
    ),
    (
        "set_statuses",
        {
            "flow": "store_launch",
            "statuses": [{"key": "vendor_changes", "label": "Vendor requested changes"}],
        },
        lambda d: d["flows"][0]["statuses"],
        [{"key": "vendor_changes", "label": "Vendor requested changes"}],
    ),
    (
        "set_sets_status",
        {
            "target": {
                "flow": "store_launch",
                "task": "bd_upload_loi",
                "outcome": None,
                "stage": None,
                "at": None,
                "result": None,
            },
            "key": "vendor_changes",
        },
        lambda d: task(d, "bd_upload_loi")["sets_status"],
        "vendor_changes",
    ),
    (
        "set_notifications",
        {
            "flow": "store_launch",
            "rules": [{"on": "approved", "to": "initiator", "channel": "email"}],
        },
        lambda d: d["flows"][0]["notify"],
        [{"on": "approved", "to": "initiator", "channel": "email"}],
    ),
    (
        "set_performer",
        {
            "task_id": "bd_upload_loi",
            "performer": {"department": "bd", "level": 2, "or_above": False},
        },
        lambda d: task(d, "bd_upload_loi")["performer"],
        {"department": "bd", "level": 2, "or_above": False},
    ),
    (
        "move_task",
        {
            "task_id": "prj_push_nso",
            "flow": "store_launch",
            "stage": "nso",
            "before": "nso_comms",
            "into": None,
        },
        lambda d: ("prj_push_nso" in ids(d, "project"), ids(d, "nso")[:2]),
        (False, ["prj_push_nso", "nso_comms"]),
    ),
    (
        "add_lane",
        {"flow": "store_launch", "stage": "nso", "block": SIGNOFF, "steps": [new("nso_extra")]},
        lambda d: lane_ids(blk(d, SIGNOFF)),
        [["nso_signoff"], ["nso_project_signoff"], ["nso_extra"]],
    ),
    (
        "remove_lane",  # the third lane (PREP); a lane with tasks needs the owner's yes
        {"flow": "store_launch", "stage": "nso", "block": SIGNOFF, "lane": 2, "confirmed": True},
        lambda d: lane_ids(blk(d, SIGNOFF)),
        [["nso_signoff"], ["nso_project_signoff"]],
    ),
    (
        "add_decision",
        {
            "flow": "store_launch",
            "stage": "nso",
            "before": "nso_launch_ready",
            "key": "big",
            "name": "Big site?",
            "mode": "first",
            "branches": [{"label": "Big", "when": BIG, "steps": [new("nso_cfo")]}],
            "otherwise": [],
        },
        lambda d: (_nso(d)[-2]["key"], [t["id"] for t in tasks_in([_nso(d)[-2]])]),
        ("big", ["nso_cfo"]),
    ),
    (
        "update_decision",
        {
            "flow": "store_launch",
            "stage": "nso",
            "key": "big",
            "name": "Spend",
            "mode": "all",
            "branches": [
                {"label": "Large", "when": BIG, "steps": None},
                {"label": "Other", "when": {"not": BIG}, "steps": [new("nso_other")]},
            ],
            "confirmed": False,
        },
        lambda d: (
            blk(d, "big")["mode"],
            [(b["label"], [t["id"] for t in b["steps"]]) for b in blk(d, "big")["branches"]],
        ),
        ("all", [("Large", ["nso_cfo"]), ("Other", ["nso_other"])]),
    ),
    (
        "add_parallel",
        {
            "flow": "store_launch",
            "stage": "nso",
            "before": "nso_launch_ready",
            "key": "pair",
            "lanes": [[new("nso_a")], [new("nso_b")]],
        },
        lambda d: lane_ids(blk(d, "pair")),
        [["nso_a"], ["nso_b"]],
    ),
    (
        "add_for_each",
        {
            "flow": "store_launch",
            "stage": "nso",
            "before": "nso_launch_ready",
            "key": "per_store",
            "field": "stores",
            "steps": [{**new("nso_store"), "form": "nso_readiness"}],
            "order": "sequential",
            "until": {"field": "pos_ready", "op": "is_true"},
        },
        lambda d: (
            blk(d, "per_store")["for_each"],
            [t["id"] for t in blk(d, "per_store")["steps"]],
            blk(d, "per_store")["order"],
            blk(d, "per_store")["until"],
        ),
        (
            "stores",
            ["nso_store"],
            "sequential",
            {"field": "pos_ready", "op": "is_true"},
        ),
    ),
    (
        "remove_step_block",  # the block goes, its tasks stay in its place
        {
            "flow": "store_launch",
            "stage": "nso",
            "block": "pair",
            "keep_steps": True,
            "confirmed": True,
        },
        lambda d: [i.get("id", i.get("key")) for i in _nso(d)][3:5],
        ["nso_a", "nso_b"],
    ),
    (
        "remove_task",  # out of a parallel group of two: the group becomes its other task
        {"task_id": "nso_project_signoff"},
        lambda d: ids(d, "nso"),
        ["nso_comms", "nso_readiness", "nso_signoff", "nso_launch_ready"],
    ),
    (
        "set_skip_if",
        {"task_id": "nso_launch_ready", "skip_if": BIG},
        lambda d: task(d, "nso_launch_ready")["skip_if"],
        BIG,
    ),
    (
        "set_routes",
        {
            "task_id": "nso_comms",
            "routes": [{"label": "No name", "when": {"not": BIG}, "to": "nso_launch_ready"}],
        },
        lambda d: task(d, "nso_comms")["route"],
        [{"label": "No name", "when": {"not": BIG}, "to": "nso_launch_ready"}],
    ),
    (
        "set_outcomes",
        {
            "task_id": "nso_launch_ready",
            "outcomes": [
                {"id": "ready", "label": "Ready", "to": None, "comment_required": False},
                {"id": "redo", "label": "Not ready", "to": "nso_comms", "comment_required": True},
            ],
        },
        lambda d: task(d, "nso_launch_ready")["outcomes"],
        [
            {"id": "ready", "label": "Ready", "comment_required": False},
            {"id": "redo", "label": "Not ready", "to": "nso_comms", "comment_required": True},
        ],
    ),
    (
        "set_approval_chain",
        {
            "task_id": "fc_send",
            "chain": [
                {"department": "management", "level": 1, "mode": "at_least", "of": 3, "k": 2}
            ],
            "send_back_to": [],
            "allow_reject": False,
            "reject_reasons": [],
            "on_reject": "close_case",
        },
        lambda d: task(d, "fc_send")["approval"],
        {
            "chain": [
                {
                    "approver": {"department": "management", "level": 1},
                    "mode": "at_least",
                    "of": 3,
                    "k": 2,
                }
            ],
            "allow_reject": False,
            "allow_self": False,
        },
    ),
    (
        "add_document_slot",
        {"task_id": "legal_licensing", "key": "fire_noc", "label": "Fire NOC upload", **SLOT},
        lambda d: (
            d["fields"]["fire_noc"],
            d["forms"]["legal_licensing"]["sections"][-1]["rows"][-1],
        ),
        (
            {
                "type": "document",
                "label": "Fire NOC upload",
                "required": False,
                "document": {"accept": ["pdf"], "max_mb": 25, "keep_versions": True},
            },
            [{"field": "fire_noc"}],
        ),
    ),
    (
        "update_document_slot",  # null keeps a value
        {
            "key": "loi_file",
            "label": "Signed LOI (scan)",
            "accept": None,
            "max_mb": 10,
            "keep_versions": None,
            "required": None,
        },
        lambda d: d["fields"]["loi_file"],
        {
            "type": "document",
            "label": "Signed LOI (scan)",
            "required": False,
            "document": {"accept": ["pdf", "jpg", "png"], "max_mb": 10, "keep_versions": False},
        },
    ),
    (
        "remove_form",  # one nothing uses (PREP)
        {"form": "scratch"},
        lambda d: "scratch" in d["forms"],
        False,
    ),
    (
        "add_field",
        {
            "key": "gst_no",
            "type": "text",
            "label": "GST no",
            "required": False,
            "options": [],
            "template_rows": [],
            "seed_from": "",
            "validate": None,
            "visible_if": None,
            "required_if": None,
            "lookup": None,
            "options_from": None,
            "formula": "",
            "help": "",
        },
        lambda d: d["fields"]["gst_no"],
        {"type": "text", "label": "GST no", "required": False},
    ),
    (
        "update_field",
        {
            "key": "site_name",
            "label": "Site name (as on the lease)",
            "options": [],
            "required": False,
            "template_rows": [],
            "seed_from": "",
            "validate": None,
            "visible_if": None,
            "required_if": None,
            "lookup": None,
            "options_from": None,
            "formula": "",
            "help": "",
        },
        lambda d: d["fields"]["site_name"],
        {"type": "text", "label": "Site name (as on the lease)", "required": False},
    ),
    (
        "remove_field",  # hidden from new forms, its definition (and stored values) kept
        {"key": "frontage_ft"},
        lambda d: d["fields"]["frontage_ft"],
        {"type": "number", "label": "Frontage (ft)", "required": True, "hidden": True},
    ),
    (
        "arrange_form",
        {
            "form": "bd_upload_loi",
            "sections": [
                {
                    "key": "details",
                    "title": "Upload LOI",
                    "rows": [
                        [{"field": "loi_signed_on", "span": 6}, {"field": "loi_file", "span": 6}]
                    ],
                    "hidden_below_level": None,
                    "visible_to": None,
                }
            ],
        },
        lambda d: d["forms"]["bd_upload_loi"]["sections"][0]["rows"],
        [[{"field": "loi_signed_on", "span": 6}, {"field": "loi_file", "span": 6}]],
    ),
    # pages, blocks and the menu (#39)
    (
        "set_page",
        {
            "key": "openings",
            "layout": "standard",
            "department": "nso",
            "flow": "store_launch",
            "visible_to": None,
        },
        lambda d: page(d, "openings"),
        {
            "key": "openings",
            "layout": "standard",
            "department": "nso",
            "flow": "store_launch",
            "regions": {},
        },
    ),
    (
        "remove_page",  # one no menu item opens (PREP)
        {"page": "scratch"},
        lambda d: "scratch" in [p["key"] for p in d["apps"]["pages"]],
        False,
    ),
    (
        "place_block",
        {
            "page": "home",
            "region": "main",
            "block": "task_inbox",
            "props": {"scope": "team"},
            "index": None,
        },
        lambda d: page(d, "home")["regions"]["main"],
        [
            {"block": "task_inbox", "props": {"scope": "mine", "group_by": "case"}},
            {
                "block": "trend_chart",
                "props": {
                    "flow": "store_launch",
                    "measure": {"kpi": "sites_launched"},
                    "title": "Sites launched",
                },
            },
            {"block": "task_inbox", "props": {"scope": "team"}},
        ],
    ),
    (
        "update_block",
        {
            "page": "bd",
            "region": "main",
            "index": 0,
            "props": {"scope": "mine", "group_by": "none"},
        },
        lambda d: page(d, "bd")["regions"]["main"][0],
        {"block": "task_inbox", "props": {"scope": "mine", "group_by": "none"}},
    ),
    (
        "remove_block",
        {"page": "management", "region": "main", "index": 1},
        lambda d: page(d, "management")["regions"]["main"],
        [{"block": "task_inbox", "props": {"scope": "team"}}],
    ),
    (
        "set_nav",
        {
            "items": [
                {"page": "home", "label": "Home", "visible_to": ["*"]},
                {"page": "nso", "label": "Openings", "visible_to": ["nso", "management"]},
            ]
        },
        lambda d: [(n["page"], n["label"]) for n in d["apps"]["nav"]],
        [("home", "Home"), ("nso", "Openings")],
    ),
    (
        "add_nav_item",
        {"page": "bd", "label": "Pipeline", "visible_to": None, "index": 1},
        lambda d: d["apps"]["nav"][1],
        {"page": "bd", "label": "Pipeline", "visible_to": ["*"]},
    ),
    (
        "remove_nav_item",
        {"page": "nso"},
        lambda d: "nso" in [n["page"] for n in d["apps"]["nav"]],
        False,
    ),
    (
        "set_flow_controls",
        {
            "flow": "store_launch",
            "withdraw": {"who": [{"initiator": True}], "reason_required": True},
            "hold": None,
        },
        lambda d: d["flows"][0]["controls"],
        {"withdraw": {"who": [{"initiator": True}], "reason_required": True}},
    ),
    (
        "set_broadcasts",  # issue 248
        {
            "flow": "store_launch",
            "broadcasts": [
                {"key": "recheck", "label": "Re-check", "stages": ["legal"], "step": RECHECK_STEP}
            ],
        },
        lambda d: d["flows"][0]["broadcasts"],
        [
            {
                "key": "recheck",
                "label": "Re-check",
                "stages": ["legal"],
                "step": {k: v for k, v in RECHECK_STEP.items() if v is not None},
            }
        ],
    ),
    (
        "set_cleanup",  # issue 247
        {"flow": "store_launch", "stage": "bd_loi", "steps": [REFUND_STEP]},
        lambda d: stage(d, "bd_loi")["cleanup"],
        [{k: v for k, v in REFUND_STEP.items() if v is not None}],
    ),
    (
        "add_wait",
        {
            "flow": "store_launch",
            "stage": "bd_loi",
            "before": "bd_send_legal",
            "into": None,
            "id": "cool_off",
            "name": "Cooling off",
            "until": None,
            "after": "P2D",
            "event": None,
            "timeout": None,
            "on_timeout": None,
        },
        lambda d: stage(d, "bd_loi")["tasks"][1],
        {"id": "cool_off", "name": "Cooling off", "wait": {"after": "P2D"}},
    ),
    (
        "add_event",
        {
            "key": "landlord_signed",
            "label": "Landlord signed",
            "case_code_from": "case",
            "sets": [],
        },
        lambda d: d["events"],
        [
            {
                "key": "landlord_signed",
                "label": "Landlord signed",
                "case_code_from": "case",
                "sets": [],
            }
        ],
    ),
    ("load_template", {"template": "qsr"}, lambda d: d == qsr(), True),  # the draft is untouched
]

# where list_blocks places some blocks (#94's two): by layout, as `allowed_blocks` does
GOES_IN = {
    "case_header": {"case": ["header"]},
    "case_activity": {"case": ["activity"]},
    "kpi_strip": {"standard": ["hero"]},
}

# (tool, arguments, where to look in the result, what is there)
READS: list[tuple[str, Doc, Callable[[Doc], Any], Any]] = [
    (
        "get_overview",
        {},
        lambda r: (r["data"]["flows"][0]["stages"][1], r["data"]["fields"]["frontage_ft"]),
        (
            {
                "key": "bd_loi",
                "name": "BD - LOI",
                "department": "bd",
                "after": ["bd_qualification"],
                "tasks": [
                    {"id": "bd_upload_loi", "name": "Upload LOI"},
                    {"id": "bd_send_legal", "name": "Send to Legal and Finance", "flags": "out:4"},
                ],
            },
            {"type": "number", "label": "Frontage (ft)"},
        ),
    ),
    ("get_task", {"task_id": "bd_upload_loi"}, lambda r: r["data"]["show"], ["monthly_rent"]),
    (
        "get_form",
        {"form": "bd_upload_loi"},
        lambda r: (r["data"]["form"]["sections"][0]["key"], sorted(r["data"]["fields"])),
        ("details", ["loi_file", "loi_signed_on"]),
    ),
    # whole: its blocks in order, which update_block and remove_block index
    ("get_page", {"page": "home"}, lambda r: r["data"], page(matrix_retail(), "home")),
    (
        "list_field_types",
        {},
        lambda r: [(t["type"], t["v1_renders"]) for t in r["data"]],
        [(t, t in drafts.FILLABLE) for t in get_args(FieldType)],
    ),
    (
        "list_connectors",
        {},
        lambda r: list(r["data"]["connectors"]),
        ["http_post", "email", "pdf_letter"],
    ),
    (
        "list_templates",
        {},
        lambda r: [t["key"] for t in r["data"]],
        ["blank", "matrix-retail", "qsr"],
    ),
    ("validate_draft", {}, lambda r: (r["ok"], "errors" in r), (True, False)),
    ("diff_vs_live", {}, lambda r: "site_name" in r["data"]["fields"]["added"], True),
    # #226: the unit tests have no sandbox engine; CI's integration run has one, where both pass
    ("check_publish", {}, lambda r: r["ok"] or r["summary"] == tools.NO_SANDBOX, True),
    (
        "simulate_case",
        {
            "flow": "store_launch",
            "script": {"start": {}, "initiator_groups": ["bd__L1"], "steps": []},
        },
        lambda r: (
            r["summary"] == tools.NO_SANDBOX
            or [t["task"] for t in r["data"]["open_tasks"]] == ["bd_review_draft"]
        ),
        True,
    ),
    (  # no table in the template
        "get_rule_table",
        {"key": "rent_matrix"},
        lambda r: (r["ok"], r["summary"]),
        (False, "No rule table 'rent_matrix' in the draft"),
    ),
    (
        "test_condition",
        {"condition": BIG, "values": {}},
        lambda r: (r["summary"], r["data"]),
        ("Does not hold: Site name is filled (not filled: site_name)", {"holds": False}),
    ),
    (  # no table in the template: refused before the sandbox is asked
        "test_rule_table",
        {"key": "rent_matrix", "values": {}},
        lambda r: (r["ok"], r["summary"]),
        (False, "No rule table 'rent_matrix' in the draft"),
    ),
    (
        "explain_flow",
        {"flow": "store_launch"},
        lambda r: r["data"].splitlines()[:3],
        [
            "Matrix BD - Site lifecycle: started by Business development L1 or above.",
            "Stage BD - Site qualification (Business development), from the start:",
            "  - Review site draft: Business development L2",
        ],
    ),
    (
        "list_blocks",  # #37: the block manifests' names and versions; where a block goes is the
        {},  # layouts' `allowed_blocks`, as validation reads them
        lambda r: (
            {(b["name"], v) for b in r["data"] for v in b["versions"]},
            {b["name"]: b["goes_in"] for b in r["data"] if b["name"] in GOES_IN},
        ),
        (manifests("blocks"), GOES_IN),
    ),
    (
        "get_block_manifest",
        {"block": "task_inbox"},
        lambda r: (r["data"]["goes_in"], r["data"]["props"]["properties"]["scope"]["enum"]),
        ({"standard": ["main", "aside"]}, ["mine", "team"]),
    ),
    (
        "list_brand_assets",  # S3-39: what a block's `image` can name; nothing uploaded yet
        {},
        lambda r: r["data"],
        {"logo": False, "mark": False, "images": []},
    ),
    (
        "list_layouts",
        {},
        lambda r: {la["name"]: [g["key"] for g in la["regions"]] for la in r["data"]},
        {
            "case": ["header", "overview", "tasks", "activity", "documents"],
            "standard": ["hero", "main", "aside"],
        },
    ),
]

ARGS = {tool: sent(tool, args) for tool, args, *_ in EDITS + READS}
ARGS |= {  # edits that need a role the template doesn't have: test_add_update_remove_role runs them
    "update_role": sent(
        "update_role", {"role": "cfo", "name": "Chief Financial Officer", "department": None}
    ),
    "remove_role": sent("remove_role", {"role": "cfo"}),
}
DATE_RULE = {
    "key": "renewal",
    "flow": "store_launch",
    "field": "contract_end",
    "offset": "-P30D",
    "start_flow": "vendor_onboarding",
    "copy_fields": ["title"],
    "link": True,
}
ARGS |= {  # test_date_rule_tools_and_set_schedule runs them on a draft with a date field
    "add_date_rule": sent("add_date_rule", DATE_RULE),
    "update_date_rule": sent("update_date_rule", {**DATE_RULE, "offset": "P0D"}),
    "remove_date_rule": sent("remove_date_rule", {"key": "renewal"}),
    "set_schedule": sent("set_schedule", {"flow": "store_launch", "schedule": {"every": "P1M"}}),
}
EVENT = {
    "key": "landlord_signed",
    "label": "Landlord signed",
    "case_code_from": "data.case",
    "sets": [{"from": "data.title", "field": "title"}],
}
ARGS |= {  # test_event_tools_and_a_wait_for_an_event runs them (issue 244)
    "update_event": sent("update_event", {**EVENT, "label": "Signed"}),
    "remove_event": sent("remove_event", {"key": "landlord_signed"}),
}
KPI = {
    "key": "legal_days",
    "label": "Days in Legal",
    "type": "duration",
    "from": "legal",
    "to": "legal",
    "flow": "store_launch",
    "per": "month",
    "compare": None,
    "stat": "mean",
    "visible_to": ["management"],
    "scope": None,
}
ARGS |= {  # S3-41: test_kpi_tools_add_update_and_remove runs them
    "add_kpi": sent("add_kpi", KPI),
    "update_kpi": sent("update_kpi", {**KPI, "stat": "median", "compare": "previous_period"}),
    "remove_kpi": sent("remove_kpi", {"key": "legal_days"}),
    "set_kpi_scope": sent("set_kpi_scope", {"scope": "switchable"}),
}
# every key but `flow` is optional there (a key not given is unchanged): the argument checks below
# drop and mistype each key, so its row is the bare call, which the other keys' rows extend
CC_LIST = {
    "key": "cost_centres",
    "label": "Cost centres",
    "columns": [
        {"key": "name", "label": "Name", "type": "text"},
        {"key": "owner", "label": "Budget owner", "type": "text"},
    ],
}
ARGS |= {  # S3-56: test_list_tools_and_a_lookup_field runs them
    "add_list": sent("add_list", CC_LIST),
    "update_list": sent("update_list", {**CC_LIST, "label": "Cost centers"}),
}
ARGS["set_flow_policy"] = sent("set_flow_policy", {"flow": "store_launch"})
SUB_STAGE = {
    "key": "id_check",
    "name": "ID check",
    "department": "legal",
    "after": [],
    "tasks": [{"id": "kyc_id", "name": "Check", "performer": MANAGER, "form": None, "show": []}],
}
ARGS |= {  # sub-flows: test_add_use_and_remove_subflow and its neighbours run them
    "add_subflow": sent("add_subflow", {"key": "kyc", "name": "KYC", "stages": [SUB_STAGE]}),
    "update_subflow": sent("update_subflow", {"key": "kyc", "name": None, "stages": None}),
    "remove_subflow": sent("remove_subflow", {"key": "kyc"}),
    "remove_subflow_use": sent("remove_subflow_use", {"flow": "store_launch", "key": "kyc_step"}),
    "use_subflow": sent(
        "use_subflow", {"flow": "store_launch", "subflow": "kyc", "key": "kyc_step", "after": []}
    ),
}
# not in EDITS: it needs a second flow, which test_add_step_inserts_a_start_case_step adds
ARGS["add_step"] = sent(
    "add_step",
    {
        "flow": "store_launch",
        "stage": "bd_loi",
        "step": {
            "id": "open_vendor",
            "name": "Open a vendor case",
            "start_case": {"flow": "vendor_onboarding", "map": {}, "wait": False},
        },
        "before": None,
    },
)
ARGS["set_sla"] = sent(  # test_set_sla_on_a_task_and_an_approval_and_clear_it runs it
    "set_sla", {"task_id": "bd_upload_loi", "on": "task", "sla": {"due": "P2D"}}
)
# not in EDITS: removing the only flow is refused, so it has no row that applies on its own
ARGS["remove_flow"] = sent("remove_flow", {"flow": "store_launch"})
ADD_FIELD = {k: v for k, v in ARGS["add_field"].items() if k != "draft_sha256"}
# #224: a batch and an undo need a log, a flow read and the change list a vault: own tests below
ARGS["apply_batch"] = sent(
    "apply_batch",
    {
        "label": "Added a field",
        "ops": [{"tool": "add_field", "args": dict(ADD_FIELD)}],
    },
)
ARGS["get_flow"] = {"flow": "store_launch"}
ARGS["list_changes"] = {"limit": 5}
ARGS["undo_change"] = {}
ARGS["reset_draft"] = {
    "source": {"template": "blank", "client": None, "version": None},
    "confirmed": False,
    "draft_sha256": None,
}
ARGS["import_fragment"] = {
    "source": {"draft": True, "template": None, "client": None, "version": None},
    "pick": {"flow": "store_launch", "stage": None},
    "into": {"flow": "copy", "after": []},
    "prefix": "c",
    "draft_sha256": None,
}
# issue 257, last so the seeded fuzz draws the same faults for every other tool:
# test_set_calendar_sets_the_working_week runs it
CALENDAR = {"timezone": "Asia/Kolkata", "weekly_off": ["sat", "sun"], "region_field": None}
ARGS["set_calendar"] = sent("set_calendar", CALENDAR)

# Arguments the schema takes but the draft doesn't: each comes back ok=false, changing nothing.
BAD: Doc = {
    tool: sent(tool, args)
    for tool, args in {
        "get_task": {"task_id": "nope"},
        "get_form": {"form": "nope"},
        "get_page": {"page": "nope"},
        "load_template": {"template": "nope"},
        "add_department": {"key": "legal", "name": "Legal again", "levels": ["Clerk"]},
        "update_department": {"department": "nope", "name": "Nope"},
        "set_levels": {"department": "bd", "levels": []},
        "add_stage": {**ARGS["add_stage"], "after": ["nope"]},
        "set_after": {"flow": "store_launch", "stage": "launch", "after": ["nso", "nope"]},
        "add_task": {
            **ARGS["add_task"],
            "task": {**ARGS["add_task"]["task"], "id": "bd_review_draft"},
        },
        "update_task": {**ARGS["update_task"], "task_id": "nope"},
        "move_task": {**ARGS["move_task"], "stage": "nope"},
        "set_skip_if": {"task_id": "nso_comms", "skip_if": {"field": "site_name"}},
        "set_routes": {  # its buttons already say where it goes
            "task_id": "bd_review_draft",
            "routes": [{"label": "x", "when": BIG, "to": "bd_site_details"}],
        },
        "test_condition": {"condition": {"field": "nope", "op": "is_set"}, "values": {}},
        "remove_task": {"task_id": "bd_upload_loi"},  # bd_send_legal sends back to it
        "set_outcomes": {
            "task_id": "bd_send_legal",
            "outcomes": [{"id": "x", "label": "X", "to": "nope", "comment_required": False}],
        },
        "set_approval_chain": {
            **ARGS["set_approval_chain"],
            "chain": [{"department": "nope", "level": 1, "mode": "one", "of": 1, "k": 1}],
        },
        "add_document_slot": {**ARGS["add_document_slot"], "task_id": "bd_review_draft"},
        "add_field": {**ARGS["add_field"], "key": "site_name"},  # taken
        "update_field": {**ARGS["update_field"], "key": "nope"},
        "remove_field": {"key": "nope"},
        "arrange_form": {
            "form": "bd_upload_loi",
            "sections": [
                {
                    "key": "x",
                    "title": "X",
                    "rows": [[{"field": "nope", "span": 12}]],
                    "hidden_below_level": None,
                    "visible_to": None,
                }
            ],
        },
        "get_block_manifest": {"block": "nope"},
        "set_page": {**ARGS["set_page"], "layout": "case", "flow": None},  # case needs a flow
        "place_block": {**ARGS["place_block"], "region": "sidebar"},  # standard has none
        "update_block": {**ARGS["update_block"], "props": {"scope": "all"}},
        "remove_block": {**ARGS["remove_block"], "index": 2},
        "add_flow": {**ARGS["add_flow"], "key": "store_launch"},  # taken
        "update_flow": {**ARGS["update_flow"], "flow": "nope"},
        "set_flow_start": {**ARGS["set_flow_start"], "flow": "nope"},
        "remove_flow": {"flow": "nope"},
        "set_nav": {"items": [{"page": "nope", "label": "Nope", "visible_to": ["*"]}]},
        "update_stage": {**ARGS["update_stage"], "stage": "nope"},
        "remove_stage": {"flow": "store_launch", "stage": "bd_qualification"},  # bd_loi follows
        "remove_department": {"key": "bd"},
        "set_show": {**ARGS["set_show"], "task_id": "nope"},
        "set_performer": {**ARGS["set_performer"], "task_id": "nope"},
        "add_nav_item": {**ARGS["add_nav_item"], "index": 99},
        "remove_nav_item": {"page": "nope"},
        "update_document_slot": {**ARGS["update_document_slot"], "key": "site_name"},  # text
        "remove_form": {"form": "start"},
        "remove_page": {"page": "bd"},
        "renumber_levels": {**ARGS["renumber_levels"], "mapping": [{"from_n": 9, "to_n": 1}]},
    }.items()
}


def bad_calls() -> Iterator[tuple[str, Any]]:
    """Every tool with each argument missing, each of the wrong type, an extra one (a client id),
    and its BAD row; plus a tool that doesn't exist."""
    for tool, args in ARGS.items():
        for key in args:
            yield tool, {k: v for k, v in args.items() if k != key}
            # an int (a day count, a position) takes any whole number: swap it for a string
            yield tool, {**args, key: "zz" if isinstance(args[key], int) else 12345}
        yield tool, {**args, "client_id": str(uuid.uuid4())}
        yield tool, None
        if tool in BAD:
            yield tool, BAD[tool]
    yield "publish", {}


def nodes(value: Any) -> Iterator[tuple[Any, Any]]:
    """(container, key or index) of every value inside `value`."""
    if isinstance(value, dict | list):
        for k, v in value.items() if isinstance(value, dict) else enumerate(value):
            yield value, k
            yield from nodes(v)


def malformed(rng: random.Random, args: Doc) -> Doc:
    """`args` with one to three random faults, each of which a tool's schema refuses wherever it
    lands: a property dropped (all are required) or added (none is allowed), or a value swapped
    for a fraction, a list of one or an object, which no property takes in its place. A block's
    `props` are all optional: they get no drop, and its manifest refuses the rest."""
    args = copy.deepcopy(args)
    for _ in range(rng.randint(1, 3)):
        inside = list(nodes(args))
        objects = [args, *(c[k] for c, k in inside if isinstance(c[k], dict))]
        target, fault = rng.choice(objects), rng.choice(["drop", "add", "swap"])
        props = any(
            target is c[k] for c, k in inside if k in ("props", "sla", "table")
        )  # free-form, all optional (a rule table's `hit` too: the draft's validation checks it)
        if fault == "drop" and not props and (own := [k for k in target if not k.startswith("zz")]):
            del target[rng.choice(own)]  # never an added one: that would undo a fault
        elif fault == "swap" and inside:
            c, k = rng.choice(inside)
            fraction = 0.25 + rng.random() / 2
            c[k] = rng.choice([fraction, [fraction], {"zz": fraction}])
        else:
            target[f"zz_{rng.randrange(100)}"] = rng.random()
    return args


async def agent(ctx: Any, author: uuid.UUID, calls: Any) -> list[Doc]:
    """Runs `calls` the way the agent does: it reads the draft first, and an edit's READ becomes
    the `draft_sha256` its last read or edit returned."""
    # a cut read gives no sha (the agent hasn't seen the whole draft): its edits then name none
    sha = (await tools.call(ctx, author, "get_overview", {})).get("draft_sha256")
    results = []
    for tool, args in calls:
        if isinstance(args, dict) and args.get("draft_sha256") == READ:
            args = {**args, "draft_sha256": sha}
        result = await tools.call(ctx, author, tool, args)
        sha = result.get("draft_sha256", sha)
        results.append(result)
    return results


# --- unit: the vault's draft row and log in memory ----------------------------------------------


def sha(doc: Doc) -> str:
    """The test's stand-in for the vault's sha256 over jsonb's text."""
    return hashlib.sha256(canonical(doc).encode()).hexdigest()


class FakeDb:
    """The vault engine: transactions that hold nothing (the draft's reads and writes are
    patched in `held`)."""

    def __init__(self) -> None:
        self.levels: list[int] = []  # the level of each membership of the department asked for

    @asynccontextmanager
    async def begin(self) -> AsyncIterator[None]:
        yield None

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[SimpleNamespace]:
        async def execute(*_: Any) -> list[tuple[int]]:
            return [(n,) for n in self.levels]

        yield SimpleNamespace(execute=execute)


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """`drafts.apply_change` runs as it is, on a draft and log kept here."""
    state = SimpleNamespace(
        doc=matrix_retail(), log=[], open={}, tasks={}
    )  # open: process key -> cases; tasks: candidate group -> open tasks

    async def count_instances(key: str) -> int:
        return state.open.get(key, 0)

    async def all_tasks(query: Doc) -> list[Doc]:
        return [{}] * state.tasks.get(query["candidateGroups"][0], 0)

    state.ctx = SimpleNamespace(
        db=FakeDb(),
        client=SimpleNamespace(slug="held"),
        sources=None,
        operaton=SimpleNamespace(count_instances=count_instances, all_tasks=all_tasks),
    )

    async def draft(_conn: Any, *, lock: bool = False) -> Doc:
        return state.doc

    async def read(_conn: Any) -> tuple[Doc, str]:
        return state.doc, sha(state.doc)

    async def log(_conn: Any, after: Doc, change: Doc) -> SimpleNamespace:
        state.doc = after
        state.log.append(change)
        return SimpleNamespace(**change, id=len(state.log), after_sha256=sha(after))

    async def none(_conn: Any) -> None:
        return None

    async def unpublished(_conn: Any) -> list[Doc]:
        return []

    async def undecided(_conn: Any) -> dict[Any, Any]:
        return {}

    async def listed(_conn: Any) -> list[connections.ConnectionOut]:
        at = {"host": "erp.example.com", "secret_kind": "hmac", "set_at": None}
        return [connections.ConnectionOut(key="erp", used_by=["Vendor"], **at)]

    monkeypatch.setattr(connections, "listed", listed)
    monkeypatch.setattr(drafts, "_draft", draft)
    monkeypatch.setattr(drafts, "read", read)
    monkeypatch.setattr(drafts, "_log", log)
    monkeypatch.setattr(releases, "active_release", none)
    monkeypatch.setattr(releases, "published_fields", unpublished)
    monkeypatch.setattr(decisions, "load", undecided)  # validate's migration decisions (#66)
    return state


def call(state: SimpleNamespace, tool: str, args: Any) -> Doc:
    """One call after a read, as the agent makes it."""
    [result] = asyncio.run(agent(state.ctx, OWNER, [(tool, args)]))
    return result


@pytest.mark.parametrize(("tool", "args", "look", "want"), EDITS, ids=[e[0] for e in EDITS])
def test_each_edit_applies_its_patch_and_logs_its_tool(
    held: SimpleNamespace, tool: str, args: Doc, look: Callable[[Doc], Any], want: Any
) -> None:
    PREP.get(tool, lambda _: None)(held.doc)
    result = call(held, tool, sent(tool, args))
    assert result["ok"], result
    assert look(held.doc) == want
    assert [(c["tool"], c["summary"], c["author_owner_id"]) for c in held.log] == [
        (tool, result["summary"], OWNER)
    ]
    assert result["draft_sha256"] == sha(held.doc)


@pytest.mark.parametrize(("tool", "args", "look", "want"), READS, ids=[r[0] for r in READS])
def test_each_read_answers_from_the_draft_and_changes_nothing(
    held: SimpleNamespace, tool: str, args: Doc, look: Callable[[Doc], Any], want: Any
) -> None:
    result = call(held, tool, args)
    assert look(result) == want
    assert held.doc == matrix_retail() and held.log == []


def edits() -> list[tuple[str, Doc]]:
    """Every edit but load_template (an untouched draft only) and those with a PREP, in the
    table's order."""
    skip = {"load_template", *PREP}
    return [(tool, sent(tool, args)) for tool, args, *_ in EDITS if tool not in skip]


def fold() -> Doc:
    """The Matrix Retail draft after `edits()`, worked out from the patch builders alone."""
    doc = matrix_retail()
    for tool, args in edits():
        t = tools.TOOLS[tool]
        assert t.edit is not None
        doc, _ = drafts.patched(doc, t.edit(doc, t.args.model_validate(args)))
    return doc


def test_the_edits_add_up_one_after_another(held: SimpleNamespace) -> None:
    assert all(r["ok"] for r in asyncio.run(agent(held.ctx, OWNER, edits())))
    assert [c["tool"] for c in held.log] == [tool for tool, _ in edits()]
    assert canonical(held.doc) == canonical(fold())


def test_bad_arguments_come_back_as_errors_and_change_nothing(held: SimpleNamespace) -> None:
    for tool, args in bad_calls():
        result = call(held, tool, args)
        assert result["ok"] is False and result["summary"], (tool, args, result)
    assert held.doc == matrix_retail() and held.log == []


def test_random_malformed_arguments_come_back_as_errors_and_change_nothing(
    held: SimpleNamespace,
) -> None:
    rng = random.Random(36)  # seeded: a failing case names itself and comes back on a rerun
    for tool, args in ARGS.items():
        for _ in range(20):
            bad = malformed(rng, args)
            result = call(held, tool, bad)
            assert result["ok"] is False and result["summary"], (tool, bad, result)
    assert held.doc == matrix_retail() and held.log == []


def test_a_bad_argument_comes_back_with_its_path(held: SimpleNamespace) -> None:
    args = {**ARGS["add_task"], "task": {**ARGS["add_task"]["task"], "performer": {"level": 1}}}
    result = call(held, "add_task", args)
    assert result["ok"] is False
    assert "task.performer.department" in [e["path"] for e in result["errors"]]
    draft = call(held, "set_after", BAD["set_after"])
    assert draft["errors"] == [
        {
            "path": "flows[0].stages[8].after[1]",
            "message": "unknown stage 'nope' in flow 'store_launch'",
        }
    ]


def test_add_update_remove_role(held: SimpleNamespace) -> None:
    roles = lambda: held.doc["org"].get("roles")  # noqa: E731
    assert call(held, "add_role", ARGS["add_role"])["summary"] == "Added role: CFO"
    again = call(held, "add_role", ARGS["add_role"])
    assert again["ok"] is False and "already exists" in again["summary"]
    changed = call(held, "update_role", {**ARGS["update_role"], "department": "legal"})
    assert changed["summary"] == "Updated role: cfo"
    assert roles() == [{"key": "cfo", "name": "Chief Financial Officer", "department": "legal"}]
    call(held, "update_role", ARGS["update_role"])  # a null department removes it
    assert roles() == [{"key": "cfo", "name": "Chief Financial Officer"}]
    assert call(held, "remove_role", ARGS["remove_role"])["summary"] == "Removed role: cfo"
    assert roles() == []
    assert call(held, "remove_role", ARGS["remove_role"])["ok"] is False  # gone


def _cfo_signs(held: SimpleNamespace) -> None:
    call(held, "add_role", ARGS["add_role"])
    task = {**ARGS["update_task"], "task_id": "bd_review_draft", "performer": {"role": "cfo"}}
    assert call(held, "update_task", task)["ok"]


def test_remove_role_refused_while_used_names_the_uses(held: SimpleNamespace) -> None:
    _cfo_signs(held)
    result = call(held, "remove_role", ARGS["remove_role"])
    assert result["ok"] is False
    assert result["summary"] == "Role 'cfo' is used by: task bd_review_draft"
    assert [r["key"] for r in held.doc["org"]["roles"]] == ["cfo"]


def test_overview_lists_roles_and_their_uses(held: SimpleNamespace) -> None:
    assert call(held, "get_overview", {})["data"]["roles"] == []
    _cfo_signs(held)
    roles = call(held, "get_overview", {})["data"]["roles"]
    assert roles == [
        {"key": "cfo", "name": "CFO", "department": "bd", "used_by": ["task bd_review_draft"]}
    ]


def test_set_outcomes_refuses_one_id_twice(held: SimpleNamespace) -> None:
    # both would compile to the same XOR condition, so the second could never be taken
    outcomes = [
        {"id": "ready", "label": "Ready", "to": None, "comment_required": False},
        {"id": "ready", "label": "Not ready", "to": "nso_comms", "comment_required": True},
    ]
    args = sent("set_outcomes", {"task_id": "nso_launch_ready", "outcomes": outcomes})
    result = call(held, "set_outcomes", args)
    assert result["ok"] is False
    assert [e["message"] for e in result["errors"]] == ["duplicate outcome id 'ready'"]
    assert held.doc == matrix_retail() and held.log == []


def test_update_field_never_changes_a_key(held: SimpleNamespace) -> None:
    renamed = call(held, "update_field", {**ARGS["update_field"], "new_key": "site_title"})
    created = call(held, "update_field", {**ARGS["update_field"], "key": "site_title"})
    assert renamed["ok"] is False and created["ok"] is False
    assert held.doc == matrix_retail() and held.log == []


@pytest.mark.usefixtures("address_unfillable")
def test_a_required_field_the_app_cant_fill_is_refused_on_a_form_and_an_optional_one_isnt(
    held: SimpleNamespace,
) -> None:
    address = {
        "key": "shop_address",
        "type": "address",
        "label": "Shop address",
        "options": [],
        "template_rows": [],
        "seed_from": "",
        "validate": None,
        "visible_if": None,
        "required_if": None,
        "lookup": None,
        "options_from": None,
        "formula": "",
        "help": "",
    }
    section = ARGS["arrange_form"]["sections"][0]
    rows = [*section["rows"], [{"field": "shop_address", "span": 12}]]
    placed = {**ARGS["arrange_form"], "sections": [{**section, "rows": rows}]}
    assert call(held, "add_field", sent("add_field", {**address, "required": True}))["ok"]
    refused = call(held, "arrange_form", placed)
    assert refused["ok"] is False
    assert refused["errors"] == [
        {
            "path": "forms.bd_upload_loi.sections[0].rows[1][0].field",
            "message": CANT_FILL[1],
        }
    ]
    optional = {**ARGS["update_field"], "key": "shop_address", "label": "Shop address"}
    assert call(held, "update_field", optional)["ok"]
    assert call(held, "arrange_form", placed)["ok"]
    assert [c["tool"] for c in held.log] == ["add_field", "update_field", "arrange_form"]


@pytest.mark.usefixtures("address_unfillable")
def test_validate_lists_a_field_the_app_cant_fill_written_outside_the_log(
    held: SimpleNamespace,
) -> None:
    held.doc = jsonpatch.apply_patch(matrix_retail(), SHOP_ADDRESS)
    problems = asyncio.run(drafts.validate_draft(held.ctx))
    assert [(e.path, e.message) for e in problems] == [CANT_FILL]


def test_update_task_sets_every_value_so_a_form_or_shown_fields_can_be_cleared(
    held: SimpleNamespace,
) -> None:
    upload = task(matrix_retail(), "bd_upload_loi")
    args = {**ARGS["update_task"], "task_id": "bd_upload_loi", "name": upload["name"]}
    cleared = {**args, "performer": upload["performer"], "form": None, "show": []}
    patch = tools.update_task(matrix_retail(), tools.TaskChanges.model_validate(cleared))
    at = "/flows/0/stages/1/tasks/0"
    assert [p for p in patch if p["op"] == "remove"] == [
        {"op": "remove", "path": f"{at}/form"},
        {"op": "remove", "path": f"{at}/show"},
    ]
    assert call(held, "update_task", {**cleared, "form": "bd_upload_loi"})["ok"]
    assert task(held.doc, "bd_upload_loi") == {k: v for k, v in upload.items() if k != "show"}


def test_load_template_only_replaces_an_untouched_draft(held: SimpleNamespace) -> None:
    assert call(held, "load_template", sent("load_template", {"template": "matrix-retail"})) == {
        "ok": True,
        "summary": "Nothing changed",
        "draft_sha256": sha(matrix_retail()),
    }
    assert call(held, "add_field", ARGS["add_field"])["ok"]
    refused = call(held, "load_template", sent("load_template", {"template": "qsr"}))
    assert refused["ok"] is False and "unchanged template" in refused["summary"]
    assert [c["tool"] for c in held.log] == ["add_field"]


def test_set_sla_on_a_task_and_an_approval_and_clear_it(held: SimpleNamespace) -> None:
    sla = {"due": "P2D", "remind": ["PT4H"], "on_breach": {"after": "P3D", "do": "close_case"}}
    done = call(held, "set_sla", {**ARGS["set_sla"], "sla": sla})
    assert done["ok"] and done["summary"] == "SLA set on bd_upload_loi"
    assert task(held.doc, "bd_upload_loi")["sla"] == sla
    briefs = [
        b
        for st in tools.overview(held.doc)["flows"][0]["stages"]
        for b in st["tasks"]
        if b.get("id") == "bd_upload_loi"
    ]
    assert "sla" in briefs[0]["flags"].split(",")
    # an approval step: a task without an approval has none to put an SLA on
    on_approval = {**ARGS["set_sla"], "task_id": "fc_send", "on": "approval"}
    refused = call(held, "set_sla", {**on_approval, "sla": {"due": "P1D"}})
    assert refused["ok"] is False and "Task fc_send has no approval" in refused["summary"]
    assert call(held, "set_approval_chain", ARGS["set_approval_chain"])["ok"]
    breach = {"due": "P1D", "on_breach": {"after": "P2D", "do": "approve"}}
    assert call(held, "set_sla", {**on_approval, "sla": breach})["ok"]
    assert task(held.doc, "fc_send")["approval"]["sla"] == breach
    # replacing the chain keeps the approval's SLA; a task's own breach can't reject
    assert call(held, "set_approval_chain", ARGS["set_approval_chain"])["ok"]
    assert task(held.doc, "fc_send")["approval"]["sla"] == breach
    bad = {"due": "P1D", "on_breach": {"after": "P2D", "do": "reject"}}
    assert call(held, "set_sla", {**ARGS["set_sla"], "sla": bad})["ok"] is False
    # null clears each, and clearing again changes nothing
    for args in (ARGS["set_sla"], on_approval):
        cleared = call(held, "set_sla", {**args, "sla": None})
        assert cleared["ok"] and cleared["summary"] == f"SLA cleared on {args['task_id']}"
    assert "sla" not in task(held.doc, "bd_upload_loi")
    assert "sla" not in task(held.doc, "fc_send")["approval"]
    assert call(held, "set_sla", {**ARGS["set_sla"], "sla": None})["summary"] == "Nothing changed"


def test_an_empty_approval_chain_removes_the_approval(held: SimpleNamespace) -> None:
    assert call(held, "set_approval_chain", ARGS["set_approval_chain"])["ok"]
    none = {**ARGS["set_approval_chain"], "chain": []}
    assert call(held, "set_approval_chain", none)["ok"]
    assert "approval" not in task(held.doc, "fc_send")
    assert call(held, "set_approval_chain", none)["summary"] == "Nothing changed"


def test_set_approval_chain_keeps_what_it_cannot_say(held: SimpleNamespace) -> None:
    """#217: allow_self stays; steps it can't write (a condition, a relative approver) refuse."""
    t = task(held.doc, "fc_send")
    t["approval"] = {"chain": [{"approver": {"department": "bd", "level": 1}}], "allow_self": True}
    assert call(held, "set_approval_chain", ARGS["set_approval_chain"])["ok"]
    assert task(held.doc, "fc_send")["approval"]["allow_self"] is True
    task(held.doc, "fc_send")["approval"]["chain"] = [
        {"approver": {"relative": "initiator", "up": 1}}
    ]
    result = call(held, "set_approval_chain", ARGS["set_approval_chain"])
    assert not result["ok"] and "relative" in str(result), result


def test_an_edit_made_on_a_read_older_than_the_draft_is_refused(held: SimpleNamespace) -> None:
    def read() -> str:
        return call(held, "get_task", {"task_id": "bd_upload_loi"})["draft_sha256"]

    def update_field(seen: str) -> Doc:
        return call(held, "update_field", {**ARGS["update_field"], "draft_sha256": seen})

    before = read()
    # a person changes the draft in the console after the agent read it
    asyncio.run(drafts.apply_change(held.ctx, OWNER, "set_theme", CHANGES[2], "Accent: copper"))
    assert update_field(before) == {"ok": False, "summary": drafts.STALE}
    assert [c["tool"] for c in held.log] == ["set_theme"]
    after = read()
    done = update_field(after)
    assert done["ok"] and done["draft_sha256"] == sha(held.doc) != after != before
    assert [c["tool"] for c in held.log] == ["set_theme", "update_field"]


def test_a_long_result_is_cut_and_says_so(
    held: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert "truncated" not in call(held, "get_overview", {})  # the Matrix Retail draft fits
    monkeypatch.setattr(tools, "MAX_DATA", 100)
    monkeypatch.setattr(tools, "MAX_ERRORS", 2)
    overview = call(held, "get_overview", {})
    assert overview["truncated"] is True
    assert overview["data"] == json.dumps(tools.overview(matrix_retail()))[:100]
    assert "draft_sha256" not in overview  # no edit may build on a read it couldn't see whole
    assert overview["summary"].endswith("(cut: read the parts with get_task, get_form or get_page)")
    empty = call(held, "add_field", sent("add_field", {}))  # five arguments missing
    assert empty["truncated"] is True and len(empty["errors"]) == 2


# Anthropic's structured-output limits, summed over every strict schema in one request
# ("Schema complexity limits"; past any of them the request is a 400):
# https://platform.claude.com/docs/en/build-with-claude/structured-outputs
STRICT_TOOLS, UNION_PARAMETERS, OPTIONAL_PARAMETERS = 20, 16, 24


def schemas(node: Any) -> Iterator[Doc]:
    """Every object schema inside a JSON Schema, `$defs` included."""
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield node
        for value in node.values():
            yield from schemas(value)
    elif isinstance(node, list):
        for value in node:
            yield from schemas(value)


def test_the_strict_tools_fit_the_api_limits() -> None:
    strict = [d for d in tools.definitions() if d["strict"]]
    parameters = [  # every property of every object, nested ones and `$defs` included
        (p, name in o.get("required", []))
        for d in strict
        for o in schemas(d["input_schema"])
        for name, p in o.get("properties", {}).items()
    ]
    unions = [p for p, _ in parameters if "anyOf" in p or isinstance(p.get("type"), list)]
    optional = [p for p, required in parameters if not required]
    assert len(strict) <= STRICT_TOOLS, len(strict)
    assert len(unions) <= UNION_PARAMETERS, len(unions)
    assert len(optional) <= OPTIONAL_PARAMETERS, len(optional)


def test_every_tool_schema_is_strict_and_names_no_client_or_tenant() -> None:
    definitions = tools.definitions()
    assert [d["name"] for d in definitions] == list(tools.TOOLS)
    assert sorted(tools.TOOLS) == sorted(ARGS)  # a row per tool, and no tool beyond the spec
    for d in definitions:
        objects = list(schemas(d["input_schema"]))
        # a block's props: free-form here, checked against its manifest when the draft validates
        free = [o for o in objects if o["additionalProperties"] is not False]
        # the edits are strict but those with props, which a strict schema can't hold, and those
        # added since the cap (`strict=False`); reads and checks aren't, to stay inside the limits
        t = tools.TOOLS[d["name"]]
        assert d["strict"] is (t.edit is not None and t.strict) and d["description"]
        assert not t.strict or not free
        assert objects[0] is d["input_schema"]
        for schema in objects:
            properties = schema.get("properties", {})
            assert schema["additionalProperties"] is False or not properties, d["name"]
            if d["name"] != "set_flow_policy":  # its keys are optional, as it says
                assert sorted(schema.get("required", [])) == sorted(properties), d["name"]
            # reset_draft and import_fragment name the client they read a release from (#227), never
            # the one they edit: that is the console's or the MCP's `client_id`
            reads = d["name"] in ("reset_draft", "import_fragment")
            assert not [p for p in properties if "tenant" in p or ("client" in p and not reads)]
    # keywords strict tool schemas don't take: the draft's validation checks these instead
    assert not re.search(
        r'"(minLength|maxLength|minimum|maximum|pattern)":',
        json.dumps([d for d in definitions if d["strict"]]),  # #224's bounds are not strict
    )


def test_v1_renders_exactly_what_zm_forms_draws() -> None:
    drawn = set(re.findall(r'case "(\w+)":', ZM_FORM.read_text()))
    assert drawn == drafts.V1_RENDERS
    assert drawn < set(get_args(FieldType))


# --- integration: the pilot vault --------------------------------------------------------------


def run(c: Clients, *calls: tuple[str, Any]) -> list[Doc]:
    async def go() -> list[Doc]:
        async with Stack(c) as stack:
            return await agent(await stack.ctx("pilot"), c.owner, calls)

    return asyncio.run(go())


@pytest.mark.integration
def test_every_edit_lands_in_the_vault_logged_with_its_tool(pilot: Clients) -> None:  # noqa: F811
    results = run(pilot, *edits())
    assert all(r["ok"] for r in results), results
    log = vault_sql(
        "pilot", "select tool, summary, after_sha256 from app.draft_changes order by id"
    )
    [(draft,)] = vault_sql("pilot", "select workflow from app.drafts")
    assert log == [
        (tool, r["summary"], r["draft_sha256"])
        for (tool, _), r in zip(edits(), results, strict=True)
    ]
    assert canonical(draft) == canonical(fold())


@pytest.mark.integration
def test_bad_arguments_leave_the_vault_draft_as_it_was(pilot: Clients) -> None:  # noqa: F811
    [first] = run(pilot, ("add_field", ARGS["add_field"]))
    results = run(pilot, *bad_calls())
    assert first["ok"] and not [r for r in results if r["ok"]]
    [(logged,)] = vault_sql("pilot", "select after_sha256 from app.draft_changes")  # still one
    [(now,)] = vault_sql("pilot", f"select {drafts._DRAFT_SHA}")
    assert now == logged


@pytest.mark.integration
def test_reads_answer_from_the_vault(pilot: Clients) -> None:  # noqa: F811
    results = run(pilot, *[(tool, args) for tool, args, *_ in READS])
    for (tool, _, look, want), result in zip(READS, results, strict=True):
        assert look(result) == want, tool
    assert vault_sql("pilot", "select count(*) from app.draft_changes") == [(0,)]
    [(now,)] = vault_sql("pilot", f"select {drafts._DRAFT_SHA}")
    assert results[0]["draft_sha256"] == now


@pytest.mark.integration
def test_an_edit_on_a_stale_read_is_refused_in_the_vault(pilot: Clients) -> None:  # noqa: F811
    async def go() -> tuple[Doc, Doc]:
        async with Stack(pilot) as stack:
            ctx = await stack.ctx("pilot")
            read = await tools.call(ctx, pilot.owner, "get_task", {"task_id": "bd_upload_loi"})
            await drafts.apply_change(ctx, pilot.owner, "set_theme", CHANGES[2], "Accent: copper")
            stale = {**ARGS["update_field"], "draft_sha256": read["draft_sha256"]}
            return read, await tools.call(ctx, pilot.owner, "update_field", stale)

    read, refused = asyncio.run(go())
    assert refused == {"ok": False, "summary": drafts.STALE}
    [(tool, logged)] = vault_sql("pilot", "select tool, after_sha256 from app.draft_changes")
    assert tool == "set_theme" and logged != read["draft_sha256"]


@pytest.mark.integration
def test_load_template_replaces_the_seeded_draft_but_not_one_with_work_in_it(
    pilot: Clients,  # noqa: F811
) -> None:
    loaded, added, refused = run(
        pilot,
        # the draft round-tripped jsonb: still the template
        ("load_template", sent("load_template", {"template": "qsr"})),
        ("add_field", ARGS["add_field"]),
        ("load_template", sent("load_template", {"template": "matrix-retail"})),
    )
    assert loaded["ok"] and added["ok"] and not refused["ok"]
    assert vault_sql("pilot", "select tool from app.draft_changes order by id") == [
        ("load_template",),
        ("add_field",),
    ]


def test_renaming_levels_keeps_their_scope_unless_one_is_sent() -> None:
    """#56: a rename sends `scope: null`, which must not drop Legal L1's `own`."""
    doc = matrix_retail()
    patch = tools.set_levels(
        doc,
        tools.Levels.model_validate(
            {
                "draft_sha256": "x",
                "department": "legal",
                "levels": [
                    {"name": "Counsel", "scope": None},
                    {"name": "Senior counsel", "scope": "all"},
                ],
            }
        ),
    )
    assert patch[0]["value"] == [
        {"n": 1, "name": "Counsel", "scope": "own"},
        {"n": 2, "name": "Senior counsel"},
    ]


def test_set_approval_chain_takes_send_back_choices_and_reject_reasons() -> None:
    """#52: one target stays a string (plain Send back); several are the approver's choice."""
    doc = matrix_retail()
    args = {
        "draft_sha256": "x",
        "task_id": "fc_send",
        "chain": [{"department": "management", "level": 1, "mode": "one", "of": 1, "k": 1}],
        "allow_reject": True,
        "reject_reasons": [{"id": "budget", "label": "Over budget"}],
        "on_reject": "close_case",
    }
    one = tools.set_approval_chain(
        doc, tools.ApprovalChain.model_validate({**args, "send_back_to": ["fc_send"]})
    )
    assert one[0]["value"]["send_back_to"] == "fc_send"
    assert one[0]["value"]["reject_reasons"] == [{"id": "budget", "label": "Over budget"}]
    several = tools.set_approval_chain(
        doc, tools.ApprovalChain.model_validate({**args, "send_back_to": ["fc_send", "fc_actuals"]})
    )
    assert several[0]["value"]["send_back_to"] == ["fc_send", "fc_actuals"]
    assert "on_reject" not in several[0]["value"]  # close_case: the default, left out


def test_set_approval_chain_says_what_a_reject_does() -> None:
    """Issue 216: end_stage as it is, a task id as a rework loop `{to}`."""
    doc = matrix_retail()
    args = {
        "draft_sha256": "x",
        "task_id": "fc_send",
        "chain": [{"department": "management", "level": 1, "mode": "one", "of": 1, "k": 1}],
        "send_back_to": [],
        "allow_reject": True,
        "reject_reasons": [],
    }
    for on_reject, stored in (("end_stage", "end_stage"), ("fc_send", {"to": "fc_send"})):
        a = tools.ApprovalChain.model_validate({**args, "on_reject": on_reject})
        assert tools.set_approval_chain(doc, a)[0]["value"]["on_reject"] == stored


def test_update_stage_sets_and_removes_run_if(held: SimpleNamespace) -> None:
    """Issue 216: a rule (as `_rule` normalises it) on the stage; `{}` removes it."""
    flow = held.doc["flows"][0]
    stage, before = flow["stages"][1]["key"], flow["stages"][0]["key"]
    rule = {"stage": before, "is": "completed"}
    args = {
        "flow": flow["key"],
        "stage": stage,
        "name": None,
        "department": None,
        "sla_days": None,
        "short": None,
        "icon": None,
        "run_if": rule,
    }
    result = call(held, "update_stage", sent("update_stage", args))
    assert result["ok"], result
    assert held.doc["flows"][0]["stages"][1]["run_if"] == rule
    result = call(held, "update_stage", sent("update_stage", {**args, "run_if": {}}))
    assert result["ok"], result
    assert "run_if" not in held.doc["flows"][0]["stages"][1]


def test_update_stage_sets_and_removes_short_and_icon(held: SimpleNamespace) -> None:
    """S3-40: the case cards' stage strip shows a stage's `short` and `icon`; "" removes them."""
    args = {
        "flow": "store_launch",
        "stage": "nso",
        "name": None,
        "department": None,
        "sla_days": None,
        "short": "NSO",
        "icon": "rocket",
        "run_if": None,
    }
    result = call(held, "update_stage", sent("update_stage", args))
    assert result["ok"], result
    assert (stage(held.doc, "nso")["short"], stage(held.doc, "nso")["icon"]) == ("NSO", "rocket")
    result = call(held, "update_stage", sent("update_stage", {**args, "short": "", "icon": ""}))
    assert result["ok"], result
    assert "short" not in stage(held.doc, "nso") and "icon" not in stage(held.doc, "nso")
    # the schema bounds them: a long short name or an unknown icon fails validation
    for bad in ({"short": "Ready to open!"}, {"icon": "unicorn"}):
        refused = call(held, "update_stage", sent("update_stage", {**args, **bad}))
        assert refused["ok"] is False, bad


def test_set_approval_chain_refuses_a_reason_option_would_refuse() -> None:
    """The strict schema can't bound a reason's id: the edit does, before any patch."""
    from zm_api.errors import UnprocessableContent

    args = {
        "on_reject": "close_case",
        "draft_sha256": "x",
        "task_id": "fc_send",
        "chain": [{"department": "management", "level": 1, "mode": "one", "of": 1, "k": 1}],
        "send_back_to": [],
        "allow_reject": True,
        "reject_reasons": [{"id": "", "label": "No id"}],
    }
    with pytest.raises(UnprocessableContent, match="id of 1-80"):
        tools.set_approval_chain(matrix_retail(), tools.ApprovalChain.model_validate(args))


# --- #225: structural edits and the dogfood footguns ----------------------------------------------

NEW_TOOLS = [
    "update_stage",
    "remove_stage",
    "remove_department",
    "set_show",
    "set_skip_if",
    "set_routes",
    "set_performer",
    "add_nav_item",
    "remove_nav_item",
    "update_document_slot",
    "remove_form",
    "remove_page",
    "renumber_levels",
    "set_statuses",
    "set_sets_status",
    "set_notifications",
    "add_kpi",
    "update_kpi",
    "remove_kpi",
    "set_kpi_scope",
    "set_broadcasts",
]


def refused(state: SimpleNamespace, tool: str, args: Doc) -> str:
    """The summary of a call that comes back ok=false, the draft as it was."""
    before, logged = copy.deepcopy(state.doc), len(state.log)
    result = call(state, tool, sent(tool, args))
    assert result["ok"] is False, result
    assert state.doc == before and len(state.log) == logged
    return result["summary"]


def test_new_tools_are_not_strict() -> None:
    by_name = {d["name"]: d for d in tools.definitions()}
    assert all(by_name[n]["strict"] is False and not tools.TOOLS[n].strict for n in NEW_TOOLS)
    assert all(tools.TOOLS[n].edit is not None for n in NEW_TOOLS)
    assert sum(d["strict"] for d in by_name.values()) <= STRICT_TOOLS


def test_remove_stage_is_refused_naming_the_stage_after_it(held: SimpleNamespace) -> None:
    said = refused(held, "remove_stage", {"flow": "store_launch", "stage": "legal"})
    assert "stage 'design' runs after it" in said


def test_remove_stage_is_refused_while_a_task_shows_a_field_only_it_collects(
    held: SimpleNamespace,
) -> None:
    form = held.doc["forms"]["fc_actuals"]["sections"][0]["rows"][0][0]["field"]
    task(held.doc, "bd_upload_loi")["show"] = [form]
    said = refused(held, "remove_stage", {"flow": "store_launch", "stage": "closure"})
    assert f"task 'bd_upload_loi' shows field '{form}', which only stage 'closure' collects" in said


def test_a_document_slot_with_no_section_lands_in_documents_with_no_audience(
    held: SimpleNamespace,
) -> None:
    form = held.doc["forms"]["bd_upload_loi"]
    held.doc["fields"]["fin_note"] = {"type": "text", "label": "Finance note"}
    form["sections"].append(
        {
            "key": "fin",
            "title": "Finance",
            "rows": [[{"field": "fin_note"}]],
            "visible_to": ["finance"],
        }
    )
    held.doc["org"]["departments"].append(
        {"key": "finance", "name": "Finance", "levels": [{"n": 1, "name": "Accountant"}]}
    )
    args = {"task_id": "bd_upload_loi", "key": "lease_copy", "label": "Lease copy", **SLOT}
    result = call(held, "add_document_slot", sent("add_document_slot", args))
    assert result["ok"], result
    sections = held.doc["forms"]["bd_upload_loi"]["sections"]
    assert sections[1]["visible_to"] == ["finance"] and sections[1]["rows"] == [
        [{"field": "fin_note"}]
    ]
    assert sections[-1] == {
        "key": "documents",
        "title": "Documents",
        "rows": [[{"field": "lease_copy"}]],
    }
    assert result["summary"].endswith("(in section Documents, visible to everyone)")
    # the next slot goes in the same section; a section that isn't there is a 422
    again = {**args, "key": "deed_copy", "label": "Deed copy"}
    assert call(held, "add_document_slot", sent("add_document_slot", again))["ok"]
    assert len(held.doc["forms"]["bd_upload_loi"]["sections"]) == len(sections)
    said = refused(held, "add_document_slot", {**args, "key": "x_copy", "section": "nope"})
    assert "no section 'nope'" in said


def test_a_document_slot_can_name_its_section(held: SimpleNamespace) -> None:
    args = {"task_id": "bd_upload_loi", "key": "lease_copy", "label": "Lease copy", **SLOT}
    result = call(
        held, "add_document_slot", sent("add_document_slot", {**args, "section": "details"})
    )
    assert result["ok"] and result["summary"].endswith(
        "(in section Upload LOI, visible to everyone)"
    )
    assert held.doc["forms"]["bd_upload_loi"]["sections"][0]["rows"][-1] == [
        {"field": "lease_copy"}
    ]


def test_renaming_a_level_lists_every_task_and_chain_step_using_it(
    held: SimpleNamespace,
) -> None:
    chain = {
        "task_id": "nso_comms",
        "chain": [{"department": "legal", "level": 1, "mode": "one", "of": 1, "k": 1}],
        "send_back_to": [],
        "allow_reject": True,
        "reject_reasons": [],
        "on_reject": "close_case",
    }
    assert call(held, "set_approval_chain", sent("set_approval_chain", chain))["ok"]
    held.doc["forms"]["legal_licensing"]["sections"][0]["visible_to"] = ["legal:1"]
    levels = [
        {"name": "Counsel", "scope": None},
        {"name": "Legal Supervisor", "scope": None},
    ]
    result = call(held, "set_levels", sent("set_levels", {"department": "legal", "levels": levels}))
    assert result["ok"], result
    users = tools._department_uses({**held.doc, "org": matrix_retail()["org"]}, "legal", 1)
    assert "task legal_dd_checklist (performer)" in users and "approval chain of nso_comms" in users
    for use in users:
        assert use in result["summary"], (use, result["summary"])
    assert "legal:1 (Legal Executive) renamed Counsel" in result["summary"]
    assert held.log[-1]["summary"] == result["summary"]


def test_empty_outcomes_remove_the_key(held: SimpleNamespace) -> None:
    assert "outcomes" in task(held.doc, "bd_review_draft")
    patch = tools.set_outcomes(
        held.doc,
        tools.Outcomes.model_validate(
            {"draft_sha256": "x", "task_id": "bd_review_draft", "outcomes": []}
        ),
    )
    assert [op["op"] for op in patch] == ["remove"] and patch[0]["path"].endswith("/outcomes")
    result = call(
        held, "set_outcomes", sent("set_outcomes", {"task_id": "bd_review_draft", "outcomes": []})
    )
    assert result["ok"], result
    assert "outcomes" not in task(held.doc, "bd_review_draft")
    # none to remove: no patch at all
    none = tools.Outcomes.model_validate(
        {"draft_sha256": "x", "task_id": "nso_launch_ready", "outcomes": []}
    )
    assert tools.set_outcomes(matrix_retail(), none) == []


def test_inserting_a_level_below_is_refused_and_points_to_renumber_levels(
    held: SimpleNamespace,
) -> None:
    levels = [
        {"name": "Legal Trainee", "scope": None},
        {"name": "Legal Executive", "scope": None},
        {"name": "Legal Supervisor", "scope": None},
    ]
    said = refused(held, "set_levels", {"department": "legal", "levels": levels})
    assert "renumbers it: use renumber_levels" in said and "name to another" in said
    # appended at the top, renamed in place, and removed from the top (when unused) are fine
    top = [*levels[1:], {"name": "Legal Head", "scope": None}]
    assert call(held, "set_levels", sent("set_levels", {"department": "legal", "levels": top}))[
        "ok"
    ]
    gone = [{"name": "Legal Executive", "scope": None}, {"name": "Legal Supervisor", "scope": None}]
    assert call(held, "set_levels", sent("set_levels", {"department": "legal", "levels": gone}))[
        "ok"
    ]
    said = refused(held, "set_levels", {"department": "legal", "levels": gone[:1]})
    assert "Level legal:2" in said  # a chain step or audience still names it


def test_renumber_levels_rewrites_performers_chains_and_audiences(held: SimpleNamespace) -> None:
    chain = {
        "task_id": "nso_comms",
        "chain": [
            {"department": "legal", "level": 1, "mode": "one", "of": 1, "k": 1},
            {"department": "bd", "level": 1, "mode": "one", "of": 1, "k": 1},
        ],
        "send_back_to": [],
        "allow_reject": True,
        "reject_reasons": [],
        "on_reject": "close_case",
    }
    assert call(held, "set_approval_chain", sent("set_approval_chain", chain))["ok"]
    held.doc["forms"]["legal_licensing"]["sections"][0]["visible_to"] = ["legal", "management"]
    held.doc["apps"]["nav"][3]["visible_to"] = ["legal"]
    top = [{"name": "Legal Executive", "scope": None}, {"name": "Legal Supervisor", "scope": None}]
    top.append({"name": "Legal Trainee", "scope": None})
    assert call(held, "set_levels", sent("set_levels", {"department": "legal", "levels": top}))[
        "ok"
    ]
    move = [{"from_n": 3, "to_n": 1}, {"from_n": 1, "to_n": 2}, {"from_n": 2, "to_n": 3}]
    result = call(
        held, "renumber_levels", sent("renumber_levels", {"department": "legal", "mapping": move})
    )
    assert result["ok"], result
    doc = held.doc
    assert [lv["name"] for lv in dept(doc, "legal")["levels"]][0] == "Legal Trainee"
    assert task(doc, "legal_dd_checklist")["performer"]["level"] == 2
    assert task(doc, "nso_comms")["approval"]["chain"] == [
        {"approver": {"department": "legal", "level": 2}},
        {"approver": {"department": "bd", "level": 1}},  # another department's ladder: untouched
    ]
    # a plain department is every level: it stays as it is
    assert doc["forms"]["legal_licensing"]["sections"][0]["visible_to"] == ["legal", "management"]
    assert doc["apps"]["nav"][3]["visible_to"] == ["legal"]
    for found in ("approval chain of nso_comms", "task legal_dd_checklist (performer)"):
        assert found in result["summary"]
    assert "until the next publish" not in result["summary"]
    assert "Not moved" not in result["summary"]  # nobody holds a moved level here
    # a number that is not there, two levels on one number
    said = refused(
        held, "renumber_levels", {"department": "legal", "mapping": [{"from_n": 9, "to_n": 1}]}
    )
    assert "no level 9" in said
    outside = [{"from_n": 3, "to_n": 9}]
    assert "outside 1..3" in refused(
        held, "renumber_levels", {"department": "legal", "mapping": outside}
    )
    two = [{"from_n": 1, "to_n": 2}, {"from_n": 1, "to_n": 3}]
    assert "moved twice" in refused(
        held, "renumber_levels", {"department": "legal", "mapping": two}
    )
    same = [{"from_n": 1, "to_n": 2}]
    assert "same number" in refused(
        held, "renumber_levels", {"department": "legal", "mapping": same}
    )


def test_remove_department_lists_every_use(held: SimpleNamespace) -> None:
    uses = tools._department_uses(held.doc, "legal")
    said = refused(held, "remove_department", {"key": "legal"})
    assert len(uses) > 5 and all(u in said for u in uses)
    for kind in (
        "stage 'legal'",
        "task legal_dd_checklist (performer)",
        "page 'legal' (department)",
        "menu item 'legal'",
    ):
        assert kind in said


def test_remove_form_refused_while_a_task_uses_it(held: SimpleNamespace) -> None:
    assert "task bd_upload_loi" in refused(held, "remove_form", {"form": "bd_upload_loi"})
    assert "start of flow store_launch" in refused(held, "remove_form", {"form": "start"})


def test_remove_page_refused_while_nav_uses_it(held: SimpleNamespace) -> None:
    assert "menu item 'Legal'" in refused(held, "remove_page", {"page": "legal"})


def test_update_document_slot_changes_only_the_given_rule_members(held: SimpleNamespace) -> None:
    before = copy.deepcopy(held.doc["fields"]["loi_file"])
    args = {
        "key": "loi_file",
        "label": None,
        "accept": ["pdf"],
        "max_mb": 10,
        "keep_versions": None,
        "required": True,
    }
    assert call(held, "update_document_slot", sent("update_document_slot", args))["ok"]
    after = held.doc["fields"]["loi_file"]
    assert after == {
        **before,
        "required": True,
        "document": {**before["document"], "accept": ["pdf"], "max_mb": 10},
    }
    said = refused(held, "update_document_slot", {**args, "key": "site_name"})
    assert "not a document slot" in said


def test_add_and_remove_nav_item_keep_the_rest_of_the_menu(held: SimpleNamespace) -> None:
    menu = copy.deepcopy(held.doc["apps"]["nav"])
    args = {"page": "bd", "label": "Pipeline", "visible_to": ["bd"], "index": None}
    assert call(held, "add_nav_item", sent("add_nav_item", args))["ok"]
    assert held.doc["apps"]["nav"] == [
        *menu,
        {"page": "bd", "label": "Pipeline", "visible_to": ["bd"]},
    ]
    assert call(held, "remove_nav_item", sent("remove_nav_item", {"page": "bd"}))["ok"]
    assert held.doc["apps"]["nav"] == [n for n in menu if n["page"] != "bd"]


def test_add_nav_item_refuses_an_empty_audience_and_defaults_only_null_to_everyone(
    held: SimpleNamespace,
) -> None:
    args = {"page": "bd", "label": "Pipeline", "visible_to": [], "index": None}
    assert "can't be empty" in refused(held, "add_nav_item", args)
    assert call(held, "add_nav_item", sent("add_nav_item", {**args, "visible_to": None}))["ok"]
    assert held.doc["apps"]["nav"][-1]["visible_to"] == ["*"]


def test_a_level_is_found_and_renumbered_in_every_rule(held: SimpleNamespace) -> None:
    """A skip rule on a field has no level (it crashed these tools), and a level may sit deep in a
    rule, on a decision or on a stage."""
    senior = lambda: {"initiator_at_least": {"department": "legal", "level": 2}}  # noqa: E731
    task(held.doc, "nso_comms")["skip_if"] = BIG
    task(held.doc, "nso_readiness")["skip_if"] = {"any": [BIG, {"not": senior()}]}
    stage(held.doc, "design")["run_if"] = {"all": [BIG, senior()]}
    decision = {**DECISION, "branches": [{**DECISION["branches"][0], "when": senior()}]}
    _nso(held.doc).append(copy.deepcopy(decision))
    uses = tools._department_uses(held.doc, "legal", 2)
    found = {"skip rule of nso_readiness", "rule of stage 'design'", "rule of 'big'"}
    assert found <= set(uses) and "skip rule of nso_comms" not in uses
    swap = {"department": "legal", "mapping": [{"from_n": 1, "to_n": 2}, {"from_n": 2, "to_n": 1}]}
    assert "the level of whoever started" in refused(held, "renumber_levels", swap)
    tools._renumber(held.doc, "legal", {2: 3})
    assert [at["level"] for at in tools._rule_levels(held.doc["flows"])].count(3) == 3
    said = refused(held, "remove_department", {"key": "design"})
    assert "Department 'design' is still used by" in said


def test_renumber_levels_refuses_a_reorder_while_a_threshold_names_the_department(
    held: SimpleNamespace,
) -> None:
    swap = {"department": "legal", "mapping": [{"from_n": 1, "to_n": 2}, {"from_n": 2, "to_n": 1}]}
    held.doc["apps"]["nav"][3]["visible_to"] = ["legal:2"]
    held.doc["forms"]["legal_licensing"]["sections"][0]["hidden_below_level"] = {
        "department": "legal",
        "level": 2,
    }
    said = refused(held, "renumber_levels", swap)
    assert "menu item 'legal'" in said and "section" in said and "legal_licensing" in said
    # without the thresholds the same move goes through
    held.doc["apps"]["nav"][3]["visible_to"] = ["legal"]
    del held.doc["forms"]["legal_licensing"]["sections"][0]["hidden_below_level"]
    assert call(held, "renumber_levels", sent("renumber_levels", swap))["ok"]


def test_renumber_levels_names_the_people_and_open_tasks_it_does_not_move(
    held: SimpleNamespace,
) -> None:
    held.ctx.db.levels = [1, 1, 2, 3]
    held.tasks = {"legal__L2": 2}
    swap = {"department": "legal", "mapping": [{"from_n": 1, "to_n": 2}, {"from_n": 2, "to_n": 1}]}
    result = call(held, "renumber_levels", sent("renumber_levels", swap))
    assert result["ok"], result
    assert (
        "Not moved: 3 people at L1, L2 (re-assign them on People after publishing)"
        in (result["summary"])
    )
    assert "2 open tasks at L2" in result["summary"]


def test_set_show_and_set_performer_change_one_key(held: SimpleNamespace) -> None:
    before = copy.deepcopy(task(held.doc, "legal_dd_checklist"))
    assert call(held, "set_show", sent("set_show", {"task_id": "legal_dd_checklist", "show": []}))[
        "ok"
    ]
    assert task(held.doc, "legal_dd_checklist") == {k: v for k, v in before.items() if k != "show"}
    initiator = {"initiator": True}
    assert call(
        held,
        "set_performer",
        sent("set_performer", {"task_id": "legal_dd_checklist", "performer": initiator}),
    )["ok"]
    assert task(held.doc, "legal_dd_checklist") == {
        **{k: v for k, v in before.items() if k != "show"},
        "performer": initiator,
    }


def test_update_stage_keeps_task_performers(held: SimpleNamespace) -> None:
    before = [t["performer"] for _, t in tools._tasks(held.doc) if t["id"].startswith("nso_")]
    args = {
        "flow": "store_launch",
        "stage": "nso",
        "name": None,
        "department": "management",
        "sla_days": None,
        "short": None,
        "icon": None,
        "run_if": None,
    }
    result = call(held, "update_stage", sent("update_stage", args))
    assert result["ok"], result
    assert stage(held.doc, "nso")["department"] == "management"
    assert stage(held.doc, "nso")["name"] == "NSO - Opening readiness"
    assert [
        t["performer"] for _, t in tools._tasks(held.doc) if t["id"].startswith("nso_")
    ] == before
    assert "nso_comms" in result["summary"] and "keep their performers" in result["summary"]


def test_a_checklist_field_needs_options_and_remove_field_says_values_stay() -> None:
    assert "checklist" in tools.NewField.model_json_schema()["properties"]["options"]["description"]
    assert "every stored value stay" in tools.TOOLS["remove_field"].description


# --- flows as first-class (#222) -----------------------------------------------------------------


def flow_args(**more: Any) -> Doc:
    return {**ARGS["add_flow"], **more}


def test_add_flow_adds_the_flow_its_first_stage_and_a_start_form(held: SimpleNamespace) -> None:
    result = call(held, "add_flow", flow_args())
    assert result["ok"], result
    assert result["summary"] == (
        'Added flow: Vendor onboarding. Add its case page: set_page with layout "case"'
        ' and flow "vendor_onboarding"'
    )
    flow = held.doc["flows"][1]
    assert [s["key"] for s in flow["stages"]] == ["vetting"]
    assert flow["stages"][0]["tasks"][0]["id"] == "vet_vendor"
    assert held.doc["fields"]["title"] == {"type": "text", "label": "Title", "required": True}
    assert held.doc["forms"]["vendor_start"] == {
        "sections": [{"key": "main", "title": "Vendor", "rows": [[{"field": "title"}]]}]
    }


def test_add_flow_reuses_an_existing_form_and_title_field(held: SimpleNamespace) -> None:
    before = held.doc["forms"]["start"]
    assert call(held, "add_flow", flow_args(start_form="start"))["ok"]
    assert held.doc["forms"]["start"] == before
    assert "title" not in held.doc["fields"]
    assert call(held, "add_field", ARGS["add_field"] | {"key": "title", "label": "Mine"})["ok"]
    stage = {
        **ARGS["add_flow"]["first_stage"],
        "tasks": [{**ARGS["add_flow"]["first_stage"]["tasks"][0], "id": "t2"}],
    }
    assert call(
        held, "add_flow", flow_args(key="other", start_form="other_start", first_stage=stage)
    )["ok"]
    assert held.doc["fields"]["title"]["label"] == "Mine"
    assert held.doc["forms"]["other_start"]["sections"][0]["rows"] == [[{"field": "title"}]]


def test_add_flow_refuses_a_taken_key(held: SimpleNamespace) -> None:
    result = call(held, "add_flow", flow_args(key="store_launch"))
    assert result["ok"] is False and result["summary"] == "Flow 'store_launch' already exists"
    assert held.doc == matrix_retail() and held.log == []


def test_update_flow_sets_name_label_and_code(held: SimpleNamespace) -> None:
    result = call(held, "update_flow", ARGS["update_flow"])
    assert result["ok"], result
    assert result["summary"] == (
        "Updated flow: store_launch (a new case code applies to cases started after the next"
        " publish)"
    )
    flow = held.doc["flows"][0]
    assert (flow["name"], flow["case_label"], flow["case_code"]) == (
        "Sites",
        "Plot",
        {"pattern": "PL-{seq:3}"},
    )


def test_set_flow_start_replaces_performers_and_form(held: SimpleNamespace) -> None:
    assert call(held, "add_flow", flow_args())["ok"]
    buyer = {"department": "bd", "level": 2, "or_above": True}
    args = {"flow": "vendor_onboarding", "performers": [buyer, MANAGER], "form": "intake"}
    result = call(held, "set_flow_start", sent("set_flow_start", args))
    assert result["ok"], result
    assert result["summary"] == (
        "vendor_onboarding is started by: bd L2+, management L1 with form intake"
    )
    assert held.doc["flows"][1]["start"] == {"performers": [buyer, MANAGER], "form": "intake"}
    assert held.doc["forms"]["intake"]["sections"][0]["title"] == "Vendor"


def with_vendor_flow(held: SimpleNamespace) -> None:
    """The vendor flow, with a case page, a list page and a menu item for the list."""
    pages = [
        {"key": "vendor", "layout": "case", "department": None, "flow": "vendor_onboarding"},
        {"key": "vendors", "layout": "standard", "department": None, "flow": "vendor_onboarding"},
    ]
    nav = [*held.doc["apps"]["nav"], {"page": "vendors", "label": "Vendors", "visible_to": ["*"]}]
    calls = [("add_flow", flow_args())]
    calls += [("set_page", {**ARGS["set_page"], **p}) for p in pages]
    calls.append(("set_nav", sent("set_nav", {"items": nav})))
    for tool, args in calls:
        assert (r := call(held, tool, args))["ok"], r


def test_remove_flow_with_open_cases_is_refused_with_the_count_and_the_draft_is_unchanged(
    held: SimpleNamespace,
) -> None:
    with_vendor_flow(held)
    held.open["zm_held__vendor_onboarding"] = 3
    before, logged = copy.deepcopy(held.doc), len(held.log)
    result = call(held, "remove_flow", {"flow": "vendor_onboarding", "draft_sha256": READ})
    assert result["ok"] is False
    assert (
        result["summary"] == "Flow 'vendor_onboarding' has 3 open cases; remove it once they close"
    )
    assert sha(held.doc) == sha(before) and len(held.log) == logged


def test_remove_flow_removes_its_pages_and_nav_and_reports_unused_forms_and_fields(
    held: SimpleNamespace,
) -> None:
    with_vendor_flow(held)
    result = call(held, "remove_flow", {"flow": "vendor_onboarding", "draft_sha256": READ})
    assert result["ok"], result
    assert result["summary"] == (
        "Removed flow: vendor_onboarding. Left unused (not removed): forms vendor_start;"
        " fields title (not placed on any remaining form or shown by a task)"
    )
    assert [f["key"] for f in held.doc["flows"]] == ["store_launch"]
    assert not [p for p in held.doc["apps"]["pages"] if p.get("flow") == "vendor_onboarding"]
    assert [n["page"] for n in held.doc["apps"]["nav"]] == [
        n["page"] for n in matrix_retail()["apps"]["nav"]
    ]
    assert held.log[-1]["tool"] == "remove_flow"
    assert "vendor_start" in held.doc["forms"] and "title" in held.doc["fields"]


def test_remove_flow_and_field_tolerate_a_schedule_with_null_for_each(
    held: SimpleNamespace,
) -> None:
    with_vendor_flow(held)
    held.doc["flows"][0]["schedule"] = {"every": "P1M", "for_each": None, "copy_fields": None}
    removed = call(held, "remove_flow", {"flow": "vendor_onboarding", "draft_sha256": READ})
    assert removed["ok"], removed
    assert [f["key"] for f in held.doc["flows"]] == ["store_launch"]
    assert tools._flow_uses(held.doc, "store_launch") == []
    assert tools._field_uses(held.doc, "title") == []


def test_overview_lists_each_flow_with_starters_and_case_code(held: SimpleNamespace) -> None:
    flow = tools.overview(held.doc)["flows"][0]
    assert (flow["case_label"], flow["case_code"], flow["starters"]) == (
        "Site",
        "MX-{seq:4}",
        ["bd L1+"],
    )
    assert tools.overview(
        {
            **held.doc,
            "flows": [
                {
                    **held.doc["flows"][0],
                    "start": {
                        "performers": [
                            {"department": "bd", "level": 2, "or_above": False},
                            {"initiator": True},
                        ],
                        "form": "start",
                    },
                }
            ],
        }
    )["flows"][0]["starters"] == ["bd L2", '{"initiator":true}']


def test_a_new_flow_compiles_with_its_starters_as_candidate_starter_groups(
    held: SimpleNamespace,
) -> None:
    buyers = {"key": "procurement", "name": "Procurement", "levels": ["Buyer", "Head"]}
    assert call(held, "add_department", sent("add_department", buyers))["ok"]
    buyer = {"department": "procurement", "level": 1, "or_above": False}
    assert call(held, "add_flow", flow_args(start_performers=[buyer]))["ok"]
    release = compile_release(migrate(held.doc), "held")
    key = release.process_keys["vendor_onboarding"]
    assert key == "zm_held__vendor_onboarding"
    xml = release.bpmn[f"{key}.bpmn"].decode()
    (process,) = re.findall(r"<bpmn:process\b[^>]*>", xml)
    assert re.findall(r'candidateStarterGroups="([^"]*)"', process) == ["procurement__L1"]
    assert "bd__" not in process


def test_remove_flow_removes_kpis_on_its_stages_and_keeps_others(held: SimpleNamespace) -> None:
    assert call(held, "add_flow", flow_args())["ok"]
    shared = {  # a stage key store_launch has too
        **ARGS["add_stage"],
        "flow": "vendor_onboarding",
        "key": "closure",
        "after": ["vetting"],
        "tasks": [{**ARGS["add_stage"]["tasks"][0], "id": "close_vendor"}],
    }
    assert call(held, "add_stage", shared)["ok"]
    kpis = [
        {
            "key": "k_vet",
            "label": "Vetting",
            "type": "duration",
            "from": "vetting",
            "to": "closure",
        },
        {"key": "k_keep", "label": "Closure", "type": "count", "from": "closure", "to": None},
        {"key": "k_to", "label": "To vet", "type": "duration", "from": None, "to": "vetting"},
    ]
    held.doc["kpis"] = [*held.doc.get("kpis", []), *kpis]
    result = call(held, "remove_flow", {"flow": "vendor_onboarding", "draft_sha256": READ})
    assert result["ok"], result
    assert result["summary"].endswith(". Removed KPIs on its stages: k_vet, k_to")
    assert [k["key"] for k in held.doc["kpis"] if k["key"].startswith("k_")] == ["k_keep"]


def test_remove_flow_is_refused_naming_a_block_on_another_page_that_points_at_the_flow(
    held: SimpleNamespace,
) -> None:
    with_vendor_flow(held)
    block = {**ARGS["place_block"], "page": "home", "region": "main", "block": "case_table"}
    block = {**block, "props": {"flow": "vendor_onboarding"}, "index": None}
    assert (r := call(held, "place_block", block))["ok"], r
    before, logged = copy.deepcopy(held.doc), len(held.log)
    result = call(held, "remove_flow", {"flow": "vendor_onboarding", "draft_sha256": READ})
    assert result["ok"] is False
    messages = [e["message"] for e in result["errors"]]
    assert any("page 'home'" in m and "block 'case_table'" in m for m in messages), messages
    assert held.doc == before and len(held.log) == logged


def test_remove_stage_is_refused_while_a_kpi_or_a_block_names_it(held: SimpleNamespace) -> None:
    PREP["remove_stage"](held.doc)
    gone = {"flow": "store_launch", "stage": "scratch"}
    held.doc["kpis"] = [
        {"key": "k_scratch", "label": "S", "type": "count", "from": "scratch", "to": None}
    ]
    assert "KPI 'k_scratch' measures it" in refused(held, "remove_stage", gone)
    held.doc["kpis"] = []
    held.doc["apps"]["pages"][0]["regions"].setdefault("main", []).append(
        {"block": "kpi_strip", "props": {"tiles": [{"label": "S", "stage": "scratch"}]}}
    )
    said = refused(held, "remove_stage", gone)
    assert f"kpi_strip block on page '{held.doc['apps']['pages'][0]['key']}' names it" in said
    held.doc["apps"]["pages"][0]["regions"]["main"].pop()
    # S3-40: a welcome_hero tile and a trend_chart's measure name a stage too
    for block, props in (
        ("welcome_hero", {"tiles": [{"label": "S", "stage": "scratch"}]}),
        ("trend_chart", {"measure": {"stage_done": "scratch"}}),
    ):
        held.doc["apps"]["pages"][0]["regions"]["main"].append({"block": block, "props": props})
        said = refused(held, "remove_stage", gone)
        assert f"{block} block on page '{held.doc['apps']['pages'][0]['key']}' names it" in said
        held.doc["apps"]["pages"][0]["regions"]["main"].pop()
    assert call(held, "remove_stage", sent("remove_stage", gone))["ok"]


def test_a_document_slot_does_not_reuse_a_documents_section_with_a_level_threshold(
    held: SimpleNamespace,
) -> None:
    form = held.doc["forms"]["bd_upload_loi"]
    form["sections"].append(
        {
            "key": "documents",
            "title": "Documents",
            "hidden_below_level": {"department": "bd", "level": 2},
            "rows": [[{"field": "site_name"}]],
        }
    )
    args = {"task_id": "bd_upload_loi", "key": "lease_copy", "label": "Lease copy", **SLOT}
    assert call(held, "add_document_slot", sent("add_document_slot", args))["ok"]
    sections = held.doc["forms"]["bd_upload_loi"]["sections"]
    assert sections[-1]["key"] == "documents_2" and "hidden_below_level" not in sections[-1]


# --- #224: atomic batches, full reads, change log and undo ----------------------------------------


def undoable(state: SimpleNamespace) -> None:
    """`drafts.undo` runs as it is on the log kept in `state`: the vault's one query is answered
    with the newest change not yet undone."""

    @asynccontextmanager
    async def begin() -> AsyncIterator[SimpleNamespace]:
        undone = {c.get("undoes") for c in state.log}
        rows = [
            {**c, "id": i, "current": True}
            for i, c in enumerate(state.log, 1)
            if "undoes" not in c and i not in undone
        ]
        last = rows[-1] if rows else None

        async def execute(*_: Any) -> SimpleNamespace:
            return SimpleNamespace(mappings=lambda: SimpleNamespace(one_or_none=lambda: last))

        yield SimpleNamespace(execute=execute)

    state.ctx.db.begin = begin


def add_fields(n: int, start: int = 0) -> list[Doc]:
    return [
        {"tool": "add_field", "args": {**ADD_FIELD, "key": f"extra_{i}"}}
        for i in range(start, start + n)
    ]


def batch(ops: list[Doc], label: str = "Added fields") -> Doc:
    return sent("apply_batch", {"label": label, "ops": ops})


def test_a_batch_keeps_each_ops_explanation(held: SimpleNamespace) -> None:
    args = {
        "flow": "store_launch",
        "stage": "nso",
        "name": None,
        "department": "management",
        "sla_days": None,
        "short": None,
        "icon": None,
        "run_if": None,
    }
    result = call(held, "apply_batch", batch([{"tool": "update_stage", "args": args}], "Moved NSO"))
    assert result["ok"], result
    assert stage(held.doc, "nso")["department"] == "management"
    assert "op 0 (update_stage): Tasks keep their performers" in result["summary"]
    assert "nso_comms" in result["summary"]


def test_a_batch_of_36_add_fields_is_one_change_and_one_undo_restores_the_draft(
    held: SimpleNamespace,
) -> None:
    undoable(held)
    before = sha(held.doc)
    result = call(held, "apply_batch", batch(add_fields(36)))
    assert result["ok"] and result["summary"] == "Added fields", result
    assert len(held.log) == 1 and held.log[0]["tool"] == "apply_batch"
    assert all(f"extra_{i}" in held.doc["fields"] for i in range(36))
    undone = call(held, "undo_change", {})
    assert undone["ok"] and undone["summary"] == "Undo: Added fields", undone
    assert sha(held.doc) == before == undone["draft_sha256"]


def test_an_invalid_op_applies_nothing_and_names_its_index(held: SimpleNamespace) -> None:
    ops = add_fields(36)
    ops[17] = {"tool": "add_field", "args": {**ADD_FIELD, "key": "site_name"}}  # taken
    said = refused(held, "apply_batch", {"label": "x", "ops": ops})
    assert said.startswith("op 17 (add_field)")


def test_list_connectors_names_the_connections_without_url_or_secret(held: SimpleNamespace) -> None:
    found = call(held, "list_connectors", {})["data"]["connections"]
    assert found == [{"key": "erp", "used_by": ["Vendor"], "set_up": True}]


def test_list_brand_assets_gives_keys_and_alt_text_never_links(held: SimpleNamespace) -> None:
    held.doc["apps"]["brand"] = {
        "logo": "logo-0a1b2c3d4e5f.svg",
        "images": [{"key": "store", "alt": "The store", "focal": {"x": 0.5, "y": 0.2}}],
    }
    found = call(held, "list_brand_assets", {})["data"]
    assert found == {"logo": True, "mark": False, "images": [{"key": "store", "alt": "The store"}]}


def test_a_batch_refuses_remove_ops_reads_and_itself(held: SimpleNamespace) -> None:
    for i, op in enumerate(
        [
            {"tool": "remove_task", "args": {"task_id": "bd_upload_loi"}},
            {"tool": "get_task", "args": {"task_id": "bd_upload_loi"}},
            {"tool": "apply_batch", "args": {"label": "x", "ops": add_fields(1)}},
            {"tool": "undo_change", "args": {}},
            {"tool": "nope", "args": {}},
        ]
    ):
        said = refused(held, "apply_batch", {"label": "x", "ops": [*add_fields(2), op]})
        assert said.startswith(f"op 2 ({op['tool']})"), (i, said)


def test_a_batch_names_the_bad_args_path(held: SimpleNamespace) -> None:
    ops = add_fields(3)
    ops.append({"tool": "add_field", "args": {k: v for k, v in ADD_FIELD.items() if k != "label"}})
    ops[3]["args"]["key"] = "extra_3"
    result = call(held, "apply_batch", batch(ops))
    assert result["ok"] is False and result["summary"].startswith("op 3 (add_field)")
    assert [e["path"] for e in result["errors"]] == ["ops[3].args.label"]
    assert "extra_0" not in held.doc["fields"] and not held.log


def test_get_flow_returns_every_task_in_full_and_cuts_with_truncated(
    held: SimpleNamespace,
) -> None:
    result = call(held, "get_flow", {"flow": "store_launch"})
    assert result["data"] == held.doc["flows"][0]
    assert result["draft_sha256"] == sha(held.doc)
    assert call(held, "get_flow", {"flow": "nope"})["ok"] is False
    tools.MAX_DATA, was = 100, tools.MAX_DATA
    try:
        cut = call(held, "get_flow", {"flow": "store_launch"})
    finally:
        tools.MAX_DATA = was
    assert cut["truncated"] is True and "draft_sha256" not in cut


def test_list_changes_newest_first_with_limit(
    held: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [
        drafts.ChangeOut(
            id=i,
            at="2026-01-01T00:00:00Z",
            author_owner_id=OWNER,
            conversation_id=None,
            change_request_id=None,
            tool="add_field",
            patch=[],
            summary=f"c{i}",
            undoes=None,
            after_sha256="x",
        )
        for i in (3, 2, 1)
    ]

    async def changes(_conn: Any, limit: int) -> list[Any]:
        return rows[:limit]

    monkeypatch.setattr(drafts, "changes", changes)
    result = call(held, "list_changes", {"limit": 2})
    assert [c["id"] for c in result["data"]] == [3, 2]
    assert set(result["data"][0]) == {"id", "at", "tool", "summary", "author_owner_id", "undoes"}
    assert result["data"][0]["author_owner_id"] == str(OWNER)
    assert call(held, "list_changes", {"limit": 0})["ok"] is False


def test_undo_change_refuses_someone_elses_last_change(held: SimpleNamespace) -> None:
    undoable(held)
    assert call(held, "undo_change", {})["summary"] == "Nothing to undo"
    held.log.append(
        {
            "tool": "set_theme",
            "author_owner_id": uuid.uuid4(),
            "summary": "x",
            "patch": [],
            "inverse": [],
        }
    )
    before = copy.deepcopy(held.doc)
    result = call(held, "undo_change", {})
    assert result["ok"] is False and "someone else" in result["summary"]
    assert held.doc == before and len(held.log) == 1


def test_overview_has_task_flags_and_form_section_audiences(held: SimpleNamespace) -> None:
    task(held.doc, "bd_send_legal")["skip_if"] = {"initiator_in": "legal"}
    task(held.doc, "bd_send_legal")["route"] = [
        {"when": "true", "to": "bd_upload_loi", "label": "x"}
    ]
    task(held.doc, "bd_send_legal")["approval"] = {
        "chain": [MANAGER, MANAGER],
        "send_back_to": "bd_upload_loi",
    }
    sections = held.doc["forms"]["legal_licensing"]["sections"]
    sections[0]["visible_to"] = ["legal"]
    sections[0]["hidden_below_level"] = {"department": "legal", "level": 2}
    out = tools.overview(held.doc)
    flat = {t["id"]: t for s in out["flows"][0]["stages"] for t in s["tasks"] if "id" in t}
    assert flat["bd_send_legal"]["flags"] == "appr:2,out:4,skip,route"
    assert "flags" not in flat["bd_upload_loi"]
    assert out["forms"]["legal_licensing"][0] == {
        "key": sections[0]["key"],
        "visible_to": ["legal"],
        "hidden_below_level": {"department": "legal", "level": 2},
    }
    assert out["forms"]["legal_licensing"][1:] == [{"key": s["key"]} for s in sections[1:]]


def test_apply_batch_and_undo_change_are_listed_not_strict() -> None:
    by_name = {d["name"]: d for d in tools.definitions()}
    for n in ("apply_batch", "undo_change", "get_flow", "list_changes"):
        assert by_name[n]["strict"] is False


def test_set_flow_policy_sets_and_clears_keys(held: SimpleNamespace) -> None:
    """Only the keys given change; a key given as null is removed, and clearing what isn't
    there changes nothing."""
    flow = lambda: held.doc["flows"][0]  # noqa: E731
    cfo = {"role": "cfo"}
    lead = {"department": "bd", "level": 2, "or_above": True}
    first = call(
        held,
        "set_flow_policy",
        sent(
            "set_flow_policy",
            {
                "flow": "store_launch",
                "reassign": {"by": [lead, cfo], "reason_required": True},
                "repair_by": [lead],
                "correct_by": [cfo],
            },
        ),
    )
    assert first["ok"], first
    assert first["summary"] == "Set flow store_launch's policy: correct_by, reassign, repair_by"
    assert flow()["reassign"]["by"] == [lead, cfo] and flow()["repair_by"] == [lead]
    assert flow()["correct_by"] == [cfo]
    # a key not given stays; a key given as null goes
    second = call(
        held, "set_flow_policy", sent("set_flow_policy", {"flow": "store_launch", "reassign": None})
    )
    assert second["ok"], second
    assert "reassign" not in flow() and flow()["repair_by"] == [lead]
    again = call(
        held, "set_flow_policy", sent("set_flow_policy", {"flow": "store_launch", "reassign": None})
    )
    assert again["summary"] == "Nothing changed"
    bad = call(
        held, "set_flow_policy", sent("set_flow_policy", {"flow": "nope", "repair_by": None})
    )
    assert bad["ok"] is False


def test_set_delegable(held: SimpleNamespace) -> None:
    args = {"flow": "store_launch", "task": "bd_upload_loi", "delegable": False}
    done = call(held, "set_delegable", sent("set_delegable", args))
    assert done["summary"] == "Task bd_upload_loi cannot be delegated"
    assert task(held.doc, "bd_upload_loi")["delegable"] is False
    back = call(held, "set_delegable", sent("set_delegable", {**args, "delegable": True}))
    assert back["summary"] == "Task bd_upload_loi can be delegated"
    assert "delegable" not in task(held.doc, "bd_upload_loi")  # the default: the member goes
    again = call(held, "set_delegable", sent("set_delegable", {**args, "delegable": True}))
    assert again["summary"] == "Nothing changed"
    elsewhere = call(held, "set_delegable", sent("set_delegable", {**args, "flow": "nope"}))
    assert elsewhere["ok"] is False
    vendor = call(held, "add_flow", flow_args())
    assert vendor["ok"]
    wrong = call(
        held, "set_delegable", sent("set_delegable", {**args, "flow": "vendor_onboarding"})
    )
    assert wrong["ok"] is False and "No task" in wrong["summary"]


def two_flows_with_kyc(held: SimpleNamespace) -> None:
    """The draft with a `kyc` sub-flow (one stage) used by two flows, `site` and `vendor`."""
    doc = held.doc
    first = copy.deepcopy(doc["flows"][0])
    inner = {**copy.deepcopy(stage(doc, "bd_qualification")), "key": "id_check", "after": []}
    for t in inner["tasks"]:
        t["id"] = f"kyc_{t['id']}"
    inner["tasks"] = inner["tasks"][:1]
    doc["subflows"] = {"kyc": {"name": "KYC", "stages": [inner]}}
    second = copy.deepcopy(first)
    second["key"] = "vendor"
    second["stages"] = [{"use": "kyc", "key": "kyc_step", "after": []}]
    first["stages"].append({"use": "kyc", "key": "kyc_step", "after": ["bd_qualification"]})
    doc["flows"] = [first, second]


def test_remove_subflow_is_refused_while_used_and_names_the_flows(held: SimpleNamespace) -> None:
    two_flows_with_kyc(held)
    held.doc["flows"][0]["key"] = "site"
    result = call(held, "remove_subflow", sent("remove_subflow", {"key": "kyc"}))
    assert result["ok"] is False
    assert result["summary"] == "Sub-flow 'kyc' is used by flows: site, vendor"
    assert "kyc" in held.doc["subflows"]
    missing = call(held, "remove_subflow", sent("remove_subflow", {"key": "nope"}))
    assert missing["ok"] is False and "No sub-flow 'nope'" in missing["summary"]


def test_update_subflow_adds_a_step_for_both_flows(held: SimpleNamespace) -> None:
    two_flows_with_kyc(held)
    stages = [copy.deepcopy(SUB_STAGE)]
    stages.append(
        {
            "key": "aml",
            "name": "AML screen",
            "department": "legal",
            "after": ["id_check"],
            "tasks": [
                {"id": "kyc_aml", "name": "Screen", "performer": MANAGER, "form": None, "show": []}
            ],
        }
    )
    args = {"key": "kyc", "name": "Know your customer", "stages": stages}
    result = call(held, "update_subflow", sent("update_subflow", args))
    assert result["ok"], result
    for flow in held.doc["flows"]:
        keys = [s["key"] for s in tools.flat_stages(held.doc, flow)]
        assert "aml" in keys and "id_check" in keys
    assert held.doc["subflows"]["kyc"]["name"] == "Know your customer"
    # null keeps what it is
    kept = call(
        held, "update_subflow", sent("update_subflow", {"key": "kyc", "name": None, "stages": None})
    )
    assert kept["ok"] and len(held.doc["subflows"]["kyc"]["stages"]) == 2


def test_add_use_and_remove_subflow(held: SimpleNamespace) -> None:
    new = {
        "key": "kyc",
        "name": "KYC",
        "stages": [
            {
                "key": "id_check",
                "name": "ID check",
                "department": "legal",
                "after": [],
                "tasks": [
                    {
                        "id": "kyc_id",
                        "name": "Check",
                        "performer": MANAGER,
                        "form": None,
                        "show": [],
                    }
                ],
            }
        ],
    }
    assert call(held, "add_subflow", sent("add_subflow", new))["summary"] == "Added sub-flow: KYC"
    again = call(held, "add_subflow", sent("add_subflow", new))
    assert again["ok"] is False and "already exists" in again["summary"]
    used = {"flow": "store_launch", "subflow": "kyc", "key": "kyc_step", "after": ["closure"]}
    assert call(held, "use_subflow", sent("use_subflow", used))["ok"]
    assert held.doc["flows"][0]["stages"][-1] == {
        "use": "kyc",
        "key": "kyc_step",
        "after": ["closure"],
    }
    no = call(held, "use_subflow", sent("use_subflow", {**used, "subflow": "nope", "key": "x"}))
    assert no["ok"] is False
    overview = call(held, "get_overview", {})["data"]
    assert overview["subflows"][0]["used_by"] == ["store_launch"]
    assert overview["flows"][0]["stages"][-1] == {
        "use": "kyc",
        "key": "kyc_step",
        "after": ["closure"],
    }
    # a use is not a stage a task can be added to
    refused = call(
        held,
        "update_stage",
        sent(
            "update_stage",
            {
                "flow": "store_launch",
                "stage": "kyc_step",
                "name": "x",
                "department": None,
                "sla_days": None,
                "short": None,
                "icon": None,
                "run_if": None,
            },
        ),
    )
    assert refused["ok"] is False and "update_subflow" in refused["summary"]
    # its tasks are found by id, and its department is a use of the department
    assert task(held.doc, "kyc_id")["name"] == "Check"
    assert any("sub-flow 'kyc'" in u for u in tools._department_uses(held.doc, "legal"))


def test_removing_a_flow_and_an_unused_subflow(held: SimpleNamespace) -> None:
    two_flows_with_kyc(held)
    held.doc["flows"][1]["stages"] = held.doc["flows"][0]["stages"][:1]
    held.doc["flows"][0]["stages"].pop()
    held.doc["flows"][1]["key"] = "vendor"
    assert call(held, "remove_subflow", sent("remove_subflow", {"key": "kyc"}))["ok"]
    assert held.doc["subflows"] == {}


def test_remove_subflow_use_detaches_it_and_names_what_runs_after(held: SimpleNamespace) -> None:
    two_flows_with_kyc(held)
    held.doc["flows"][0]["stages"].append(
        {
            **copy.deepcopy(stage(held.doc, "bd_qualification")),
            "key": "after_kyc",
            "after": ["kyc_step"],
        }
    )
    for t in held.doc["flows"][0]["stages"][-1]["tasks"]:
        t["id"] = "after_kyc_task"
    held.doc["flows"][0]["stages"][-1]["tasks"] = held.doc["flows"][0]["stages"][-1]["tasks"][:1]
    args = {"flow": "store_launch", "key": "kyc_step"}
    refused = call(held, "remove_subflow_use", sent("remove_subflow_use", args))
    assert refused["ok"] is False and "stage 'after_kyc' runs after it" in refused["summary"]
    held.doc["flows"][0]["stages"].pop()
    assert call(held, "remove_subflow_use", sent("remove_subflow_use", args))["ok"]
    assert "kyc_step" not in [s["key"] for s in held.doc["flows"][0]["stages"]]
    assert "kyc" in held.doc["subflows"]  # the sub-flow stays
    # the only stage of a flow, a plain stage, an unknown key
    only = call(
        held,
        "remove_subflow_use",
        sent("remove_subflow_use", {"flow": "vendor", "key": "kyc_step"}),
    )
    assert only["ok"] is False and "only stage" in only["summary"]
    plain = call(
        held, "remove_subflow_use", sent("remove_subflow_use", {**args, "key": "bd_qualification"})
    )
    assert plain["ok"] is False and "remove_stage" in plain["summary"]
    assert (
        call(held, "remove_subflow_use", sent("remove_subflow_use", {**args, "key": "nope"}))["ok"]
        is False
    )


def test_a_task_moves_into_a_lane_and_out_of_it(held: SimpleNamespace) -> None:
    """#215: `into` puts it in a block's lane; taking a lane's last task drops the lane, and a
    block left with one lane becomes that lane's tasks."""
    into = {"block": SIGNOFF, "lane": 1, "branch": None, "otherwise": False}
    move = {"task_id": "nso_comms", "flow": "store_launch", "stage": "nso", "before": None}
    assert call(held, "move_task", sent("move_task", {**move, "into": into}))["ok"]
    assert lane_ids(blk(held.doc, SIGNOFF)) == [
        ["nso_signoff"],
        ["nso_project_signoff", "nso_comms"],
    ]
    assert call(held, "remove_task", sent("remove_task", {"task_id": "nso_signoff"}))["ok"]
    assert ids(held.doc, "nso")[-3:] == ["nso_project_signoff", "nso_comms", "nso_launch_ready"]


def test_removing_a_lane_with_tasks_needs_the_owners_yes(held: SimpleNamespace) -> None:
    args = {"flow": "store_launch", "stage": "nso", "block": SIGNOFF, "lane": 0}
    result = call(held, "remove_lane", sent("remove_lane", {**args, "confirmed": False}))
    assert result["ok"] is False and "nso_signoff" in result["summary"]
    assert held.doc == matrix_retail()


def test_help_reaches_the_draft_and_an_empty_one_removes_it(held: SimpleNamespace) -> None:
    """S3-55: guidance under any field, and an `info` field's text."""
    note = {
        "key": "noc_note",
        "type": "info",
        "label": "Landlord's NOC",
        "required": False,
        "options": [],
        "template_rows": [],
        "seed_from": "",
        "formula": "",
        "help": "Attach the landlord's NOC **on letterhead**.",
        "validate": None,
        "visible_if": None,
        "required_if": None,
        "lookup": None,
        "options_from": None,
    }
    assert call(held, "add_field", sent("add_field", note))["ok"]
    assert held.doc["fields"]["noc_note"] == {
        "type": "info",
        "label": "Landlord's NOC",
        "required": False,
        "help": "Attach the landlord's NOC **on letterhead**.",
    }
    cleared = {k: v for k, v in note.items() if k != "type"} | {"help": ""}
    assert call(held, "update_field", sent("update_field", cleared))["ok"]
    assert "help" not in held.doc["fields"]["noc_note"]


def test_field_rules_and_file_counts_reach_the_draft(held: SimpleNamespace) -> None:
    """Issue 221: add_field takes validate, visible_if and required_if (a null one is left out);
    add_document_slot takes required_if and the file counts; update_field clears a null rule."""
    gstin = {
        "key": "gstin",
        "type": "text",
        "label": "GSTIN",
        "required": False,
        "options": [],
        "template_rows": [],
        "seed_from": "",
        "formula": "",
        "help": "",
        "validate": {"pattern": "[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", "message": "15"},
        "visible_if": None,
        "required_if": None,
        "lookup": None,
        "options_from": None,
    }
    result = call(held, "add_field", sent("add_field", gstin))
    assert result["ok"], result
    assert held.doc["fields"]["gstin"]["validate"]["message"] == "15"
    assert "visible_if" not in held.doc["fields"]["gstin"]
    changes = {k: v for k, v in gstin.items() if k != "type"} | {"validate": None}
    result = call(held, "update_field", sent("update_field", changes))
    assert result["ok"], result
    assert "validate" not in held.doc["fields"]["gstin"]

    photos = {
        "task_id": "bd_upload_loi",
        "key": "loi_photos",
        "label": "Site photos",
        **SLOT,
        "min_files": 2,
        "max_files": 5,
    }
    result = call(held, "add_document_slot", sent("add_document_slot", photos))
    assert result["ok"], result
    rule = held.doc["fields"]["loi_photos"]["document"]
    assert (rule["min_files"], rule["max_files"]) == (2, 5)
    when = {"field": "loi_photos", "op": "is_uploaded"}
    found = tools.add_document_slot(
        held.doc,
        tools.DocumentSlot.model_validate(
            {**photos, "key": "lease", "label": "Lease", "required_if": when, "draft_sha256": "x"}
        ),
    )
    assert found[0]["value"]["required_if"] == when


def test_add_step_inserts_a_start_case_step(held: SimpleNamespace) -> None:
    flow = next(a for t, a, _, _ in EDITS if t == "add_flow")
    sent_flow = {**flow, "start_form": "start", "start_performers": [MANAGER]}
    assert call(held, "add_flow", sent("add_flow", sent_flow))["ok"]
    step = {
        "id": "open_vendor",
        "name": "Open a vendor case",
        "start_case": {
            "flow": "vendor_onboarding",
            "map": {k: k for k in ("site_name", "city", "address", "store_model")},
            "wait": True,
        },
    }
    args = {"flow": "store_launch", "stage": "bd_loi", "step": step, "before": "bd_send_legal"}
    result = call(held, "add_step", sent("add_step", args))
    assert result["ok"], result
    assert result["summary"].startswith("Added step: Open a vendor case")
    assert ids(held.doc, "bd_loi") == ["bd_upload_loi", "open_vendor", "bd_send_legal"]
    assert stage(held.doc, "bd_loi")["tasks"][1] == step
    # the draft's own validation refuses a step that leaves a required start field unmapped
    short = {**step, "id": "open_again", "start_case": {**step["start_case"], "map": {}}}
    bad = call(held, "add_step", sent("add_step", {**args, "step": short}))
    assert bad["ok"] is False
    assert ids(held.doc, "bd_loi").count("open_again") == 0


def _with_contract_end(held: SimpleNamespace) -> None:
    """The vendor flow, and `contract_end` and the vendor start form's `title` on the site's."""
    with_vendor_flow(held)
    held.doc["fields"]["contract_end"] = {"type": "date", "label": "Contract end"}
    rows = held.doc["forms"]["start"]["sections"][0]["rows"]
    rows += [[{"field": "contract_end"}], [{"field": "title"}]]


def test_date_rule_tools_and_set_schedule(held: SimpleNamespace) -> None:
    _with_contract_end(held)
    rules = lambda: held.doc.get("date_rules")  # noqa: E731
    added = call(held, "add_date_rule", ARGS["add_date_rule"])
    assert added["summary"] == "Added date rule: renewal"
    assert rules() == [DATE_RULE]
    again = call(held, "add_date_rule", ARGS["add_date_rule"])
    assert again["ok"] is False and "already exists" in again["summary"]
    changed = call(held, "update_date_rule", ARGS["update_date_rule"])
    assert changed["summary"] == "Updated date rule: renewal"
    assert rules() == [{**DATE_RULE, "offset": "P0D"}]
    gone = call(held, "update_date_rule", {**ARGS["update_date_rule"], "key": "nope"})
    assert gone["ok"] is False
    assert call(held, "remove_date_rule", ARGS["remove_date_rule"])["summary"] == (
        "Removed date rule: renewal"
    )
    assert rules() == []
    assert call(held, "remove_date_rule", ARGS["remove_date_rule"])["ok"] is False  # gone

    # the vendor flow starts by itself: its start form asks for nothing, nobody would fill it in
    held.doc["fields"]["title"]["required"] = False
    flow = lambda: held.doc["flows"][1]  # noqa: E731
    every = {"flow": "vendor_onboarding", "schedule": {"every": "P1M"}}
    assert call(held, "set_schedule", sent("set_schedule", every))["summary"] == (
        "Scheduled vendor_onboarding"
    )
    assert flow()["schedule"] == {"every": "P1M"}
    full = {"every": "P3M", "starts": "2026-01-01", "for_each": {"flow": "store_launch"}}
    call(held, "set_schedule", sent("set_schedule", {**every, "schedule": full}))
    assert flow()["schedule"] == full
    cleared = {"flow": "vendor_onboarding", "schedule": None}
    cleared_call = call(held, "set_schedule", sent("set_schedule", cleared))
    assert cleared_call["summary"] == "Removed the schedule of vendor_onboarding"
    assert "schedule" not in flow()
    assert call(held, "set_schedule", sent("set_schedule", cleared))["summary"] == "Nothing changed"
    nope = call(held, "set_schedule", sent("set_schedule", {**cleared, "flow": "nope"}))
    assert nope["ok"] is False
    # a schedule the schema refuses changes nothing
    bad = {"flow": "vendor_onboarding", "schedule": {"every": "P1M", "zz": 1}}
    assert call(held, "set_schedule", sent("set_schedule", bad))["ok"] is False
    assert "schedule" not in flow()


def test_kpi_tools_add_update_and_remove(held: SimpleNamespace) -> None:
    """S3-41: the agent picks a type and milestones, never SQL; the draft keeps them as given."""
    kpi = lambda: next((k for k in held.doc["kpis"] if k["key"] == "legal_days"), None)  # noqa: E731
    added = call(held, "add_kpi", ARGS["add_kpi"])
    assert added["summary"] == "Added KPI: Days in Legal"
    assert kpi() == {k: v for k, v in KPI.items() if v is not None}
    again = call(held, "add_kpi", ARGS["add_kpi"])
    assert again["ok"] is False and "already exists" in again["summary"]
    changed = call(held, "update_kpi", ARGS["update_kpi"])
    assert changed["summary"] == "Updated KPI: legal_days"
    # median is the default: not written
    assert kpi() == {
        **{k: v for k, v in KPI.items() if v is not None and k != "stat"},
        "compare": "previous_period",
    }
    assert call(held, "update_kpi", {**ARGS["update_kpi"], "key": "nope"})["ok"] is False
    assert call(held, "remove_kpi", ARGS["remove_kpi"])["summary"] == "Removed KPI: legal_days"
    assert kpi() is None
    assert call(held, "remove_kpi", ARGS["remove_kpi"])["ok"] is False  # gone


def test_the_kpi_scope_is_the_clients_and_a_kpi_can_pin_its_own(held: SimpleNamespace) -> None:
    """S3-41: viewer (absent), client or switchable for the client; viewer or client per KPI."""
    assert "kpi_scope" not in held.doc
    said = call(held, "set_kpi_scope", ARGS["set_kpi_scope"])
    assert said["summary"] == "KPI scope: switchable" and held.doc["kpi_scope"] == "switchable"
    call(held, "add_kpi", {**ARGS["add_kpi"], "scope": "client"})
    assert next(k for k in held.doc["kpis"] if k["key"] == "legal_days")["scope"] == "client"
    assert call(held, "set_kpi_scope", sent("set_kpi_scope", {"scope": "everyone"}))["ok"] is False
    assert call(held, "set_kpi_scope", sent("set_kpi_scope", {"scope": None}))["ok"] is True
    assert "kpi_scope" not in held.doc


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"type": "count"}, "A count KPI takes no 'from'"),
        ({"type": "duration", "from": None}, "A duration KPI needs 'from'"),
        ({"type": "open", "from": None}, "A open KPI takes no 'to'"),
        ({"to": "nowhere"}, "unknown stage 'nowhere'"),
        ({"flow": "nope"}, "unknown flow 'nope'"),
        ({"visible_to": ["ghosts"]}, "unknown department 'ghosts'"),
    ],
)
def test_a_kpi_that_cant_be_computed_is_refused(
    held: SimpleNamespace, change: Doc, said: str
) -> None:
    result = call(held, "add_kpi", sent("add_kpi", {**KPI, **change}))
    assert result["ok"] is False
    assert said in json.dumps(result), result
    assert "legal_days" not in [k["key"] for k in held.doc["kpis"]]


def test_remove_kpi_is_refused_while_a_tile_shows_it(held: SimpleNamespace) -> None:
    said = refused(held, "remove_kpi", {"key": "sites_launched"})
    assert said == (
        "KPI 'sites_launched' is shown by: welcome_hero block on page 'home',"
        " trend_chart block on page 'home'"
    )
    # S3-40: a welcome_hero tile or a trend_chart names the block that shows it
    main = held.doc["apps"]["pages"][0]["regions"].setdefault("main", [])
    main.append(
        {"block": "welcome_hero", "props": {"tiles": [{"kind": "kpi", "kpi": "stage_days"}]}}
    )
    main.append({"block": "trend_chart", "props": {"measure": {"kpi": "stage_days"}}})
    said = refused(held, "remove_kpi", {"key": "stage_days"})
    assert (
        "welcome_hero block on page 'home'" in said and "trend_chart block on page 'home'" in said
    )
    del main[-2:]
    # a KPI no tile shows goes
    assert call(held, "remove_kpi", sent("remove_kpi", {"key": "stage_days"}))["ok"]


def test_remove_department_is_refused_while_a_kpi_shows_to_it(held: SimpleNamespace) -> None:
    said = refused(held, "remove_department", {"key": "management"})
    assert "KPI 'stage_days' (audience)" in said


def test_remove_flow_refuses_when_a_date_rule_names_it(held: SimpleNamespace) -> None:
    _with_contract_end(held)
    call(held, "add_date_rule", ARGS["add_date_rule"])
    result = call(held, "remove_flow", {"flow": "vendor_onboarding", "draft_sha256": READ})
    assert result["ok"] is False
    assert result["summary"] == "Flow 'vendor_onboarding' is used by: date rule renewal"
    call(
        held,
        "set_schedule",
        sent(
            "set_schedule",
            {
                "flow": "vendor_onboarding",
                "schedule": {
                    "every": "P1M",
                    "for_each": {"flow": "store_launch"},
                    "copy_fields": ["title"],
                },
            },
        ),
    )
    field = call(held, "remove_field", {"key": "contract_end", "draft_sha256": READ})
    assert field["summary"] == "Field 'contract_end' is used by: date rule renewal"
    copied = call(held, "remove_field", {"key": "title", "draft_sha256": READ})
    assert copied["summary"] == (
        "Field 'title' is used by: date rule renewal, schedule of vendor_onboarding"
    )
    last = call(held, "remove_flow", {"flow": "store_launch", "draft_sha256": READ})
    assert last["summary"] == (
        "Flow 'store_launch' is used by: date rule renewal, schedule of vendor_onboarding"
    )
    assert [f["key"] for f in held.doc["flows"]] == ["store_launch", "vendor_onboarding"]
    call(held, "remove_date_rule", sent("remove_date_rule", {"key": "renewal"}))
    # the schedule of the flow itself goes with it; only another flow's for_each holds one
    still = call(held, "remove_flow", {"flow": "store_launch", "draft_sha256": READ})
    assert still["summary"].endswith("schedule of vendor_onboarding")
    removed = call(held, "remove_flow", {"flow": "vendor_onboarding", "draft_sha256": READ})
    assert removed["ok"], removed


def test_set_sla_inside_a_batch_is_one_change(held: SimpleNamespace) -> None:
    undoable(held)
    before = sha(held.doc)
    ops = [
        {
            "tool": "set_sla",
            "args": {"task_id": "bd_upload_loi", "on": "task", "sla": {"due": "P2D"}},
        },
        {
            "tool": "set_sla",
            "args": {"task_id": "bd_send_legal", "on": "task", "sla": {"due": "PT8H"}},
        },
    ]
    result = call(held, "apply_batch", batch(ops, "SLAs"))
    assert result["ok"] and len(held.log) == 1 and held.log[0]["tool"] == "apply_batch", result
    assert task(held.doc, "bd_upload_loi")["sla"] == {"due": "P2D"}
    assert task(held.doc, "bd_send_legal")["sla"] == {"due": "PT8H"}
    bad = [*ops, {"tool": "set_sla", "args": {**ops[0]["args"], "sla": {"due": "P1M"}}}]
    assert call(held, "apply_batch", batch(bad, "SLAs"))["ok"] is False
    assert len(held.log) == 1
    assert call(held, "undo_change", {})["ok"] and sha(held.doc) == before


# --- #231: statuses, what sets them, and who is notified ------------------------------------------


def status_target(**kw: Any) -> Doc:
    base = {
        "flow": "store_launch",
        "task": None,
        "outcome": None,
        "stage": None,
        "at": None,
        "result": None,
    }
    return {**base, **kw}


def test_set_statuses_and_sets_status_and_notifications(held: SimpleNamespace) -> None:
    flow = lambda: held.doc["flows"][0]  # noqa: E731
    first = call(
        held,
        "set_statuses",
        sent(
            "set_statuses",
            {
                "flow": "store_launch",
                "statuses": [
                    {"key": "in_design", "label": "In design"},
                    {"key": "vendor_changes", "label": "Vendor requested changes"},
                ],
            },
        ),
    )
    assert first["ok"], first
    assert first["summary"] == "Statuses of store_launch: in_design, vendor_changes"

    def sets(target: Doc, key: str | None) -> Doc:
        return call(
            held, "set_sets_status", sent("set_sets_status", {"target": target, "key": key})
        )

    # a task, an outcome of it, an approval's result, a stage's edge
    assert sets(status_target(task="bd_upload_loi"), "in_design")["ok"]
    assert task(held.doc, "bd_upload_loi")["sets_status"] == "in_design"
    outcomes = [{"id": "ok", "label": "OK", "to": None, "comment_required": False}]
    assert call(
        held,
        "set_outcomes",
        sent("set_outcomes", {"task_id": "bd_upload_loi", "outcomes": outcomes}),
    )["ok"]
    assert sets(status_target(task="bd_upload_loi", outcome="ok"), "vendor_changes")["ok"]
    assert task(held.doc, "bd_upload_loi")["outcomes"][0]["sets_status"] == "vendor_changes"
    # replacing the outcomes keeps the status an outcome that stays sets
    again = [{**outcomes[0], "label": "Okay"}]
    call(
        held, "set_outcomes", sent("set_outcomes", {"task_id": "bd_upload_loi", "outcomes": again})
    )
    assert task(held.doc, "bd_upload_loi")["outcomes"][0]["sets_status"] == "vendor_changes"
    assert sets(status_target(stage="design", at="start"), "in_design")["ok"]
    assert stage(held.doc, "design")["sets_status"] == {"start": "in_design"}
    assert sets(status_target(stage="design", at="end"), "vendor_changes")["ok"]
    assert stage(held.doc, "design")["sets_status"] == {
        "start": "in_design",
        "end": "vendor_changes",
    }
    assert sets(status_target(stage="design", at="start"), None)["ok"]  # clears one edge
    assert stage(held.doc, "design")["sets_status"] == {"end": "vendor_changes"}
    # refusals: a key the flow lacks, a result on a task with no approval, an unnamed target
    assert sets(status_target(task="bd_upload_loi"), "nope")["ok"] is False
    assert sets(status_target(task="bd_upload_loi", result="approved"), "in_design")["ok"] is False
    assert sets(status_target(), "in_design")["ok"] is False
    # notifications: rules, none (empty) and the defaults (null)
    rules = [{"on": "status_changed:in_design", "to": {"role": "nobody"}, "channel": "in_app"}]
    bad = call(
        held,
        "set_notifications",
        sent("set_notifications", {"flow": "store_launch", "rules": rules}),
    )
    assert bad["ok"] is False  # the draft is checked: no such role
    ok = [{"on": "status_changed:in_design", "to": "initiator", "channel": "in_app"}]
    assert call(
        held, "set_notifications", sent("set_notifications", {"flow": "store_launch", "rules": ok})
    )["ok"]
    assert flow()["notify"] == ok
    assert call(
        held, "set_notifications", sent("set_notifications", {"flow": "store_launch", "rules": []})
    )["ok"]
    assert flow()["notify"] == []
    assert call(
        held,
        "set_notifications",
        sent("set_notifications", {"flow": "store_launch", "rules": None}),
    )["ok"]
    assert "notify" not in flow()


def test_remove_task_drops_its_sets_status(held: SimpleNamespace) -> None:
    call(
        held,
        "set_statuses",
        sent("set_statuses", {"flow": "store_launch", "statuses": [{"key": "a", "label": "A"}]}),
    )
    assert call(
        held,
        "set_sets_status",
        sent("set_sets_status", {"target": status_target(task="nso_project_signoff"), "key": "a"}),
    )["ok"]
    assert call(held, "remove_task", sent("remove_task", {"task_id": "nso_project_signoff"}))["ok"]
    assert all("nso_project_signoff" not in json.dumps(f) for f in held.doc["flows"])
    # the status stays: other steps may set it
    assert held.doc["flows"][0]["statuses"] == [{"key": "a", "label": "A"}]
    assert call(held, "validate_draft", {})["ok"] in (True, False)  # no dangling key to report
    assert not [
        e for e in call(held, "validate_draft", {}).get("errors", []) if "sets_status" in e["path"]
    ]


# --- #227: reset_draft, list_templates with another client's templates ---------------------------


class FakeSources:
    """`ctx.sources`: another client's published releases and the saved templates, in memory."""

    def __init__(self, releases: dict[tuple[str, int], Doc] | None = None, rows: Any = ()) -> None:
        self.releases, self.rows = releases or {}, list(rows)

    async def release(self, client: str, version: int) -> Doc:
        if (client, version) not in self.releases:
            raise tools.NotFound(f"No release v{version} of {client}")
        return copy.deepcopy(self.releases[client, version])

    async def templates(self) -> list[Any]:
        return self.rows


def blank() -> Doc:
    return next(t.workflow for t in load_templates() if t.key == "blank")


def reset_args(**source: Any) -> Doc:
    return {
        "source": {"template": None, "client": None, "version": None, **source},
        "draft_sha256": None,
    }


def test_reset_draft_needs_confirmation(held: SimpleNamespace) -> None:
    said = refused(held, "reset_draft", {**reset_args(template="blank"), "confirmed": False})
    assert said.startswith("This replaces the whole draft. Ask the owner")
    assert "undo_change restores it" in said


def test_reset_draft_to_blank_then_undo_restores(held: SimpleNamespace) -> None:
    undoable(held)
    before = copy.deepcopy(held.doc)
    result = call(held, "reset_draft", {**reset_args(template="blank"), "confirmed": True})
    assert result["ok"], result
    assert result["summary"] == "Reset the draft to template blank"
    assert held.doc == blank() and held.log[-1]["tool"] == "reset_draft"
    assert "stages" in result["diff"]
    undone = call(held, "undo_change", {})
    assert undone["ok"], undone
    assert held.doc == before


def test_reset_draft_from_another_client_logs_the_source(held: SimpleNamespace) -> None:
    held.ctx.sources = FakeSources({("shop", 3): qsr()})
    result = call(held, "reset_draft", {**reset_args(client="shop", version=3), "confirmed": True})
    assert result["ok"], result
    assert held.log[-1]["summary"].startswith("Reset the draft: copied from shop v3")
    assert {**held.doc, "apps": None} == {**qsr(), "apps": None}
    missing = call(held, "reset_draft", {**reset_args(client="shop", version=9), "confirmed": True})
    assert missing["ok"] is False and missing["summary"] == "No release v9 of shop"


def test_reset_draft_from_a_client_needs_an_owner(held: SimpleNamespace) -> None:
    said = refused(held, "reset_draft", {**reset_args(client="shop", version=1), "confirmed": True})
    assert said == "Another client's release can only be read by an owner"


def test_reset_and_import_are_listed_not_strict() -> None:
    by_name = {d["name"]: d for d in tools.definitions()}
    for n in ("reset_draft", "import_fragment"):
        assert by_name[n]["strict"] is False and not tools.TOOLS[n].strict
        assert tools.TOOLS[n].act is not None and tools.TOOLS[n].edit is None


def test_a_source_names_exactly_one_kind(held: SimpleNamespace) -> None:
    for source in (
        {},
        {"template": "blank", "client": "shop", "version": 1},
        {"client": "shop"},
    ):
        result = call(held, "reset_draft", {**reset_args(**source), "confirmed": True})
        assert result["ok"] is False and held.doc == matrix_retail()


def test_list_templates_shows_client_templates(held: SimpleNamespace) -> None:
    row = SimpleNamespace(
        key="shop_v2", name="Shop v2", origin="client", source_client="shop", source_version=2
    )
    plain = call(held, "list_templates", {})
    assert {t["key"] for t in plain["data"]} == {"blank", "matrix-retail", "qsr"}
    assert all(t["origin"] == "disk" and t["source"] is None for t in plain["data"])
    held.ctx.sources = FakeSources(rows=[row])
    found = {t["key"]: t for t in call(held, "list_templates", {})["data"]}
    assert found["shop_v2"] == {
        "key": "shop_v2",
        "name": "Shop v2",
        "origin": "client",
        "source": "shop v2",
    }


def test_reset_and_import_refuse_a_stale_draft(held: SimpleNamespace) -> None:
    from .test_fragments import args as fragment_args

    held.log.append({})  # keep `held` honest: nothing was changed before
    held.log.clear()
    before = copy.deepcopy(held.doc)
    stale = "0" * 64
    reset = {**reset_args(template="blank"), "confirmed": True, "draft_sha256": stale}
    assert "changed since you read it" in refused(held, "reset_draft", reset)
    imp = {
        **fragment_args({"draft": True}, {"flow": "store_launch"}, {"flow": "copy"}, "c"),
        "draft_sha256": stale,
    }
    assert "changed since you read it" in refused(held, "import_fragment", imp)
    assert held.doc == before
    fresh = {**reset, "draft_sha256": sha(held.doc)}
    assert call(held, "reset_draft", fresh)["ok"]


# --- #276 review: published fields, the target's look -----------------------------------------


def published(held: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, *docs: Doc) -> None:
    """The client has published `docs` (oldest first): `releases.published_fields` answers their
    fields, as `drafts.patched` checks a change against them."""

    async def found(_conn: Any) -> list[Doc]:
        return [copy.deepcopy(d["fields"]) for d in docs]

    monkeypatch.setattr(releases, "published_fields", found)


def test_reset_draft_on_a_client_with_a_release_keeps_published_fields_hidden(
    held: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    undoable(held)
    live = qsr()
    live["fields"]["title"] = {"type": "number", "label": "Title as a number"}
    published(held, monkeypatch, live)
    held.doc = copy.deepcopy(live)  # the draft is what was published, plus work
    held.doc["fields"]["extra"] = {"type": "text", "label": "Extra"}
    before = copy.deepcopy(held.doc)
    result = call(held, "reset_draft", {**reset_args(template="blank"), "confirmed": True})
    assert result["ok"], result
    fields = held.doc["fields"]
    assert all(fields[k]["hidden"] is True for k in live["fields"] if k != "title")
    assert fields["title"]["type"] == "number"  # the published definition wins
    assert "kept published field title (type number)" in result["summary"]
    # the same change passes the draft's own check against the published fields
    drafts.patched(before, [{"op": "replace", "path": "", "value": held.doc}], [live["fields"]])
    assert call(held, "undo_change", {})["ok"] and held.doc == before


def test_a_reset_from_another_client_keeps_this_drafts_look(held: SimpleNamespace) -> None:
    source = qsr()
    source["apps"]["theme"], source["apps"]["accent"] = "other", "teal"
    held.doc["apps"]["theme"], held.doc["apps"]["accent"] = "quartz", "slate"
    held.ctx.sources = FakeSources({("shop", 1): source})
    result = call(held, "reset_draft", {**reset_args(client="shop", version=1), "confirmed": True})
    assert result["ok"], result
    assert (held.doc["apps"]["theme"], held.doc["apps"]["accent"]) == ("quartz", "slate")
    assert held.doc["apps"]["pages"] == source["apps"]["pages"]
    assert result["summary"].endswith("kept this draft's look")
    # a disk template brings its own look
    again = call(held, "reset_draft", {**reset_args(template="qsr"), "confirmed": True})
    assert again["ok"] and "look" not in again["summary"]


def test_a_reset_from_a_client_template_keeps_this_drafts_look(held: SimpleNamespace) -> None:
    source = qsr()
    source["apps"]["accent"] = "teal"
    row = SimpleNamespace(
        key="shop_v1",
        name="S",
        origin="client",
        workflow=source,
        source_client="s",
        source_version=1,
    )
    held.ctx.sources = FakeSources(rows=[row])
    held.doc["apps"]["accent"] = "slate"
    result = call(held, "reset_draft", {**reset_args(template="shop_v1"), "confirmed": True})
    assert result["ok"], result
    assert held.doc["apps"]["accent"] == "slate"


# --- issue 228: rule tables -----------------------------------------------------------------------


def test_a_rule_table_is_set_used_and_only_removed_once_unused(held: SimpleNamespace) -> None:
    assert call(
        held, "set_rule_table", sent("set_rule_table", {"key": "rent", "table": RENT_TABLE})
    )["ok"]
    step = {"id": "pick_rent_approver", "name": "Pick the rent approver", "rule": "rent"}
    at = {"flow": "store_launch", "stage": "bd_loi", "before": None}
    assert call(held, "add_step", sent("add_step", {**at, "step": step}))["ok"]
    summary = refused(held, "set_rule_table", {"key": "rent", "table": None})
    assert summary == "Rule table 'rent' is used at: /flows/0/stages/1/tasks/2"
    assert call(held, "remove_task", sent("remove_task", {"task_id": "pick_rent_approver"}))["ok"]
    result = call(held, "set_rule_table", sent("set_rule_table", {"key": "rent", "table": None}))
    assert result["ok"] and "rules" not in held.doc  # none left: no `rules` key at all


def test_a_rule_table_the_draft_refuses_changes_nothing(held: SimpleNamespace) -> None:
    bad = {**RENT_TABLE, "inputs": ["nope"]}
    summary = refused(held, "set_rule_table", {"key": "rent", "table": bad})
    assert summary


def test_a_shadowed_row_is_said_in_the_summary(held: SimpleNamespace) -> None:
    rows = [RENT_TABLE["rows"][1], RENT_TABLE["rows"][0]]  # the catch-all first
    args = sent("set_rule_table", {"key": "rent", "table": {**RENT_TABLE, "rows": rows}})
    result = call(held, "set_rule_table", args)
    assert result["ok"]
    assert "row 2 is never reached: row 1 matches every case it does" in result["summary"]


def test_test_rule_table_evaluates_on_the_sandbox_and_answers_the_row(
    held: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The draft's compiled release is deployed, its decision found by deployment and key, and
    evaluated with the values as engine variables; the row comes from the `zm_row` output."""
    seen: dict[str, Any] = {}

    class Engine:
        async def deployments_before(self, *_: Any) -> list[Doc]:
            return []

        async def deploy(self, name: str, files: dict[str, bytes], **_: Any) -> Doc:
            seen["files"] = sorted(n for n in files if n.endswith(".dmn"))
            return {"id": "dep-1"}

        async def decision_id(self, deployment: str, key: str) -> str:
            seen["decision"] = (deployment, key)
            return "dec-1"

        async def evaluate_decision(self, decision: str, values: Doc) -> list[Doc]:
            seen["values"] = values
            return [
                {
                    "level": {"value": "management__L1", "type": "String"},
                    "zm_row": {"value": 1, "type": "Integer"},
                }
            ]

        async def delete_deployment(self, deployment: str) -> None:
            seen["deleted"] = deployment

        async def aclose(self) -> None:
            pass

    monkeypatch.setattr(sandbox, "client", lambda *_: Engine())
    held.doc["rules"] = {"rent": RENT_TABLE}
    values = {"store_model": "kiosk"}
    result = call(held, "test_rule_table", {"key": "rent", "values": values})
    assert result["ok"], result
    assert result["summary"] == "Row 1 matched in rule table 'rent'"
    assert result["data"] == {"row": 1, "outputs": {"level": "management__L1"}}
    assert seen == {
        "files": ["zm_held__rule__rent.dmn"],
        "decision": ("dep-1", "zm_held__rule__rent"),
        "values": values,
        "deleted": "dep-1",
    }


def _rent_step(held: SimpleNamespace) -> None:
    assert call(
        held, "set_rule_table", sent("set_rule_table", {"key": "rent", "table": RENT_TABLE})
    )["ok"]
    step = {"id": "pick_rent_approver", "name": "Pick the rent approver", "rule": "rent"}
    at = {"flow": "store_launch", "stage": "bd_loi", "before": None}
    assert call(held, "add_step", sent("add_step", {**at, "step": step}))["ok"]


def test_a_task_goes_before_a_rule_step_and_the_step_reads_and_moves(
    held: SimpleNamespace,
) -> None:
    _rent_step(held)
    args = {**ARGS["add_task"], "before": "pick_rent_approver"}
    assert call(held, "add_task", args)["ok"]
    assert ids(held.doc, "bd_loi")[-2:] == ["bd_check_loi", "pick_rent_approver"]
    got = call(held, "get_task", {"task_id": "pick_rent_approver"})
    assert got["data"] == {
        "id": "pick_rent_approver",
        "name": "Pick the rent approver",
        "rule": "rent",
    }
    move = {
        "task_id": "pick_rent_approver",
        "flow": "store_launch",
        "stage": "bd_loi",
        "into": None,
    }
    moved = call(held, "move_task", sent("move_task", {**move, "before": "bd_check_loi"}))
    assert moved["ok"], moved
    assert ids(held.doc, "bd_loi")[-2:] == ["pick_rent_approver", "bd_check_loi"]


def test_the_overview_lists_rule_tables_and_marks_rule_steps(held: SimpleNamespace) -> None:
    _rent_step(held)
    data = call(held, "get_overview", {})["data"]
    assert data["rules"] == {
        "rent": {
            "name": "Rent approver",
            "inputs": ["store_model"],
            "outputs": ["level"],
            "rows": 2,
            "used_at": ["/flows/0/stages/1/tasks/2"],
        }
    }
    [bd_loi] = [s for s in data["flows"][0]["stages"] if s["key"] == "bd_loi"]
    assert bd_loi["tasks"][-1] == {
        "id": "pick_rent_approver",
        "name": "Pick the rent approver",
        "rule": "rent",
    }
    got = call(held, "get_rule_table", {"key": "rent"})
    assert (got["ok"], got["data"]) == (True, RENT_TABLE)


def test_renumber_levels_rewrites_the_groups_a_rule_table_gives(held: SimpleNamespace) -> None:
    table = copy.deepcopy(RENT_TABLE)
    table["rows"][0]["then"]["level"] = "legal__L2"
    assert call(held, "set_rule_table", sent("set_rule_table", {"key": "rent", "table": table}))[
        "ok"
    ]
    top = [{"name": "Legal Executive", "scope": None}, {"name": "Legal Supervisor", "scope": None}]
    top.append({"name": "Legal Trainee", "scope": None})
    assert call(held, "set_levels", sent("set_levels", {"department": "legal", "levels": top}))[
        "ok"
    ]
    move = [{"from_n": 3, "to_n": 1}, {"from_n": 1, "to_n": 2}, {"from_n": 2, "to_n": 3}]
    result = call(
        held, "renumber_levels", sent("renumber_levels", {"department": "legal", "mapping": move})
    )
    assert result["ok"], result
    assert "rule table rent (row 1)" in result["summary"]
    rows = held.doc["rules"]["rent"]["rows"]
    assert [r["then"]["level"] for r in rows] == ["legal__L3", "bd__L2"]


def test_validate_draft_warns_of_a_watch_no_stage_can_set_off(held: SimpleNamespace) -> None:
    """Issue 249: a watch on a field only the start form fills is valid, with a warning."""
    assert "warnings" not in call(held, "validate_draft", {})
    watch = {**WATCH, "when": {"field": "city", "op": "eq", "value": "Pune"}}
    stage(held.doc, "pe_budget")["watch"] = [watch]
    result = call(held, "validate_draft", {})
    assert result["ok"], result
    [warning] = result["warnings"]
    assert "doesn't fill 'city'" in warning["message"]
    assert warning["path"].endswith("watch[0].when")


def test_remove_stage_takes_its_own_watch_step_along(held: SimpleNamespace) -> None:
    """Issue 249: a stage's watch step is one of its tasks, not one elsewhere."""
    _watching(held.doc)
    stage(held.doc, "pe_budget")["watch"][0]["then"]["add_step"]["show"] = ["bud_civil"]
    result = call(
        held, "remove_stage", sent("remove_stage", {"flow": "store_launch", "stage": "pe_budget"})
    )
    assert "cfo_ok" not in result["summary"], result


def test_a_null_add_step_is_no_step(held: SimpleNamespace) -> None:
    """A notify watch stored with `add_step: null` crashes neither the tools nor explain."""
    stage(held.doc, "pe_budget")["watch"] = [
        {
            "key": "k",
            "when": CIVIL_HIGH,
            "then": {"add_step": None, "notify": [{"to": "initiator", "channel": "email"}]},
        }
    ]
    assert "cfo_ok" not in [t["id"] for _, t in tools._tasks(held.doc)]
    from zm_api import sandbox

    assert "notifies the initiator" in sandbox.explain(held.doc, "store_launch")


def test_the_only_step_of_a_for_each_is_not_taken_out(held: SimpleNamespace) -> None:
    """Issue 218: removing it would leave the block empty; the answer names the block."""
    PREP["add_for_each"](held.doc)
    each = {"key": "per_store", "for_each": "stores", "steps": [new("nso_store")]}
    _nso(held.doc).insert(3, each)
    result = call(held, "remove_task", sent("remove_task", {"task_id": "nso_store"}))
    assert not result["ok"] and "for-each 'per_store'" in str(result), result
    # inside a lane too: its sequence is the for-each's steps, not the lane
    lane = blk(held.doc, SIGNOFF)["lanes"][0]
    lane.append(_nso(held.doc).pop(3))
    result = call(held, "remove_task", sent("remove_task", {"task_id": "nso_store"}))
    assert not result["ok"] and "for-each 'per_store'" in str(result), result
    # update_decision names a for-each as one
    changes = {**ARGS["update_decision"], "key": "per_store"}
    result = call(held, "update_decision", sent("update_decision", changes))
    assert not result["ok"] and "is a for-each, not a decision" in str(result), result


def test_a_connectors_step_is_added_checked_and_removed(held: SimpleNamespace) -> None:
    """#245: add_step takes it, the draft's validation checks its inputs, and it is never a task."""
    letter = {
        "connector": "email",
        "inputs": {"to": "legal@example.com", "subject": "LOI", "body": "{{monthly_rent}}"},
    }
    where = {"flow": "store_launch", "stage": "bd_loi", "before": None}
    step = {"id": "mail_loi", "name": "Mail the LOI", "integration": letter}
    added = call(held, "add_step", sent("add_step", {**where, "step": step}))
    assert added["ok"] and added["summary"] == "Added step: Mail the LOI"
    assert call(held, "validate_draft", {})["ok"]
    assert "mail_loi" not in [t["id"] for _, t in tools._tasks(held.doc)]
    assert call(held, "get_task", {"task_id": "mail_loi"})["data"]["integration"] == letter
    assert call(held, "remove_task", sent("remove_task", {"task_id": "mail_loi"}))["ok"]
    secret = {**step, "integration": {**letter, "secret": "x"}}
    refused = call(held, "add_step", sent("add_step", {**where, "step": secret}))
    assert not refused["ok"] and "secret" in str(refused)


def test_a_wait_step_is_found_like_a_rule_step(held: SimpleNamespace) -> None:
    """Issues 220 and 228 together: a wait is a step with no performer, so get_task, `before`
    and remove_task find it as they find a rule or start-case step; it is never a task."""
    wait = {
        "flow": "store_launch",
        "stage": "bd_loi",
        "before": "bd_send_legal",
        "into": None,
        "id": "cool_off",
        "name": "Cooling off",
        "until": None,
        "after": "P2D",
        "event": None,
        "timeout": None,
        "on_timeout": None,
    }
    assert call(held, "add_wait", sent("add_wait", wait))["ok"]
    assert "cool_off" not in [t["id"] for _, t in tools._tasks(held.doc)]
    got = call(held, "get_task", {"task_id": "cool_off"})
    assert got["data"] == {"id": "cool_off", "name": "Cooling off", "wait": {"after": "P2D"}}
    added = call(held, "add_task", sent("add_task", {**ARGS["add_task"], "before": "cool_off"}))
    assert added["ok"], added
    assert ids(held.doc, "bd_loi")[1:3] == ["bd_check_loi", "cool_off"]
    removed = call(held, "remove_task", sent("remove_task", {"task_id": "cool_off"}))
    assert removed["ok"], removed
    assert "cool_off" not in ids(held.doc, "bd_loi")


def test_list_tools_and_a_lookup_field(held: SimpleNamespace) -> None:
    """S3-56: the agent defines a list's columns and fields that pick from it; never its rows."""
    assert call(held, "add_list", ARGS["add_list"])["summary"] == "Added list: Cost centres"
    assert held.doc["lists"] == [CC_LIST]
    assert call(held, "add_list", ARGS["add_list"])["ok"] is False  # already there
    base = ARGS["add_field"]
    lookup = {
        "source": {"list": "cost_centres"},
        "show": ["name"],
        "fills": [],
        "allow_self": False,
    }
    picked = call(
        held,
        "add_field",
        {
            **base,
            "key": "cost_centre",
            "type": "lookup",
            "label": "Cost centre",
            "options": [],
            "lookup": lookup,
        },
    )
    assert picked["ok"] is True, picked
    field = held.doc["fields"]["cost_centre"]
    assert (field["source"], field["show"]) == ({"list": "cost_centres"}, ["name"])
    assert "fills" not in field and "allow_self" not in field  # empty: not written
    city = {**base, "key": "cc_city", "type": "select", "label": "City", "options": []}
    city["options_from"] = {"list": "cost_centres", "label": "name"}
    assert call(held, "add_field", city)["ok"] is True
    assert held.doc["fields"]["cc_city"]["options_from"] == {
        "list": "cost_centres",
        "label": "name",
    }
    assert call(held, "update_list", ARGS["update_list"])["summary"] == "Changed list: Cost centers"
    assert call(held, "update_list", {**ARGS["update_list"], "key": "nope"})["ok"] is False
    assert tools.overview(held.doc)["lists"][0]["label"] == "Cost centers"


def test_event_tools_and_a_wait_for_an_event(held: SimpleNamespace) -> None:
    """Issue 244: add, update and remove an event; a wait for it, whichever comes first with its
    timeout; the event can't go while the wait uses it."""
    _with_contract_end(held)  # the vendor flow's `title`, a text field
    added = call(held, "add_event", sent("add_event", EVENT))
    assert added["ok"], added
    assert held.doc["events"] == [EVENT]
    assert call(held, "add_event", sent("add_event", EVENT))["ok"] is False  # already there
    assert call(held, "update_event", ARGS["update_event"])["ok"]
    assert held.doc["events"][0]["label"] == "Signed"
    wait = {
        "flow": "store_launch",
        "stage": "bd_loi",
        "before": "bd_send_legal",
        "into": None,
        "id": "landlord",
        "name": "Landlord signs",
        "until": None,
        "after": None,
        "event": "landlord_signed",
        "timeout": "P14D",
        "on_timeout": "remind",
    }
    result = call(held, "add_wait", sent("add_wait", wait))
    assert result["ok"], result
    assert stage(held.doc, "bd_loi")["tasks"][1]["wait"] == {
        "event": "landlord_signed",
        "timeout": "P14D",
        "on_timeout": "remind",
    }
    refused = call(held, "remove_event", ARGS["remove_event"])
    assert refused["ok"] is False and "wait landlord" in str(refused)
    assert call(held, "remove_task", sent("remove_task", {"task_id": "landlord"}))["ok"]
    assert call(held, "remove_event", ARGS["remove_event"])["ok"]
    assert held.doc["events"] == []
    both = call(held, "add_wait", sent("add_wait", {**wait, "after": "P1D"}))
    assert both["ok"] is False and "exactly one" in str(both)


def test_set_cleanup_with_no_steps_removes_it() -> None:
    """Issue 247: empty steps drop the stage's cleanup; none there, nothing to do."""
    doc = matrix_retail()
    args = {"flow": "store_launch", "stage": "bd_loi", "draft_sha256": READ}
    patch = tools.set_cleanup(doc, tools.CleanupIn(**args, steps=[]))
    assert patch == []
    stage(doc, "bd_loi")["cleanup"] = [{"id": "x"}]
    patch = tools.set_cleanup(doc, tools.CleanupIn(**args, steps=[]))
    assert [p["op"] for p in patch] == ["remove"] and patch[0]["path"].endswith("/cleanup")


def test_set_regions_lists_the_fields_a_change_breaks_and_empty_turns_them_off(
    held: SimpleNamespace,
) -> None:
    """Issue 256: a region_from field's options must be the region keys; set_regions names a
    field the change would break, and [] removes `org.regions` again."""
    regions = [{"key": "west", "name": "West"}, {"key": "east", "name": "East"}]
    assert call(held, "set_regions", sent("set_regions", {"regions": regions}))["ok"]
    held.doc["fields"]["site_region"] = {
        "type": "select",
        "label": "Region",
        "options": [{"id": "west", "label": "West"}, {"id": "east", "label": "East"}],
    }
    review = task(held.doc, "bd_review_draft")
    review["approval"] = {
        "chain": [{"approver": {"department": "legal", "level": 2, "region_from": "site_region"}}]
    }
    only_west = {"regions": regions[:1]}
    explained = tools.explain_regions(held.doc, tools.Regions(**sent("set_regions", only_west)))
    assert explained == "breaks region_from field(s) site_region: set their options to the keys"
    same = tools.explain_regions(
        held.doc, tools.Regions(**sent("set_regions", {"regions": regions}))
    )
    assert same == ""
    del review["approval"]
    off = call(held, "set_regions", sent("set_regions", {"regions": []}))
    assert off["ok"] and "regions" not in held.doc["org"]
    dup = call(held, "set_regions", sent("set_regions", {"regions": [regions[0], regions[0]]}))
    assert dup["ok"] is False


def test_set_calendar_sets_the_working_week(held: SimpleNamespace) -> None:
    """Issue 257: `org.calendar`, the region field kept only when given; an unknown field or
    zone is refused."""
    assert call(held, "set_calendar", sent("set_calendar", CALENDAR))["ok"]
    want = {"timezone": "Asia/Kolkata", "weekly_off": ["sat", "sun"]}
    assert held.doc["org"]["calendar"] == want
    named = {**CALENDAR, "region_field": "nope"}
    assert call(held, "set_calendar", sent("set_calendar", named))["ok"] is False  # not a field
    bad = {**CALENDAR, "timezone": "Mars/Base"}
    assert call(held, "set_calendar", sent("set_calendar", bad))["ok"] is False


# --- #214: the condition tools --------------------------------------------------------------------


def test_skip_and_routes_are_removed_by_null_and_empty(held: SimpleNamespace) -> None:
    assert "skip_if" in task(held.doc, "bd_review_draft")
    off = {"task_id": "bd_review_draft", "skip_if": None}
    assert call(held, "set_skip_if", sent("set_skip_if", off))["ok"]
    assert "skip_if" not in task(held.doc, "bd_review_draft")
    assert task(held.doc, "legal_licensing")["route"]
    none = {"task_id": "legal_licensing", "routes": []}
    assert call(held, "set_routes", sent("set_routes", none))["ok"]
    assert "route" not in task(held.doc, "legal_licensing")


@pytest.mark.parametrize(
    ("condition", "values", "said"),
    [
        ({"field": "monthly_rent", "op": "gt", "value": 100}, {"monthly_rent": 101}, "Holds: "),
        ({"field": "monthly_rent", "op": "ne", "value": 1}, {}, "Does not hold: "),
        (
            {"initiator_at_least": {"department": "bd", "level": 2}},
            {"initiator_groups": ["bd__L2"]},
            "Holds: the initiator is at least ",
        ),
        (
            {"outcome": {"task": "bd_review_draft", "is": "archive"}},
            {"bd_review_draft_outcome": "archive"},
            "Holds: ",
        ),
        ({"field": "monthly_rent", "op": "contains", "value": "x"}, {}, "Can't try this rule: "),
        ({"field": "monthly_rent", "op": "gt", "value": "x"}, {}, "Can't try this rule: "),
        (
            {"field": "monthly_rent", "op": "gt", "value": 1},
            {"monthly_rent": "lots"},
            "Can't try this rule: a value isn't of its field's type",
        ),
        ({"legacy": "${x}"}, {}, "Can't try this rule: a v1 text rule"),
        (  # a typo would read as "not filled"
            {"outcome": {"task": "bd_review_draft", "is": "archive"}},
            {"bd_reviw_draft_outcome": "archive"},
            "Can't try this rule: it reads no value 'bd_reviw_draft_outcome'",
        ),
    ],
)
def test_test_condition_says_whether_a_rule_holds_and_why(
    held: SimpleNamespace, condition: Doc, values: Doc, said: str
) -> None:
    result = call(held, "test_condition", {"condition": condition, "values": values})
    assert result["summary"].startswith(said), result
    assert result["ok"] is ("Can't" not in said)
    assert not held.log
