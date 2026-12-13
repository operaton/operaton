"""Forms → JSON Schema 2020-12 (#19). The shell (#28) renders from `title`, `x-zm-type`,
`x-zm-options` and `x-zm-layout`; the API validates submissions against the same schema.
"""

from typing import Any

from zm_compiler.release import FormSpec
from zm_schema.models import FieldDef, Form, ListSource, Outcome, WorkflowV1
from zm_schema.semantics import many_files

DIALECT = "https://json-schema.org/draft/2020-12/schema"
_DATE = {"type": "string", "format": "date"}
PIN = "^[1-9][0-9]{5}$"
"""An Indian PIN code: six digits, the first not 0 (S3-55)."""
STATES = [
    *("Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat"),
    *("Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh"),
    *("Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab"),
    *("Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh"),
    *("Uttarakhand", "West Bengal"),
    # the union territories
    *("Andaman and Nicobar Islands", "Chandigarh"),
    *("Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh"),
    *("Lakshadweep", "Puducherry"),
]
"""India's 28 states and 8 union territories, an address's `state` (S3-55)."""
PERCENT = {"min": 0, "max": 100}
"""A percent's bounds when its `validate` sets none (S3-55)."""


def percent_checks(checks: dict[str, Any] | None) -> dict[str, Any]:
    """A percent's checks with the 0-100 default for each bound `validate` leaves unset, when the
    bound it sets allows it: `{min: 150}` stays as it is, `{max: -5}` gets no `min: 0`, and
    `{min: -10}` (a rent cut) gets `max: 100` (S3-55)."""
    out = dict(checks or {})
    if "min" not in out and out.get("max", PERCENT["min"]) >= PERCENT["min"]:
        out["min"] = PERCENT["min"]
    if "max" not in out and out.get("min", PERCENT["max"]) <= PERCENT["max"]:
        out["max"] = PERCENT["max"]
    return out


def field_schema(key: str, f: FieldDef) -> dict[str, Any] | None:
    """JSON Schema for one field value; `None` for display-only fields (`info`)."""
    opts = [o.id for o in f.options or []]
    t = f.type
    if t == "info":
        return None
    if t == "user" and f.multiple:  # a list of user ids (#250)
        s: dict[str, Any] = {"type": "array", "items": {"type": "string"}, "uniqueItems": True}
        if f.required:
            s["minItems"] = 1
        s["x-zm-multiple"] = True
    elif t in {"text", "textarea", "user"}:
        s = {"type": "string"}
    elif t in {"number", "currency", "percent"}:
        s = {"type": "number"}
    elif t == "rating":
        s = {"type": "integer", "minimum": 1, "maximum": 5}
    elif t == "date":
        s = dict(_DATE)
    elif t == "date_range":
        s = {
            "type": "object",
            "properties": {"from": _DATE, "to": _DATE},
            "required": ["from", "to"],
            "additionalProperties": False,
        }
    elif t == "select" and f.options_from:  # a list's rows: the API checks the id (S3-56)
        s = {"type": "string"}
    elif t == "select":
        s = {"type": "string", "enum": opts}
    elif t == "multi_select" and f.options_from:
        s = {"type": "array", "items": {"type": "string"}, "uniqueItems": True}
        if f.required:
            s["minItems"] = 1
    elif t == "multi_select":
        s = {"type": "array", "items": {"enum": opts}, "uniqueItems": True}
        if f.required:  # a choice, not just the field present (S3-55)
            s["minItems"] = 1
    elif t == "yes_no":
        s = {"type": "boolean"}
    elif t == "address":
        # the composed one-line `text` stays required; the parts are optional, so a value stored
        # before them (`{text, lat, lng}`) stays valid (S2-25, S3-55)
        s = {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "lat": {"type": "number"},
                "lng": {"type": "number"},
                "line1": {"type": "string"},
                "line2": {"type": "string"},
                "city": {"type": "string"},
                "state": {"type": "string", "enum": STATES},
                "pin": {"type": "string", "pattern": PIN},
            },
            "required": ["text"],
            "additionalProperties": False,
        }
        if f.required:  # a required address says something, not just `{text: ""}` (S3-55)
            s["properties"]["text"]["minLength"] = 1
    elif t == "checklist":
        s = {
            "type": "object",
            "properties": {o: {"enum": ["yes", "no", "na"]} for o in opts},
            "additionalProperties": False,
        }
        if f.required:  # every item answered, not just the field present (#53)
            s["required"] = list(opts)
    elif t == "line_items":
        s = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"label": {"type": "string"}, "amount": {"type": "number"}},
                "required": ["label", "amount"],
                "additionalProperties": False,
            },
        }
        if f.required:  # a required list has a row, not just the field present (#53 review)
            s["minItems"] = 1
    elif t == "lookup":
        # the pick (S3-56): `source` is `list:<key>` or `flow:<key>`, `id` a row id or a case code;
        # the API checks it against the source and sets `label` and the fills itself
        s = {
            "type": "object",
            "properties": {
                "source": {"type": "string"},
                "id": {"type": "string", "minLength": 1},
                "label": {"type": "string"},
            },
            "required": ["id"],
            "additionalProperties": False,
        }
    elif t == "document":
        s = {
            "type": "object",
            "properties": {
                "key": {"type": "string"},
                "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                "name": {"type": "string"},
            },
            "required": ["key", "sha256", "name"],
            "additionalProperties": False,
        }
        if f.document and many_files(f):  # #221: a list of files, counted by the API's rules
            s = {"type": "array", "items": s}
        if f.document:
            s["x-zm-document"] = f.document.model_dump(mode="json", exclude_none=True)
    else:  # computed
        s = {"type": "number", "readOnly": True}
    s["title"] = f.label
    if f.help:
        s["description"] = f.help
    s["x-zm-type"] = t
    # #53: how a line_items list starts, and a computed field's formula (the API computes it)
    if f.template_rows:
        s["x-zm-template-rows"] = list(f.template_rows)
    if f.seed_from:
        s["x-zm-seed-from"] = f.seed_from
    if f.formula:
        s["x-zm-formula"] = f.formula
    if f.options:
        s["x-zm-options"] = [o.model_dump(mode="json") for o in f.options]
    if f.options_from:
        s["x-zm-options-from"] = f.options_from.model_dump(mode="json")
    if t == "lookup" and f.source is not None:
        s["x-zm-lookup"] = {
            "source": lookup_source(f),
            "show": list(f.show),
            "fills": [x.to for x in f.fills],
        }
    # #221: checked by @zm/forms and the API (zm_schema.forms.rule_errors), not by the schema
    checks = f.validate_.model_dump(mode="json", exclude_none=True) if f.validate_ else None
    if t == "percent":
        checks = percent_checks(checks)
    if checks:
        s["x-zm-validate"] = checks
    for name, rule in (
        ("visible-if", f.visible_if),
        ("required-if", f.required_if),
        ("pick-from", f.pick_from),
    ):
        if rule is not None:
            s[f"x-zm-{name}"] = rule.model_dump(mode="json", by_alias=True, exclude_none=True)
    return s


def lookup_source(f: FieldDef) -> str:
    """A lookup's source as its value names it: `list:<key>` or `flow:<key>` (S3-56)."""
    src = f.source
    return f"list:{src.list}" if isinstance(src, ListSource) else f"flow:{src.flow}"  # type: ignore[union-attr]


def _layout(form: Form | None) -> list[dict[str, Any]]:
    if form is None:
        return []
    return [s.model_dump(mode="json", by_alias=True, exclude_none=True) for s in form.sections]


def build_form(
    wf: WorkflowV1,
    form: Form | None,
    *,
    outcome_var: str | None = None,
    outcomes: list[Outcome] | None = None,
    show: list[str] | None = None,
) -> FormSpec:
    props: dict[str, Any] = {}
    required: list[str] = []
    info: dict[str, Any] = {}  # S3-55: guidance the form shows, with no value
    if form is not None:
        for section in form.sections:
            for row in section.rows:
                for cell in row:
                    f = wf.fields[cell.field]
                    if f.hidden or cell.field in props:
                        continue
                    s = field_schema(cell.field, f)
                    if s is None:
                        info[cell.field] = {"title": f.label} | (
                            {"description": f.help} if f.help else {}
                        )
                        if f.visible_if is not None:  # shown only when it holds, as a field
                            info[cell.field]["visible_if"] = f.visible_if.model_dump(
                                mode="json", by_alias=True, exclude_none=True
                            )
                        continue
                    props[cell.field] = s
                    if f.required and f.type != "computed":
                        required.append(cell.field)
    schema: dict[str, Any] = {"$schema": DIALECT, "type": "object", "properties": props}
    if outcome_var and outcomes:
        comment_var = outcome_var.removesuffix("_outcome") + "_comment"
        props[outcome_var] = {
            "type": "string",
            "enum": [o.id for o in outcomes],
            "title": "Decision",
            "x-zm-type": "outcome",
            "x-zm-options": [{"id": o.id, "label": o.label} for o in outcomes],
        }
        props[comment_var] = {"type": "string", "title": "Comment", "x-zm-type": "textarea"}
        required.append(outcome_var)
        needs_comment = [o.id for o in outcomes if o.comment_required]
        if needs_comment:
            schema["if"] = {
                "properties": {outcome_var: {"enum": needs_comment}},
                "required": [outcome_var],
            }
            schema["then"] = {
                "properties": {comment_var: {"minLength": 1}},
                "required": [comment_var],
            }
    schema["required"] = required
    schema["additionalProperties"] = False
    layout = _layout(form)
    schema["x-zm-layout"] = layout
    if show:
        schema["x-zm-show"] = list(show)
    if info:
        schema["x-zm-info"] = info
    return FormSpec(schema=schema, layout=layout)
