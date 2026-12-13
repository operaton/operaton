"""Connector steps (#245): an external task on the connector's own topic; with `on_error`, the
worker's BPMN error takes the case to a step of the stage."""

import copy
import xml.etree.ElementTree as ET
from typing import Any

import pytest

from zm_compiler import compile
from zm_schema import validate
from zm_schema.connectors import connections

from .conftest import TWO_STAGE, doc

LEGAL = "zm_t__store_launch__legal.bpmn"
NS = {"bpmn": "http://www.omg.org/spec/BPMN/20100524/MODEL"}
OP = "{http://operaton.org/schema/1.0/bpmn}"
POST = {
    "connector": "http_post",
    "connection": "erp",
    "inputs": {"name": {"field": "site_name"}, "note": "Site {{site_name}}", "kind": 2},
    "outputs": {"vendor.code": "vendor_code"},
}


def with_step(**change: Any) -> dict[str, Any]:
    """Legal creates the vendor in the ERP after its review."""
    data = copy.deepcopy(TWO_STAGE)
    data["fields"]["vendor_code"] = {"type": "text", "label": "Vendor code"}
    data["fields"]["letter"] = {
        "type": "document",
        "label": "Letter",
        "document": {"accept": ["pdf"], "max_mb": 5},
    }
    step = {"id": "create_vendor", "name": "Create vendor", "integration": {**POST, **change}}
    data["flows"][0]["stages"][1]["tasks"].append(step)
    return data


def test_the_step_is_an_external_task_and_a_refusal_goes_to_a_person() -> None:
    root = ET.fromstring(compile(doc(with_step()), "t").bpmn[LEGAL])
    task = root.find(".//bpmn:serviceTask[@id='create_vendor']", NS)
    assert task is not None and task.get(f"{OP}topic") == "zm.http_post"
    assert root.find(".//bpmn:boundaryEvent", NS) is None

    data = with_step(on_error={"to": "legal_review"})
    xml = compile(doc(data), "t").bpmn[LEGAL].decode()
    event = ET.fromstring(xml).find(".//bpmn:boundaryEvent[@attachedToRef='create_vendor']", NS)
    assert event is not None and event.get("id") == "create_vendor__refused"
    assert 'errorCode="ZM_http_post_FAILED"' in xml
    assert 'sourceRef="create_vendor__refused" targetRef="legal_review"' in xml


def test_only_an_output_a_rule_reads_reaches_the_engine() -> None:
    assert compile(doc(with_step()), "t").routing_vars["create_vendor"] == []
    data = with_step()
    later = {"id": "file_it", "name": "File", "performer": {"department": "legal", "level": 1}}
    later["skip_if"] = {"field": "vendor_code", "op": "is_set"}
    data["flows"][0]["stages"][1]["tasks"].append(later)
    assert validate(data) == []  # filled by the step, so a later rule may read it
    assert compile(doc(data), "t").routing_vars["create_vendor"] == ["vendor_code"]


def test_the_connections_a_workflow_names() -> None:
    assert connections(with_step()) == {"erp": ["Create vendor"]}
    assert connections(TWO_STAGE) == {}


LETTER = {
    "connector": "pdf_letter",
    "connection": None,
    "inputs": {"title": "LOI", "body": "Dear {{site_name}}"},
    "outputs": {"file": "letter"},
}


@pytest.mark.parametrize(
    ("change", "at", "says"),
    [
        (LETTER, "", ""),
        ({"connection": None}, "", "needs a `connection`"),
        ({**LETTER, "connection": "erp"}, ".connection", "takes no connection"),
        ({**LETTER, "outputs": {}}, ".outputs", "needs 'file'"),
        ({**LETTER, "outputs": {"file": "vendor_code"}}, ".outputs.file", "not a document field"),
        ({**LETTER, "inputs": {**LETTER["inputs"], "cc": "x"}}, ".inputs.cc", "has no 'cc'"),
        ({"inputs": {"a": {"field": "vendor_code"}}}, ".inputs.a", "not filled before"),
        ({"inputs": {"a": "{{nope}}"}}, ".inputs.a", "unknown field 'nope'"),
        ({"inputs": {"a": {"field": "letter"}}}, ".inputs.a", "can't send 'letter'"),
        ({"outputs": {"a": "letter"}}, ".outputs.a", "can't fill 'letter'"),
        ({"outputs": {"a": "vendor_code", "b": "vendor_code"}}, ".outputs.b", "filled twice"),
        ({"on_error": {"to": "bd_task"}}, ".on_error.to", "not a task in stage"),
    ],
)
def test_what_a_step_may_say(change: dict[str, Any], at: str, says: str) -> None:
    found = [(e.path, e.message) for e in validate(with_step(**change))]
    if not says:
        assert found == []
        return
    path = "flows[0].stages[1].tasks[1].integration" + at
    assert any(p.startswith(path) and says in m for p, m in found), found


def test_a_url_or_a_secret_has_no_place_in_the_workflow() -> None:
    assert validate(with_step(url="https://erp.example.com"))
