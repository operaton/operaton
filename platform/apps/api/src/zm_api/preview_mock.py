"""The preview studio's mock dataset (S3-42): believable cases, people and history for a release.

`dataset(slug, workflow, seed, day)` makes, per flow, `PER_FLOW` cases started over the
past year, each advanced along the flow's stage graph (`after`; parallel stages run side by side)
to a point of its own: about a quarter completed, a tenth closed, the rest open in one or more
stages, and of the open ones about `OVERDUE` past their stage's `sla_days`. Every stage that
started has start and end times; values follow each field's type and label (Indian store names,
neighbourhoods, cities and amounts; dates around the case's life; planned dates ahead for an open
case's start dates); mock people per department and level hold the open steps and sign the
activity.

Nothing here reads a database or Operaton, and nothing is random between calls: each case is
seeded by (client, seed, flow, case number) and each value by its field too, so the same inputs
give the same data, a field added to the draft doesn't reshuffle the others, and the live release
drawn over the same seed (the studio's "live" toggle) gets the same cases for the flows the two
share. `day` anchors "now" at midnight (UTC), so the data holds still through a day of previews.
"""

import hashlib
import json
import random
from collections import Counter, OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from zm_api import cases, kpis, tasks
from zm_compiler.forms import percent_checks
from zm_schema.blocks import stage_steps, tasks_in

PER_FLOW = 40
"""Cases per flow."""
OVERDUE = 0.15
"""The share of open cases past their stage's `sla_days`."""
COMPLETED, CLOSED = 0.25, 0.10
"""The shares of completed and closed cases; the rest are open."""
DEFAULT_SLA = 7
"""Days a stage without `sla_days` takes at most, for timing only (it is never overdue)."""
PEOPLE_PER_GROUP = 3

# --- word lists (en-IN) -----------------------------------------------------------------------

CITIES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("Bengaluru", "Karnataka", "560",
     ("Indiranagar", "Koramangala", "Jayanagar", "HSR Layout", "Whitefield", "Malleshwaram")),
    ("Mumbai", "Maharashtra", "400",
     ("Bandra West", "Andheri East", "Powai", "Lower Parel", "Chembur", "Malad West")),
    ("New Delhi", "Delhi", "110",
     ("Connaught Place", "Lajpat Nagar", "Saket", "Rajouri Garden", "Karol Bagh", "Dwarka")),
    ("Pune", "Maharashtra", "411",
     ("Koregaon Park", "Baner", "Aundh", "Viman Nagar", "Kothrud", "Hinjewadi")),
    ("Hyderabad", "Telangana", "500",
     ("Banjara Hills", "Jubilee Hills", "Gachibowli", "Kondapur", "Madhapur", "Ameerpet")),
    ("Chennai", "Tamil Nadu", "600",
     ("T. Nagar", "Adyar", "Anna Nagar", "Velachery", "Mylapore", "Nungambakkam")),
    ("Kolkata", "West Bengal", "700",
     ("Park Street", "Salt Lake", "Ballygunge", "New Town", "Gariahat", "Behala")),
    ("Ahmedabad", "Gujarat", "380",
     ("Navrangpura", "Satellite", "Bodakdev", "Prahlad Nagar", "Vastrapur", "Maninagar")),
    ("Jaipur", "Rajasthan", "302",
     ("C-Scheme", "Malviya Nagar", "Vaishali Nagar", "Mansarovar", "Raja Park", "Tonk Road")),
    ("Kochi", "Kerala", "682",
     ("Edappally", "Kakkanad", "Panampilly Nagar", "Kadavanthra", "Vyttila", "Fort Kochi")),
)  # fmt: skip
STREETS = (
    "MG Road", "100 Feet Road", "Main Road", "Station Road", "Ring Road", "High Street",
    "Church Street", "College Road", "Link Road", "Temple Road", "Market Road", "Lake Road",
)  # fmt: skip
SITES = ("High Street", "Mall", "Arcade", "Corner", "Junction", "Plaza", "Market", "Square")
FIRST = (
    "Asha", "Rohan", "Priya", "Arjun", "Meera", "Vikram", "Kavya", "Rahul", "Ananya", "Karthik",
    "Neha", "Siddharth", "Divya", "Aditya", "Pooja", "Nikhil", "Sneha", "Varun", "Isha", "Manish",
    "Lakshmi", "Farhan", "Ritu", "Sanjay", "Tanvi", "Imran", "Deepa", "Harish", "Nandini", "Gaurav",
)  # fmt: skip
LAST = (
    "Rao", "Sharma", "Iyer", "Menon", "Patel", "Reddy", "Nair", "Gupta", "Kulkarni", "Das",
    "Singh", "Khan", "Joshi", "Pillai", "Bose", "Mehta", "Verma", "Shetty", "Chatterjee", "Desai",
)  # fmt: skip
NOTES = (
    "Landlord agreed to the revised terms.",
    "Footfall looks strong on weekends.",
    "Awaiting the society NOC.",
    "Parking is shared with the neighbouring unit.",
    "Checked on site; no open issues.",
    "Power backup to be confirmed with the landlord.",
    "Signage approval applied for.",
    "Rent escalation of 5% every year, as discussed.",
)
DOCS = ("pdf", "pdf", "jpg", "xlsx", "docx")
AMOUNTS: tuple[tuple[tuple[str, ...], int, int, int], ...] = (
    # label words, low, high, rounded to
    (("rent",), 60_000, 600_000, 1_000),
    (("area", "sq ft", "sqft"), 450, 3_500, 10),
    (("frontage", "(ft)"), 15, 60, 1),
    (("(m)", "distance", "competitor"), 50, 2_000, 10),
    (("deposit",), 200_000, 2_000_000, 10_000),
    (("inr", "amount", "estimate", "total", "budget", "cost", "fee", "spend", "price"),
     50_000, 2_500_000, 500),
    (("hvac", "furniture", "civil", "kitchen", "branding", "crockery", "utilities", "licenc",
      "misc"), 40_000, 900_000, 500),
    (("count", "staff", "headcount", "seats"), 4, 40, 1),
)  # fmt: skip
TEXT_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    # label words, what the text is; the first match wins
    (("city", "town"), "city"),
    (("state",), "state"),
    (("area", "locality", "neighbourhood"), "area"),
    (("address",), "address"),
    (("site", "store", "outlet", "branch", "location"), "site"),
    (("code", " id", "number", "no."), "code"),
    (("email",), "email"),
    (("phone", "mobile"), "phone"),
    (("name", "owner", "contact"), "person"),
)


def _rng(*parts: object) -> random.Random:
    """A generator of its own for these parts: stable across runs and Python versions."""
    digest = hashlib.sha256("\x1f".join(map(str, parts)).encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))  # noqa: S311  # NOSONAR: mock data


# --- people -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Person:
    id: UUID
    name: str
    department: str
    level: int

    @property
    def initials(self) -> str:
        return "".join(p[0] for p in self.name.split()[:2]).upper()


Group = tuple[str, int]


def people(slug: str, workflow: Mapping[str, Any], seed: int) -> dict[Group, list[Person]]:
    """`PEOPLE_PER_GROUP` mock people per department and level, no name twice. The first of a
    group is who a preview as that group is."""
    rng = _rng(slug, seed, "people")
    names = [f"{first} {last}" for first in FIRST for last in LAST]
    rng.shuffle(names)
    out: dict[Group, list[Person]] = {}
    for d in workflow["org"]["departments"]:
        for lv in d["levels"]:
            group = (d["key"], lv["n"])
            out[group] = [
                Person(uuid5(NAMESPACE_URL, f"zm-preview:{slug}:{seed}:{name}"), name, *group)
                for name in (names.pop() for _ in range(PEOPLE_PER_GROUP))
            ]
    return out


# --- values -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Place:
    city: str
    state: str
    pin: str
    area: str
    street: str
    number: int


def place(rng: random.Random) -> Place:
    city, state, pin, areas = rng.choice(CITIES)
    return Place(
        city,
        state,
        f"{pin}{rng.randint(1, 99):03d}",
        rng.choice(areas),
        rng.choice(STREETS),
        rng.randint(1, 240),
    )


@dataclass(frozen=True)
class Context:
    """What a case's values are made for."""

    where: Place
    around: datetime
    """Dates fall near this (before it), or after it when `ahead` (a planned date)."""
    ahead: bool = False
    person: str = "Asha Rao"
    n: int = 1


def _has(label: str, *words: str) -> bool:
    return any(w in label for w in words)


def _label(f: Mapping[str, Any]) -> str:
    return str(f.get("label", "")).lower()


def _amount(f: Mapping[str, Any], ctx: Context, rng: random.Random) -> int:
    label, checks = _label(f), f.get("validate") or {}
    low, high, step = next(
        ((lo, hi, st) for words, lo, hi, st in AMOUNTS if _has(label, *words)), (1, 100, 1)
    )
    low, high = max(low, checks.get("min", low)), min(high, checks.get("max", high))
    if low > high:  # the field's own bounds are outside the label's range: keep to them
        low = high = checks.get("min", checks.get("max", low))
    return min(high, max(low, round(rng.randint(low, high) / step) * step))


def _text(label: str, ctx: Context, rng: random.Random) -> str:
    w = ctx.where
    kind = next((k for words, k in TEXT_RULES if _has(label, *words)), "note")
    made: dict[str, Callable[[], str]] = {
        "city": lambda: w.city,
        "state": lambda: w.state,
        "area": lambda: w.area,
        "address": lambda: f"{w.number}, {w.street}, {w.area}, {w.city} {w.pin}",
        "site": lambda: f"{w.area} {rng.choice(SITES)}",
        "code": lambda: (
            "".join(x[0] for x in label.split()[:2]).upper() + f"-{rng.randint(1000, 9999)}"
        ),
        "email": lambda: f"{ctx.person.split()[0].lower()}@example.in",
        "phone": lambda: f"+91 9{rng.randint(100_000_000, 999_999_999)}",
        "person": lambda: ctx.person,
        "note": lambda: rng.choice(NOTES),
    }
    return made[kind]()


def _textarea(f: Mapping[str, Any], ctx: Context, rng: random.Random) -> str:
    return _text("address", ctx, rng) if _has(_label(f), "address") else rng.choice(NOTES)


def _date(f: Mapping[str, Any], ctx: Context, rng: random.Random) -> Any:
    shift = timedelta(days=rng.randint(7, 90) if ctx.ahead else -rng.randint(0, 30))
    day = (ctx.around + shift).date()
    if f["type"] == "date":
        return day.isoformat()
    end = day.replace(year=day.year + 3, day=min(day.day, 28)) - timedelta(days=1)
    return {"from": day.isoformat(), "to": end.isoformat()}


def _percent(f: Mapping[str, Any], ctx: Context, rng: random.Random) -> int:
    """Within its bounds: its validate's, else 0-100 (S3-55)."""
    b = percent_checks(f.get("validate"))
    low = int(b.get("min", b.get("max", 0)))
    high = int(b.get("max", b.get("min", 100)))
    return rng.randint(low, high) if low <= high else low


def _address(f: Mapping[str, Any], ctx: Context, rng: random.Random) -> dict[str, str]:
    w = ctx.where
    line1 = f"{w.number}, {w.street}, {w.area}"
    text = f"{line1}, {w.city}, {w.state} {w.pin}"
    return {"text": text, "line1": line1, "city": w.city, "state": w.state, "pin": w.pin}


def _document(f: Mapping[str, Any], ctx: Context, rng: random.Random) -> Any:
    """A fake file: a name only, which opens nothing."""
    stem = str(f.get("label") or "Document")

    def doc(i: int) -> dict[str, str]:
        suffix = f" ({i})" if i else ""
        return {
            "key": f"preview/{ctx.n}/{stem}{suffix}",
            "sha256": hashlib.sha256(f"{stem}{ctx.n}{i}".encode()).hexdigest(),
            "name": f"{stem} - {ctx.where.area}{suffix}.{rng.choice(DOCS)}",
        }

    rule = f.get("document") or {}  # `forms.many_files`, on the draft's dict
    if (
        rule
        and (rule.get("min_files") or rule.get("max_files")) is not None
        and rule.get("max_files") != 1
    ):
        return [doc(i) for i in range(1, rng.randint(2, 3))]
    return doc(0)


def _choice(f: Mapping[str, Any], ctx: Context, rng: random.Random) -> Any:
    kind = f["type"]
    if f.get("options_from"):  # a list row's text
        text = _text(_label(f), ctx, rng)
        return text if kind == "select" else [text]
    options = f.get("options") or []
    if not options:
        return None
    if kind == "select":
        return rng.choice(options)["id"]
    return [o["id"] for o in rng.sample(options, rng.randint(1, min(2, len(options))))]


def _lookup(f: Mapping[str, Any], ctx: Context, rng: random.Random) -> dict[str, str]:
    """A made-up pick (S3-56): its label only, no source record."""
    return {"id": f"MOCK-{ctx.n}", "label": _text(_label(f), ctx, rng)}


Maker = Callable[[Mapping[str, Any], Context, random.Random], Any]
MAKERS: dict[str, Maker] = {
    "text": lambda f, ctx, rng: _text(_label(f), ctx, rng),
    "textarea": _textarea,
    "number": _amount,
    "currency": _amount,
    "percent": _percent,
    "rating": lambda f, ctx, rng: rng.choice((3, 4, 4, 4, 5, 5)),
    "date": _date,
    "date_range": _date,
    "address": _address,
    "yes_no": lambda f, ctx, rng: rng.random() < 0.8,
    "lookup": _lookup,
    "document": _document,
    "select": _choice,
    "multi_select": _choice,
}


def value(f: Mapping[str, Any], ctx: Context, rng: random.Random) -> Any:
    """A believable value of field `f` for a case; None for the types that need real records (a
    person, a table), which then show as empty."""
    make = MAKERS.get(f["type"])
    return None if make is None else make(f, ctx, rng)


# --- cases ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MockTask:
    """An open step of a mock case."""

    id: str
    """`<step id>~<case code>`: unique, as a live task id is."""
    step: Mapping[str, Any]
    stage: str
    created: datetime
    due: datetime | None
    assignee: Person | None


@dataclass
class MockCase:
    code: str
    flow: str
    n: int
    status: cases.CaseStatus
    created_at: datetime
    stages: list[cases.Stage]
    values: dict[str, Any]
    initiator: Person
    open: list[MockTask] = field(default_factory=list)
    events: list[cases.Event] = field(default_factory=list)
    involved: frozenset[UUID] = frozenset()
    """Who started it, submitted in it or holds a step of it: an `own` scope's cases."""


@dataclass(frozen=True)
class Dataset:
    people: dict[Group, list[Person]]
    cases: list[MockCase]
    facts: kpis.Facts
    now: datetime


def _ancestors(stages: list[Mapping[str, Any]], key: str) -> set[str]:
    after = {s["key"]: s.get("after", []) for s in stages}
    found: set[str] = set()
    todo = list(after.get(key, []))
    while todo:
        k = todo.pop()
        if k not in found:
            found.add(k)
            todo += after.get(k, [])
    return found


def _sla(stage: Mapping[str, Any]) -> int:
    return stage.get("sla_days") or DEFAULT_SLA


def _starter_groups(workflow: Mapping[str, Any], flow: Mapping[str, Any]) -> list[Group]:
    """The groups that start `flow` (the first is a preview's "initiator only")."""
    return [
        (p["department"], p["level"]) for p in flow["start"]["performers"] if "department" in p
    ] or [(d["key"], d["levels"][0]["n"]) for d in workflow["org"]["departments"][:1]]


@dataclass
class _Plan:
    """Where a case stands: which stages are done, running or closed, and their days."""

    status: cases.CaseStatus
    done: set[str]
    running: set[str]
    closed: str | None
    start: dict[str, float]
    end: dict[str, float]
    origin: datetime
    """When the case started; `start` and `end` are days after it."""

    def at(self, days: float) -> datetime:
        return self.origin + timedelta(days=days)

    def state(self, key: str) -> str:
        if key in self.done:
            return "done"
        if key == self.closed:
            return "closed"
        return "open" if key in self.running else "queued"


def _schedule(
    stages: list[Mapping[str, Any]], done: set[str], started: set[str], rng: random.Random
) -> tuple[dict[str, float], dict[str, float]]:
    """Start and end (days from the case's start) of each stage run: a stage starts when the last
    stage it waits on ends; a done stage takes 30-95% of its SLA."""
    start: dict[str, float] = {}
    end: dict[str, float] = {}
    for s in stages:  # in flow order: every stage's `after` comes before it
        k = s["key"]
        if k in started:
            waits = max((end.get(a, 0.0) for a in s.get("after", [])), default=0.0)
            start[k] = waits + rng.uniform(0, 0.5)
            if k in done:
                end[k] = start[k] + rng.uniform(0.3, 0.95) * _sla(s)
    return start, end


def _plan(stages: list[Mapping[str, Any]], now: datetime, rng: random.Random) -> _Plan:
    keys = [s["key"] for s in stages]
    by_key = {s["key"]: s for s in stages}
    fate = rng.random()
    status: cases.CaseStatus = (
        "completed" if fate < COMPLETED else "closed" if fate < COMPLETED + CLOSED else "open"
    )
    target = rng.choice(keys)
    done = set(keys) if status == "completed" else _ancestors(stages, target)
    running: set[str] = set()
    if status == "open":  # the frontier: every stage whose waits are done runs (parallel too)
        running = {k for k in keys if k not in done and set(by_key[k].get("after", [])) <= done}
    started = done | running | ({target} if status == "closed" else set())
    start, end = _schedule(stages, done, started, rng)
    if status == "open":
        # the earliest running stage has run `elapsed` days: past its SLA for an overdue case,
        # else within 80% of the tightest SLA, so no other running stage is overdue by accident
        first = min(running, key=lambda k: start[k])
        sla = by_key[first].get("sla_days")
        tightest = min(by_key[k].get("sla_days") or DEFAULT_SLA for k in running)
        if sla and rng.random() < OVERDUE:
            elapsed = sla * rng.uniform(1.15, 2.0)
        else:
            elapsed = rng.uniform(0.05, 0.8) * tightest
        origin = now - timedelta(days=start[first] + elapsed)
    else:
        if status == "closed":
            end[target] = start[target] + rng.uniform(0.2, 0.8) * _sla(by_key[target])
        origin = now - timedelta(days=max(end.values()) + rng.uniform(3, 300))
    closed = target if status == "closed" else None
    return _Plan(status, done, running, closed, start, end, origin)


@dataclass(frozen=True)
class _Cast:
    """Who works on a case."""

    group: dict[Group, list[Person]]
    initiator: Person
    rng: random.Random

    def holder(self, step: Mapping[str, Any]) -> Person | None:
        """Who holds a step: half the time the first of its group (whom a preview as that group
        is), a quarter another of it, else nobody yet (the group's unclaimed queue)."""
        performer = step.get("performer", {})
        if performer.get("initiator"):
            return self.initiator
        found = self.group.get((performer.get("department", ""), performer.get("level", 0)))
        if not found:
            return None
        roll = self.rng.random()
        if roll < 0.5:
            return found[0]
        return self.rng.choice(found[1:]) if roll < 0.75 else None


def _submitted(cast: _Cast, step: Mapping[str, Any], stage: str, at: datetime) -> cases.Event:
    by = cast.holder(step) or cast.initiator
    return cases.Event(
        "submitted",
        at,
        stage=stage,
        task=step["id"],
        task_name=step.get("name"),
        by=by.id,
        by_name=by.name,
    )


def _activity(
    stages: list[Mapping[str, Any]], plan: _Plan, cast: _Cast, now: datetime
) -> tuple[list[cases.Event], list[MockTask]]:
    """The case's activity (stage starts and ends, each step submitted) and its open steps: one
    per running stage, those before it in the stage submitted."""
    events: list[cases.Event] = []
    open_steps: list[MockTask] = []
    rng = cast.rng
    for s in stages:
        k = s["key"]
        if k not in plan.start:
            continue
        began = plan.at(plan.start[k])
        events.append(cases.Event("stage_started", began, stage=k))
        steps = list(tasks_in(stage_steps(s)))
        if k in plan.end:
            ended = plan.at(plan.end[k])
            span = ended - began
            events += [_submitted(cast, t, k, began + span * rng.uniform(0.3, 1)) for t in steps]
            kind = "stage_closed" if k == plan.closed else "stage_done"
            events.append(cases.Event(kind, ended, stage=k))
        elif steps:
            j = rng.randrange(len(steps))
            span = now - began
            events += [
                _submitted(cast, t, k, began + span * rng.uniform(0, 0.9)) for t in steps[:j]
            ]
            sla = s.get("sla_days")
            due = began + timedelta(days=sla) if sla else None
            step = steps[j]
            open_steps.append(MockTask(step["id"], step, k, began, due, cast.holder(step)))
    return sorted(events, key=lambda e: e.at), open_steps


def _case(
    slug: str, seed: int, workflow: Mapping[str, Any], flow: Mapping[str, Any], i: int,
    group: dict[Group, list[Person]], now: datetime,
) -> MockCase:  # fmt: skip
    rng = _rng(slug, seed, flow["key"], i)
    stages: list[Mapping[str, Any]] = flow["stages"]
    plan = _plan(stages, now, rng)
    pool = group.get(_starter_groups(workflow, flow)[0]) or next(iter(group.values()))
    initiator = pool[0] if rng.random() < 0.35 else rng.choice(pool)
    cast = _Cast(group, initiator, rng)
    where = place(rng)
    starts = set(cases.start_fields(workflow, flow))
    created = plan.origin
    values: dict[str, Any] = {}
    for key, f in workflow.get("fields", {}).items():
        ahead = plan.status == "open" and key in starts and f["type"] in {"date", "date_range"}
        around = now if ahead else created + timedelta(days=rng.uniform(0, 20))
        ctx = Context(where, around, ahead, rng.choice(pool).name, i)
        found = value(f, ctx, _rng(slug, seed, flow["key"], i, key))
        if found is not None:
            values[key] = found
    events, open_steps = _activity(stages, plan, cast, now)
    created_event = cases.Event("created", created, by=initiator.id, by_name=initiator.name)
    involved = (
        {initiator.id}
        | {e.by for e in events if e.by}
        | {t.assignee.id for t in open_steps if t.assignee}
    )
    return MockCase(
        code="",
        flow=flow["key"],
        n=i,
        status=plan.status,
        created_at=created,
        stages=[
            cases.Stage(
                key=s["key"],
                name=s["name"],
                department=s["department"],
                state=plan.state(s["key"]),  # type: ignore[arg-type]
                started_at=plan.at(plan.start[s["key"]]) if s["key"] in plan.start else None,
                ended_at=plan.at(plan.end[s["key"]]) if s["key"] in plan.end else None,
                via=s.get("via"),
                via_name=s.get("via_name"),
            )
            for s in stages
        ],
        values=values,
        initiator=initiator,
        open=open_steps,
        events=[created_event, *events],
        involved=frozenset(involved),
    )


def _facts(found: list[MockCase]) -> kpis.Facts:
    """The cases' stage history as `kpis.compute` reads a client's (S3-41)."""
    spans: list[kpis.CaseSpan] = []
    runs: list[kpis.Run] = []
    for c in found:
        ends = [s.ended_at for s in c.stages if s.ended_at]
        ended = None if c.status == "open" or not ends else max(ends)
        spans.append(kpis.CaseSpan(c.code, c.flow, c.created_at, ended))
        for s in c.stages:
            if s.started_at is not None:
                end_state = {"done": "completed", "closed": "closed"}.get(s.state)
                runs.append(kpis.Run(c.code, c.flow, s.key, s.started_at, s.ended_at, end_state))
    return kpis.Facts(spans, runs)


def _make(
    slug: str, workflow: Mapping[str, Any], seed: int, now: datetime, per_flow: int
) -> Dataset:
    group = people(slug, workflow, seed)
    found = [
        _case(slug, seed, workflow, flow, i, group, now)
        for flow in tasks.flat_flows(workflow)
        for i in range(1, per_flow + 1)
    ]
    # numbered as live, in the order they started; flows sharing a code pattern share its numbers
    seqs: Counter[str] = Counter()
    patterns = {f["key"]: f["case_code"]["pattern"] for f in workflow.get("flows", [])}
    for c in sorted(found, key=lambda c: c.created_at):
        key = tasks.counter_key(patterns[c.flow])
        seqs[key] += 1
        c.code = tasks.case_code(patterns[c.flow], seqs[key])
        c.open = [
            MockTask(f"{t.step['id']}~{c.code}", t.step, t.stage, t.created, t.due, t.assignee)
            for t in c.open
        ]
    found.sort(key=lambda c: c.created_at, reverse=True)  # newest first, as the case list
    return Dataset(group, found, _facts(found), now)


_MADE: OrderedDict[tuple, Dataset] = OrderedDict()
_MADE_MAX = 8  # datasets kept, per API process


def anchor(day: date) -> datetime:
    """The mock data's "now": midnight (UTC) of `day`."""
    return datetime.combine(day, time(), UTC)


def dataset(
    slug: str, workflow: Mapping[str, Any], seed: int, day: date,
    per_flow: int = PER_FLOW,
) -> Dataset:  # fmt: skip
    """The mock dataset of `workflow`, remembered per API process by its content."""
    digest = hashlib.sha256(json.dumps(workflow, sort_keys=True, default=str).encode()).digest()
    key = (slug, digest, seed, day, per_flow)
    found = _MADE.get(key)
    if found is None:
        found = _MADE[key] = _make(slug, workflow, seed, anchor(day), per_flow)
        while len(_MADE) > _MADE_MAX:
            _MADE.popitem(last=False)
    _MADE.move_to_end(key)
    return found
