"""`import_fragment` (#227): a flow or one stage copied with what it needs, from this draft, a
template or another client's published release."""

import copy
from types import SimpleNamespace
from typing import Any

import pytest

from zm_api import drafts
from zm_api.agent import fragments
from zm_compiler import compile as compile_release
from zm_schema import migrate

from .test_tools import WATCH, FakeSources, call, held, qsr, stage  # noqa: F401

Doc = dict[str, Any]


def args(source: Doc, pick: Doc, into: Doc, prefix: str | None = None) -> Doc:
    return {
        "source": {"draft": False, "template": None, "client": None, "version": None, **source},
        "pick": {"flow": None, "stage": None, **pick},
        "into": {"after": [], **into},
        "prefix": prefix,
        "draft_sha256": None,
    }


def stage_of(key: str, into: str = "store_launch", **more: Any) -> Doc:
    return args(
        {"template": "qsr"}, {"stage": {"flow": "store_launch", "key": key}}, {"flow": into}, **more
    )


def keys(doc: Doc) -> list[str]:
    return [s["key"] for s in doc["flows"][0]["stages"]]


def test_import_stage_adds_fields_forms_and_missing_departments(held: SimpleNamespace) -> None:  # noqa: F811
    held.doc["org"]["departments"] = [
        d for d in held.doc["org"]["departments"] if d["key"] != "design"
    ]
    for s in held.doc["flows"][0]["stages"]:  # nothing of the draft uses design now
        if s["department"] == "design":
            s["department"] = "bd"
    result = call(
        held,
        "import_fragment",
        args(
            {"template": "qsr"},
            {"stage": {"flow": "store_launch", "key": "store_design"}},
            {"flow": "store_launch", "after": ["bd_qualification"]},
        ),
    )
    assert result["ok"], result
    assert keys(held.doc)[-1] == "store_design"
    imported = stage(held.doc, "store_design")
    assert imported["after"] == ["bd_qualification"]
    assert "layout_file" in held.doc["fields"] and "qsr_layout" in held.doc["forms"]
    assert any(d["key"] == "design" for d in held.doc["org"]["departments"])
    assert result["summary"].startswith(
        "Imported stage store_design from template qsr into store_launch: added "
    )
    assert "department design" in result["summary"] and "renamed" not in result["summary"]
    assert held.log[-1]["tool"] == "import_fragment"


def test_collisions_need_a_prefix_and_are_renamed_everywhere(held: SimpleNamespace) -> None:  # noqa: F811
    held.doc["fields"]["layout_file"] = {"type": "text", "label": "Layout notes"}
    before = copy.deepcopy(held.doc)
    refused = call(held, "import_fragment", stage_of("store_design"))
    assert refused["ok"] is False
    assert refused["summary"] == "These ids exist already: layout_file. Pass a prefix"
    assert held.doc == before
    done = call(held, "import_fragment", stage_of("store_design", prefix="q"))
    assert done["ok"], done
    assert "renamed layout_file→q_layout_file" in done["summary"]
    review = stage(held.doc, "store_design")["tasks"][1]
    assert review["show"] == ["q_layout_file"]
    cells = held.doc["forms"]["qsr_layout"]["sections"][0]["rows"][0]
    assert cells == [{"field": "q_layout_file"}]
    assert held.doc["fields"]["q_layout_file"]["type"] == "document"
    assert held.doc["fields"]["layout_file"] == before["fields"]["layout_file"]


def test_ids_inside_the_stage_are_renamed_with_their_references() -> None:
    src = {
        "org": {"departments": [{"key": "d", "name": "D", "levels": [{"n": 1, "name": "L"}]}]},
        "flows": [
            {
                "key": "f",
                "stages": [
                    {
                        "key": "s",
                        "department": "d",
                        "tasks": [
                            {
                                "id": "a",
                                "performer": {"from_field": "who"},
                                "form": "frm",
                                "show": ["amt"],
                                "route": [
                                    {"when": "amt > 5 and amt < who", "to": "b", "label": "x"}
                                ],
                                "skip_if": "amt == 0",
                            },
                            {
                                "id": "b",
                                "performer": {"initiator": True},
                                "outcomes": [{"id": "o", "to": "a"}],
                                "approval": {"chain": [], "send_back_to": ["a"]},
                            },
                        ],
                    }
                ],
            }
        ],
        "fields": {"amt": {"type": "number"}, "who": {"type": "user"}},
        "forms": {"frm": {"sections": [{"rows": [[{"field": "amt"}]]}]}},
    }
    doc = copy.deepcopy(src)
    doc["fields"]["amt"] = {"type": "currency"}
    doc["forms"]["frm"] = {"sections": []}
    pick = SimpleNamespace(flow=None, stage=SimpleNamespace(flow="f", key="s"))
    into = SimpleNamespace(flow="f", after=[])
    with pytest.raises(
        Exception, match="These ids exist already: amt, frm, s, a, b. Pass a prefix"
    ):
        fragments.plan(doc, src, pick, into, None)
    out = fragments.plan(doc, src, pick, into, "p")
    new = out.patch[-1]["value"]
    assert new["key"] == "p_s"
    a, b = new["tasks"]
    assert (a["id"], a["form"], "show" in a) == ("p_a", "p_frm", False)  # nothing fills amt first
    assert a["route"] == [{"when": "p_amt > 5 and p_amt < who", "to": "p_b", "label": "x"}]
    assert a["skip_if"] == "p_amt == 0"
    assert b["outcomes"][0]["to"] == "p_a" and b["approval"]["send_back_to"] == ["p_a"]
    assert out.remaps == {"amt": "p_amt", "frm": "p_frm", "s": "p_s", "a": "p_a", "b": "p_b"}


def test_same_definition_field_is_reused(held: SimpleNamespace) -> None:  # noqa: F811
    held.doc["fields"]["layout_file"] = copy.deepcopy(qsr()["fields"]["layout_file"])
    done = call(held, "import_fragment", stage_of("store_design"))  # no prefix needed
    assert done["ok"], done
    assert "field layout_file" not in done["summary"] and "renamed" not in done["summary"]
    assert "form qsr_layout" in done["summary"]


def test_stage_inside_a_subflow_is_refused(held: SimpleNamespace) -> None:  # noqa: F811
    inner = copy.deepcopy(stage(qsr_doc := {"flows": [held.doc["flows"][0]]}, "bd_qualification"))
    inner["key"], inner["after"] = "id_check", []
    for t in inner["tasks"]:
        t["id"] = f"kyc_{t['id']}"
    src = copy.deepcopy(held.doc)
    src["subflows"] = {"kyc": {"name": "KYC", "stages": [inner]}}
    src["flows"][0]["stages"].append({"use": "kyc", "key": "kyc_step", "after": []})
    held.ctx.sources = FakeSources({("shop", 1): src})
    result = call(
        held,
        "import_fragment",
        args(
            {"client": "shop", "version": 1},
            {"stage": {"flow": "store_launch", "key": "id_check"}},
            {"flow": "store_launch"},
        ),
    )
    assert result["ok"] is False
    assert result["summary"] == "Stage 'id_check' is inside sub-flow 'kyc_step': pick 'kyc_step'"
    assert qsr_doc


def test_import_fragment_from_another_client_validates_and_compiles(
    held: SimpleNamespace,  # noqa: F811
) -> None:
    held.ctx.sources = FakeSources({("shop", 2): qsr()})
    done = call(
        held,
        "import_fragment",
        args(
            {"client": "shop", "version": 2},
            {"stage": {"flow": "store_launch", "key": "store_design"}},
            {"flow": "store_launch", "after": ["launch"]},
        ),
    )
    assert done["ok"], done
    assert "from shop v2 into store_launch" in done["summary"]
    # #226: check_publish
    import asyncio

    assert asyncio.run(drafts.validate_draft(held.ctx)) == []
    assert compile_release(migrate(held.doc), "held")


def test_import_a_flow_from_this_draft(held: SimpleNamespace) -> None:  # noqa: F811
    done = call(
        held,
        "import_fragment",
        args(
            {"draft": True},
            {"flow": "store_launch"},
            {"flow": "second"},
            "two",
        ),
    )
    assert done["ok"], done
    assert [f["key"] for f in held.doc["flows"]] == ["store_launch", "second"]
    second = held.doc["flows"][1]
    assert "two_" + keys(held.doc)[0] in [s["key"] for s in second["stages"]]
    taken = call(
        held, "import_fragment", args({"draft": True}, {"flow": "second"}, {"flow": "second"}, "x")
    )
    assert taken["ok"] is False and "exists already" in taken["summary"]
    after = call(
        held,
        "import_fragment",
        args({"draft": True}, {"flow": "second"}, {"flow": "t", "after": ["a"]}, "x"),
    )
    assert after["ok"] is False


def test_a_pick_names_exactly_one(held: SimpleNamespace) -> None:  # noqa: F811
    both = args(
        {"draft": True}, {"flow": "store_launch", "stage": {"flow": "a", "key": "b"}}, {"flow": "x"}
    )
    assert call(held, "import_fragment", both)["ok"] is False
    neither = args({"draft": True}, {}, {"flow": "x"})
    assert call(held, "import_fragment", neither)["ok"] is False


def test_a_generated_name_that_exists_is_refused(held: SimpleNamespace) -> None:  # noqa: F811
    held.doc["fields"]["layout_file"] = {"type": "text", "label": "Layout notes"}
    held.doc["fields"]["q_layout_file"] = {"type": "text", "label": "Mine"}
    before = copy.deepcopy(held.doc)
    result = call(held, "import_fragment", stage_of("store_design", prefix="q"))
    assert result["ok"] is False
    assert result["summary"] == "These names exist already: q_layout_file. Pass another prefix"
    assert held.doc == before


def blank_doc() -> Doc:
    from .test_tools import blank

    return blank()


def test_a_stage_showing_earlier_fields_drops_them_and_says_so(held: SimpleNamespace) -> None:  # noqa: F811
    held.doc = blank_doc()
    result = call(
        held,
        "import_fragment",
        args(
            {"template": "qsr"},
            {"stage": {"flow": "store_launch", "key": "statutory"}},
            {"flow": "main", "after": ["work"]},
        ),
    )
    assert result["ok"], result
    (t,) = stage(held.doc["flows"][0] and {"flows": held.doc["flows"]}, "statutory")["tasks"]
    assert "show" not in t
    assert result["summary"].endswith("dropped show: store_name")
    assert "store_name" not in held.doc["fields"]


def test_a_show_key_the_target_fills_is_kept(held: SimpleNamespace) -> None:  # noqa: F811
    held.doc = blank_doc()
    held.doc["fields"]["store_name"] = copy.deepcopy(qsr()["fields"]["store_name"])
    held.doc["forms"]["start"]["sections"][0]["rows"].append([{"field": "store_name"}])
    result = call(
        held,
        "import_fragment",
        args(
            {"template": "qsr"},
            {"stage": {"flow": "store_launch", "key": "statutory"}},
            {"flow": "main", "after": ["work"]},
        ),
    )
    assert result["ok"], result
    (t,) = stage({"flows": held.doc["flows"]}, "statutory")["tasks"]
    assert t["show"] == ["store_name"] and "dropped" not in result["summary"]


def test_rule_rewrite_skips_string_literals() -> None:
    assert fragments._sub("region == 'north' and north > 1", {"north": "p_north"}) == (
        "region == 'north' and p_north > 1"
    )
    assert fragments._sub('x == "north"', {"north": "p_north"}) == 'x == "north"'
    assert fragments._idents("region == 'north'") == ["region"]


def test_a_reused_department_missing_a_needed_level_is_refused(held: SimpleNamespace) -> None:  # noqa: F811
    held.doc["org"]["departments"] = [
        d for d in held.doc["org"]["departments"] if d["key"] != "legal"
    ] + [{"key": "legal", "name": "Legal", "levels": [{"n": 1, "name": "Executive"}]}]
    result = call(
        held,
        "import_fragment",
        args(
            {"template": "qsr"},
            {"stage": {"flow": "store_launch", "key": "statutory"}},  # needs legal L2 and L3
            {"flow": "store_launch"},
            "q",
        ),
    )
    assert result["ok"] is False
    assert result["summary"] == "Department legal here has no level 2; add it first"


def _capex() -> Doc:
    import json
    from pathlib import Path

    here = Path(__file__).resolve().parents[4] / "packages/schema/tests/valid/rule_tables.json"
    return json.loads(here.read_text())


def test_a_flow_comes_with_the_rule_tables_it_reads_and_their_inputs() -> None:
    """#228: the rule step, approver and branch name `approver_matrix`: it comes along, with
    its input fields."""
    src = _capex()
    doc = {"org": copy.deepcopy(src["org"]), "flows": []}
    pick = SimpleNamespace(flow="capex", stage=None)
    out = fragments.plan(doc, src, pick, SimpleNamespace(flow="capex", after=[]), None)
    for what in ("rule table approver_matrix", "field region", "field category", "field amount"):
        assert what in out.added
    assert {"op": "add", "path": "/rules", "value": src["rules"]} in out.patch


def test_a_rule_table_the_draft_has_otherwise_is_renamed_with_its_readers() -> None:
    import jsonpatch

    from zm_schema import validate

    src = _capex()
    doc = copy.deepcopy(src)
    doc["rules"]["approver_matrix"]["rows"][2]["then"]["level"] = "finance__L1"
    pick = SimpleNamespace(flow="capex", stage=None)
    into = SimpleNamespace(flow="capex2", after=[])
    with pytest.raises(Exception, match="approver_matrix"):
        fragments.plan(doc, src, pick, into, None)
    out = fragments.plan(doc, src, pick, into, "p")
    assert out.remaps["approver_matrix"] == "p_approver_matrix"
    merged = jsonpatch.apply_patch(doc, out.patch)
    assert merged["rules"]["p_approver_matrix"] == src["rules"]["approver_matrix"]
    pick_step, confirm, decision = merged["flows"][1]["stages"][0]["tasks"]
    assert pick_step["rule"] == "p_approver_matrix"
    assert confirm["approval"]["chain"][0]["approver"]["rule"] == "p_approver_matrix"
    assert decision["branches"][0]["when"]["rule"] == "p_approver_matrix"
    assert validate(merged) == []


def test_a_copied_watchs_typed_rule_reads_the_renamed_fields() -> None:
    """Review of issue 249: a watch's `when` is a typed rule, so a watched field the import
    renames is renamed in it too (nested, and as a `{field}` value), as in a notice's
    `from_field`, a route's typed `when` and the fields the copy brings."""
    d = {"key": "d", "name": "D", "levels": [{"n": 1, "name": "L"}]}
    when = {
        "all": [
            {"field": "amt", "op": "gt", "value": 1},
            {"not": {"field": "amt", "op": "gt", "value": {"field": "lim"}}},
        ]
    }
    src = {
        "org": {"departments": [d]},
        "flows": [
            {
                "key": "f",
                "stages": [
                    {
                        "key": "s",
                        "department": "d",
                        "tasks": [
                            {
                                "id": "a",
                                "performer": {"initiator": True},
                                "form": "frm",
                                "route": [{"when": {"field": "amt", "op": "is_set"}, "to": "a"}],
                            }
                        ],
                        "watch": [
                            {
                                "key": "w",
                                "when": when,
                                "then": {
                                    "notify": [{"to": {"from_field": "who"}, "channel": "email"}]
                                },
                            }
                        ],
                    }
                ],
            }
        ],
        "fields": {
            "amt": {"type": "number"},
            "lim": {"type": "number"},
            "who": {"type": "user"},
        },
        "forms": {"frm": {"sections": [{"rows": [[{"field": "amt"}]]}]}},
    }
    doc = {
        "org": {"departments": [d]},
        "flows": [{"key": "g", "stages": []}],
        "fields": {"amt": {"type": "currency"}, "who": {"type": "text"}},
    }
    pick = SimpleNamespace(flow=None, stage=SimpleNamespace(flow="f", key="s"))
    out = fragments.plan(doc, src, pick, SimpleNamespace(flow="g", after=[]), "b")
    new = out.patch[-1]["value"]
    watch = new["watch"][0]
    assert watch["when"] == {
        "all": [
            {"field": "b_amt", "op": "gt", "value": 1},
            {"not": {"field": "b_amt", "op": "gt", "value": {"field": "lim"}}},
        ]
    }
    assert watch["then"]["notify"][0]["to"] == {"from_field": "b_who"}
    assert new["tasks"][0]["route"][0]["when"] == {"field": "b_amt", "op": "is_set"}
    added = {p["path"] for p in out.patch}
    assert {"/fields/b_amt", "/fields/lim", "/fields/b_who"} <= added
    assert src["flows"][0]["stages"][0]["watch"][0]["when"] == when  # the source is untouched


def test_a_copied_watch_gets_the_prefix_and_brings_whom_it_notifies(held: SimpleNamespace) -> None:  # noqa: F811
    """Issue 249: watch keys are unique in the document, so a copy's are renamed with its step;
    the roles, levels and fields a watch reads or notifies come with it."""
    stage(held.doc, "pe_budget")["watch"] = [copy.deepcopy(WATCH)]
    done = call(
        held,
        "import_fragment",
        args(
            {"draft": True},
            {"stage": {"flow": "store_launch", "key": "pe_budget"}},
            {"flow": "store_launch", "after": []},
            "b",
        ),
    )
    assert done["ok"], done
    copied = held.doc["flows"][0]["stages"][-1]["watch"][0]
    assert (copied["key"], copied["then"]["add_step"]["id"]) == ("b_civil_high", "b_cfo_ok")
    needs = fragments._Needs(held.doc)
    needs.watch(
        {
            "key": "k",
            "when": {"all": [{"field": "bud_civil", "op": "gt", "value": 1}]},
            "then": {"notify": [{"to": {"department": "legal", "level": 2}, "channel": "email"}]},
        }
    )
    assert needs.fields == ["bud_civil"] and needs.levels == [("legal", 2)]


def test_a_for_each_brings_its_list_field_and_follows_its_rename() -> None:
    """Issue 218: the block's field is needed, and renamed with it on a collision."""
    task = {"id": "a", "performer": {"initiator": True}}
    each = {
        "key": "e",
        "for_each": "stores",
        "steps": [{"id": "b", "performer": {"initiator": True}}],
    }
    src = {
        "org": {"departments": [{"key": "d", "name": "D", "levels": [{"n": 1, "name": "L"}]}]},
        "flows": [{"key": "f", "stages": [{"key": "s", "department": "d", "tasks": [task, each]}]}],
        "fields": {"stores": {"type": "multi_select", "options": [{"id": "x", "label": "X"}]}},
        "forms": {},
    }
    doc = copy.deepcopy(src)
    doc["fields"]["stores"] = {"type": "text"}  # another field of the same key
    doc["flows"][0]["stages"] = []
    pick = SimpleNamespace(flow=None, stage=SimpleNamespace(flow="f", key="s"))
    into = SimpleNamespace(flow="f", after=[])
    out = fragments.plan(doc, src, pick, into, "p")
    assert out.remaps["stores"] == "p_stores"
    assert out.patch[-1]["value"]["tasks"][1]["for_each"] == "p_stores"
    # issue 262: its early stop's field is needed and renamed too
    each["until"] = {"field": "ok", "op": "is_true"}
    src["fields"]["ok"] = {"type": "yes_no"}
    doc["fields"]["ok"] = {"type": "text"}
    out = fragments.plan(doc, src, pick, into, "p")
    assert out.patch[-1]["value"]["tasks"][1]["until"] == {"field": "p_ok", "op": "is_true"}
    # and an outcome it reads follows its task's rename
    each["until"] = {"any": [each["until"], {"outcome": {"task": "b", "is": "good"}}]}
    doc["flows"][0]["stages"] = [{"key": "o", "department": "d", "tasks": [{"id": "b"}]}]
    out = fragments.plan(doc, src, pick, into, "p")
    until = out.patch[-1]["value"]["tasks"][1]["until"]
    assert until["any"][1] == {"outcome": {"task": "p_b", "is": "good"}}


def test_a_copied_wait_steps_id_is_renamed_on_a_collision() -> None:
    """Issues 220 and 228 together: a wait's id is a step id like a rule step's, so a copy whose
    wait id the draft has already gets the prefix."""
    wait = {"id": "w", "name": "Wait", "wait": {"after": "P1D"}}
    task = {"id": "a", "performer": {"initiator": True}}
    src = {
        "org": {"departments": [{"key": "d", "name": "D", "levels": [{"n": 1, "name": "L"}]}]},
        "flows": [{"key": "f", "stages": [{"key": "s", "department": "d", "tasks": [wait, task]}]}],
        "fields": {},
        "forms": {},
    }
    doc = copy.deepcopy(src)
    doc["flows"][0]["stages"][0]["key"] = "other"
    doc["flows"][0]["stages"][0]["tasks"] = [copy.deepcopy(wait)]
    pick = SimpleNamespace(flow=None, stage=SimpleNamespace(flow="f", key="s"))
    out = fragments.plan(doc, src, pick, SimpleNamespace(flow="f", after=[]), "p")
    assert [t["id"] for t in out.patch[-1]["value"]["tasks"]] == ["p_w", "a"]


def test_a_connectors_fields_come_along_and_follow_the_rename() -> None:
    """#245: what it reads (in a text too) and fills, and the step its `on_error` goes to."""
    task = {"id": "fix", "performer": {"initiator": True}, "show": ["code"]}
    erp = {
        "id": "erp",
        "name": "Create vendor",
        "integration": {
            "connector": "http_post",
            "connection": "books",
            "inputs": {"name": {"field": "site"}, "line": "{{ site }} in {{city}}", "n": 1},
            "outputs": {"code": "code"},
            "on_error": {"to": "fix"},
        },
    }
    src = {
        "org": {"departments": [{"key": "d", "name": "D", "levels": [{"n": 1, "name": "L"}]}]},
        "flows": [{"key": "f", "stages": [{"key": "s", "department": "d", "tasks": [erp, task]}]}],
        "fields": {k: {"type": "text"} for k in ("site", "city", "code")},
        "forms": {},
    }
    doc = copy.deepcopy(src)
    doc["fields"] = {"site": {"type": "number"}}
    doc["flows"][0]["stages"] = [{"key": "o", "department": "d", "tasks": [{"id": "fix"}]}]
    pick = SimpleNamespace(flow=None, stage=SimpleNamespace(flow="f", key="s"))
    out = fragments.plan(doc, src, pick, SimpleNamespace(flow="f", after=[]), "p")
    step, fix = out.patch[-1]["value"]["tasks"]
    assert step["integration"] == {
        "connector": "http_post",
        "connection": "books",
        "inputs": {"name": {"field": "p_site"}, "line": "{{p_site}} in {{city}}", "n": 1},
        "outputs": {"code": "code"},
        "on_error": {"to": "p_fix"},
    }
    assert fix["show"] == ["code"]  # the connector fills it before the task
    added = {op["path"] for op in out.patch if op["path"].startswith("/fields/")}
    assert added == {"/fields/p_site", "/fields/city", "/fields/code"}
