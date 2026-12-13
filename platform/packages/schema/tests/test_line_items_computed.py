"""#53: line items' starting rows and computed formulas, as validation checks them."""

from typing import Any

from zm_schema import validate


def add(doc: dict[str, Any], **fields: dict[str, Any]) -> dict[str, Any]:
    """`fields` on the `qualify` form, one row each, after monthly_rent."""
    doc["fields"].update(fields)
    doc["forms"]["qualify"]["sections"][0]["rows"] += [[{"field": k}] for k in fields]
    return doc


def errors(doc: dict[str, Any]) -> dict[str, str]:
    return {e.path: e.message for e in validate(doc)}


def test_a_valid_line_items_and_computed(minimal: dict[str, Any]) -> None:
    doc = add(
        minimal,
        capex={"type": "line_items", "label": "Capex", "template_rows": ["Civil", "MEP"]},
        capex_again={"type": "line_items", "label": "Capex again", "seed_from": "capex"},
        yearly={"type": "computed", "label": "Yearly", "formula": "monthly_rent * 12 + sum(capex)"},
        total={"type": "computed", "label": "Total", "formula": "yearly * 2"},
    )
    assert validate(doc) == []


def test_rows_and_seeds_only_on_line_items(minimal: dict[str, Any]) -> None:
    doc = add(
        minimal,
        notes={"type": "text", "label": "Notes", "template_rows": ["x"]},
        capex={"type": "line_items", "label": "Capex", "seed_from": "notes"},
    )
    found = errors(doc)
    assert found["fields.notes"] == "template_rows and seed_from are for line_items fields"
    assert found["fields.capex.seed_from"] == "'notes' is not another line_items field"


def test_formulas_are_parsed_and_read_number_fields(minimal: dict[str, Any]) -> None:
    doc = add(
        minimal,
        bad={"type": "computed", "label": "Bad", "formula": "monthly_rent *"},
        texty={"type": "computed", "label": "Texty", "formula": "site_name + 1"},
        summed={"type": "computed", "label": "Summed", "formula": "sum(monthly_rent)"},
        stray={"type": "number", "label": "Stray", "formula": "1"},
    )
    found = errors(doc)
    assert found["fields.bad.formula"] == "expected a field or a number, found the end"
    assert found["fields.texty.formula"] == "'site_name' is not a number field"
    assert (
        found["fields.summed.formula"]
        == "sum() and count() take a line_items field, not 'monthly_rent'"
    )
    assert found["fields.stray.formula"] == "only a computed field has a formula"


def test_a_computed_field_reads_its_own_form_and_no_loop(minimal: dict[str, Any]) -> None:
    minimal["fields"]["far"] = {"type": "number", "label": "Far"}
    minimal["forms"]["site_start"]["sections"][0]["rows"].append([{"field": "far"}])
    doc = add(
        minimal,
        uses_far={"type": "computed", "label": "Uses far", "formula": "far * 2"},
        a={"type": "computed", "label": "A", "formula": "b + 1"},
        b={"type": "computed", "label": "B", "formula": "a + 1"},
    )
    found = errors(doc)
    assert (
        found["forms.qualify"] == "computed 'uses_far' reads 'far', which this form doesn't place"
    )
    assert found["fields.a.formula"] == "the formula reads itself, through computed fields"


def test_sum_is_not_a_field_key(minimal: dict[str, Any]) -> None:
    minimal["fields"]["sum"] = {"type": "number", "label": "Sum"}
    assert errors(minimal)["fields.sum"] == "'sum' is reserved: formulas use it"


def test_a_computed_field_shows_no_more_than_what_it_reads(minimal: dict[str, Any]) -> None:
    """#53 review: `formula: "secret * 1"` in a section everyone sees would show `secret`, hidden
    from them by its own section (#56), through the computed copy."""
    minimal["org"]["departments"][0]["levels"].append({"n": 2, "name": "Lead"})
    minimal["fields"].update(
        secret={"type": "number", "label": "Secret"},
        leak={"type": "computed", "label": "Leak", "formula": "secret * 1"},
        kept={"type": "computed", "label": "Kept", "formula": "secret * 2"},
        fine={"type": "computed", "label": "Fine", "formula": "monthly_rent * 12"},
    )
    sections = minimal["forms"]["qualify"]["sections"]
    sections[0]["rows"] += [[{"field": "leak"}], [{"field": "fine"}]]
    sections.append(
        {
            "key": "leads",
            "title": "Leads only",
            "visible_to": ["bd:2"],
            "rows": [[{"field": "secret"}], [{"field": "kept"}]],
        }
    )
    found = [e.message for e in validate(minimal) if e.path == "forms.qualify"]
    assert found == [
        "computed 'leak' in section 'terms' reads 'secret', which is hidden from some who see"
        " that section: place it with 'secret', or hide its section the same way"
    ]


def test_a_checklist_needs_options(minimal: dict[str, Any]) -> None:
    doc = add(minimal, docs={"type": "checklist", "label": "Docs"})
    assert errors(doc)["fields.docs.options"] == "a checklist field needs options"
