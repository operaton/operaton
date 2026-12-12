"""Golden files: set ZM_UPDATE_GOLDEN=1 to rewrite them after an intended change."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from zm_compiler import compile

from .conftest import GOLDEN, PLATFORM, doc, template

FORM_FIXTURES = PLATFORM / "packages" / "schema" / "tests" / "fixtures"

UPDATE = os.environ.get("ZM_UPDATE_GOLDEN") == "1"


def check(path: Path, content: bytes) -> None:
    if UPDATE:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    assert path.exists(), f"missing golden file {path.name}: run with ZM_UPDATE_GOLDEN=1"
    assert path.read_bytes() == content, f"{path.name} differs: review, then ZM_UPDATE_GOLDEN=1"


def test_approval_chain() -> None:
    """QSR's Legal stage: a task by Legal L1+, then Legal L2 -> L3 approvals with send-back."""
    r = compile(template("qsr"), "qsr")
    xml = r.bpmn["zm_qsr__store_launch__statutory.bpmn"]
    check(GOLDEN / "approval_chain.bpmn", xml)
    text = xml.decode()
    assert text.index('id="qsr_licences__appr_legal_L2"') < text.index(
        'id="qsr_licences__appr_legal_L3"'
    )
    assert 'targetRef="qsr_licences" name="Send back"' in text


def qsr_with_send_back_choices() -> dict[str, Any]:
    """QSR's Legal stage with a due-diligence step before the licences, and the licences'
    approvers able to send back to either, with reject reasons (#52)."""
    from .conftest import TEMPLATES

    wf = json.loads((TEMPLATES / "qsr" / "workflow.json").read_text())
    stage = next(s for f in wf["flows"] for s in f["stages"] if s["key"] == "statutory")
    licences = stage["tasks"][0]
    stage["tasks"].insert(
        0,
        {"id": "qsr_dd", "name": "Due diligence", "performer": {"department": "legal", "level": 1}},
    )
    licences["approval"]["send_back_to"] = ["qsr_licences", "qsr_dd"]
    licences["approval"]["reject_reasons"] = [
        {"id": "title", "label": "Title not clear"},
        {"id": "zoning", "label": "Zoning doesn't allow it"},
    ]
    return wf


def test_approval_chain_with_send_back_choices() -> None:
    """Several send-back targets: one outcome and one gateway flow each, `send_back__<task>`;
    no plain `send_back` (#52, S3-D6)."""
    r = compile(doc(qsr_with_send_back_choices()), "qsr")
    xml = r.bpmn["zm_qsr__store_launch__statutory.bpmn"]
    check(GOLDEN / "approval_chain_send_back_choices.bpmn", xml)
    text = xml.decode()
    assert 'targetRef="qsr_dd" name="Send back to Due diligence"' in text
    assert 'targetRef="qsr_licences" name="Send back to Statutory licences"' in text
    assert "== &#x27;send_back&#x27;" not in text and "== 'send_back'" not in text
    form = r.forms["qsr_licences__appr_legal_L2"]
    outcome = form.schema["properties"]["qsr_licences__appr_legal_L2_outcome"]
    assert [o["id"] for o in outcome["x-zm-options"]] == [
        "approve",
        "send_back__qsr_licences",
        "send_back__qsr_dd",
        "reject",
    ]


def test_case_status(two_stage: dict[str, Any]) -> None:
    r = compile(doc(two_stage), "t")
    xml = r.bpmn["zm_t__store_launch.bpmn"]
    check(GOLDEN / "case_status_main.bpmn", xml)
    text = xml.decode()
    assert "execution.setVariable(&#x27;case_status&#x27;, &#x27;open&#x27;)" in text or (
        "setVariable('case_status', 'open')" in text
    )
    assert "setVariable('case_status', 'completed')" in text
    assert "setVariable('case_status', 'closed:legal')" in text
    assert "setVariable('case_status', 'closed:bd')" in text


@pytest.mark.parametrize(
    "form_id", ["qsr_licences", "qsr_site_signoff", "qsr_licences__appr_legal_L3"]
)
def test_forms(form_id: str) -> None:
    r = compile(template("qsr"), "qsr")
    blob = json.dumps(r.forms[form_id].schema, indent=2, sort_keys=True) + "\n"
    check(GOLDEN / "forms" / f"{form_id}.json", blob.encode())


@pytest.mark.parametrize(
    ("key", "form_id"),
    [
        ("matrix-retail", "legal_dd_checklist"),
        ("matrix-retail", "fin_ca_entry"),
        ("matrix-retail", "design_allocate"),
        ("qsr", "qsr_licences"),
        ("qsr", "qsr_licences__appr_legal_L3"),
    ],
)
def test_shared_form_fixtures(key: str, form_id: str) -> None:
    """Schemas that @zm/forms (vitest) and zm_schema.submission_errors (pytest) both check (#28)."""
    r = compile(template(key), key)
    blob = json.dumps(r.forms[form_id].schema, indent=2, sort_keys=True) + "\n"
    check(FORM_FIXTURES / f"{form_id}.schema.json", blob.encode())


def test_form_rules_fixture() -> None:
    """Issue 221's rules as the compiler emits them, for the cases @zm/forms and the API share."""
    wf = json.loads((Path(__file__).parent / "fixtures" / "form_rules.json").read_text())
    r = compile(doc(wf), "t")
    blob = json.dumps(r.forms["start:store_launch"].schema, indent=2, sort_keys=True) + "\n"
    check(FORM_FIXTURES / "vendor_rules.schema.json", blob.encode())


def test_field_types_fixture() -> None:
    """S3-55's six types as the compiler emits them, for the cases @zm/forms and the API share."""
    wf = json.loads((Path(__file__).parent / "fixtures" / "field_types.json").read_text())
    r = compile(doc(wf), "t")
    blob = json.dumps(r.forms["start:store_launch"].schema, indent=2, sort_keys=True) + "\n"
    check(FORM_FIXTURES / "site_types.schema.json", blob.encode())


def test_drafts_without_stage_rules_compile_as_before() -> None:
    """#216: a draft with no `run_if` and no `on_reject` compiles byte-identically to the
    compiler before them: every template's and the every-construct fixture's BPMN, by hash."""
    import hashlib

    from .conftest import TEMPLATES

    every = Path(__file__).parent / "fixtures" / "every_construct.json"
    keys = sorted(p.parent.name for p in TEMPLATES.glob("*/workflow.json"))
    wfs = {k: template(k) for k in keys}
    wfs["every_construct"] = doc(json.loads(every.read_text()))
    hashes = {
        f"{k}/{name}": hashlib.sha256(xml).hexdigest()
        for k, wf in wfs.items()
        for name, xml in sorted(compile(wf, "golden").bpmn.items())
    }
    check(GOLDEN / "bpmn_hashes.json", (json.dumps(hashes, indent=2) + "\n").encode())


def test_working_day_sla_timers_are_dormant() -> None:
    """Issue 257: a `count: working` SLA's due, escalations and breach wait at P3650D until the
    worker sets their real due dates; the ids (`<task>_esc<i>`, `<task>_breach`) don't change,
    and a calendar SLA compiles exactly as before."""
    fixture = Path(__file__).parent / "fixtures" / "every_construct.json"
    raw = json.loads(fixture.read_text())
    before = compile(doc(json.loads(fixture.read_text())), "ec").bpmn["zm_ec__every__bd.bpmn"]
    small = next(t for t in raw["flows"][0]["stages"][0]["tasks"] if t["id"] == "bd_small")
    small["sla"]["count"] = "working"
    xml = compile(doc(raw), "ec").bpmn["zm_ec__every__bd.bpmn"]
    check(GOLDEN / "working_day_sla.bpmn", xml)
    text = xml.decode()
    for timer in ("P1D", "P1DT12H", "P3D"):
        assert f">{timer}<" in before.decode() and f">{timer}<" not in text
    assert 'operaton:dueDate="P2D"' in before.decode()
    assert text.count("<bpmn:timeDuration>P3650D</bpmn:timeDuration>") == 3
    assert 'operaton:dueDate="P3650D"' in text
    for kept in ('id="bd_small_esc0"', 'id="bd_small_esc1"', 'id="bd_small_breach"'):
        assert kept in text
