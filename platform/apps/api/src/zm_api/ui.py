"""`GET /app/ui` (#27): the active release's screens for the signed-in user.

The shell draws whatever this returns, so department filtering happens here, before the browser
sees anything (§16). A nav item is sent when its `visible_to` admits the user
(`zm_schema.audience`, #56): `"*"`, one of their departments, or `"<dept>:<n>"` at level n or
above. A page is sent when a nav item the user can see points at it, or when no nav item points
at it at all (`case` pages, pages only linked to), and, if it has a `visible_to` of its own, that
admits them too; a nav item to a page they can't open isn't sent either.

Each flow carries its start form (#170) when `tasks.start_case` would let the user start it (the
same `tasks.startable_flow` rule), as it validates it; it is read from the release's forms, so a
release published before #170 gets it too.
"""

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from zm_api import preview, releases, tasks
from zm_api.brand import SESSION_TTL, BrandOut, brand_out
from zm_api.context import ClientCtx, Preview, Viewer, client_router
from zm_api.errors import Forbidden, NotFound
from zm_api.releases import ReleaseRow
from zm_api.tasks_routes import FormOut
from zm_schema import WorkflowV1, audience, flat_stage_models, flat_stages, group_id
from zm_schema.models import Apps, NavItem, Page
from zm_schema.semantics import stage_tasks
from zm_schema.versioning import upgrade


class UiClient(BaseModel):
    name: str
    theme: str
    """Theme preset key (D19), e.g. `quartz`."""
    accent: str | None
    """The client's default accent; null = the preset's own. A user's own choice wins."""
    brand: BrandOut | None = None
    """Its logo, mark and images behind links signed for the session (S3-39)."""


class UiRelease(BaseModel):
    version: int


class UiStage(BaseModel):
    key: str
    name: str
    department: str
    sla_days: int | None = None
    """Days a case may spend in the stage before it shows as overdue (S2-29)."""
    after: list[str] = []
    """Stage keys that must finish first (the flow map's arrows, #53)."""
    via: str | None = None
    """The sub-flow use holding the stage, or None (S3-54)."""
    via_name: str | None = None
    """That sub-flow's name: the group label over its stages."""
    short: str | None = None
    """A short name for tight places (S3-40); null: the name."""
    icon: str | None = None
    """A Lucide icon name (S3-40); null: a generic icon."""


class UiField(BaseModel):
    key: str
    label: str
    type: str


class UiStatus(BaseModel):
    key: str
    label: str


class UiFlow(BaseModel):
    key: str
    name: str
    case_label: str
    """What one case is called, e.g. "Site"."""
    case_code: str
    """The case code pattern, e.g. `MX-{seq:4}`: the shell finds a case's flow from its code."""
    stages: list[UiStage]
    start_fields: list[UiField]
    """The start form's fields in form order, so blocks can label and order case columns."""
    start_form: FormOut | None
    """The start form as `POST /app/cases` validates it for this user, without sections hidden
    from their level; null when they may not start the flow."""
    document_fields: list[UiField] = []
    """The flow's document fields the user may see, in flow order (the document checklist, #53):
    those placed on its start form and its steps' forms."""
    statuses: list[UiStatus] = []
    """The flow's business statuses in flow order: the case table's status filter offers each."""


class AppUi(BaseModel):
    client: UiClient
    release: UiRelease
    nav: list[NavItem]
    pages: list[Page]
    flows: list[UiFlow]


def form_fields(wf: WorkflowV1, form: str) -> list[UiField]:
    """A form's fields in form order."""
    return [
        UiField(key=c.field, label=wf.fields[c.field].label, type=wf.fields[c.field].type)
        for section in wf.forms[form].sections
        for row in section.rows
        for c in row
    ]


def document_fields(wf: WorkflowV1, flow: Any, hidden: set[str]) -> list[UiField]:
    """A flow's document fields, start form first then its steps' forms in stage order, each once,
    without those hidden from the user (#53)."""
    forms = [flow.start.form] + [
        t.form for s in flat_stage_models(wf, flow) for t, _, _ in stage_tasks(s, "") if t.form
    ]
    seen: dict[str, UiField] = {}
    for form in forms:
        for field in form_fields(wf, form):
            if field.type == "document" and field.key not in hidden:
                seen.setdefault(field.key, field)
    return list(seen.values())


def start_form(
    release: ReleaseRow,
    flow_key: str,
    levels: Mapping[str, int],
    groups: set[str] | None = None,
) -> FormOut | None:
    """The flow's start form as this user fills it; None when `POST /app/cases` would refuse
    them (`tasks.startable_flow`) or the release has no start form for the flow."""
    try:
        tasks.startable_flow(
            release,
            flow_key,
            {group_id(d, n) for d, n in levels.items()} if groups is None else groups,
        )
    except (NotFound, Forbidden):
        return None
    form = release.forms.get(f"start:{flow_key}")
    return None if form is None else FormOut(**tasks.visible_form(form, levels))


def ui_stages(workflow: Mapping[str, Any], flow: Mapping[str, Any]) -> list[UiStage]:
    """A flow's stages with each sub-flow use expanded (S3-54). A use has no node of its own, so
    its arrows move to the stages: what ran `after` the use follows the sub-flow's last stages,
    and the sub-flow's first stages follow what the use followed."""
    flat = flat_stages(workflow, flow)
    uses = {e["key"]: e for e in flow["stages"] if "use" in e}

    def exits(use: str) -> list[str]:
        inner = [s for s in flat if s["via"] == use]
        return [s["key"] for s in inner if not any(s["key"] in o.get("after", []) for o in inner)]

    out = []
    for s in flat:
        after = s.get("after", [])
        if not after and s["via"]:
            after = uses[s["via"]].get("after", [])
        resolved = [k for a in after for k in (exits(a) if a in uses else [a])]
        out.append(
            UiStage(
                key=s["key"],
                name=s["name"],
                department=s["department"],
                sla_days=s.get("sla_days"),
                after=resolved,
                via=s["via"],
                via_name=s["via_name"],
                short=s.get("short"),
                icon=s.get("icon"),
            )
        )
    return out


def visible_ui(
    client_name: str,
    release: ReleaseRow,
    levels: Mapping[str, int],
    groups: set[str] | None = None,
    slug: str | None = None,
) -> AppUi:
    """`levels`: department → the user's level in it (`tasks.person`); `groups`: all their
    candidate groups, role groups included (default: their levels' groups)."""
    apps = Apps.model_validate(release.ui)
    wf = WorkflowV1.model_validate(  # a release before schema v2 is stored as v1 (#214)
        upgrade(dict(release.workflow)), context={"structural_only": True}
    )
    opens = {p.key for p in apps.pages if audience.admits(p.visible_to, levels)}
    nav = [n for n in apps.nav if audience.admits(n.visible_to, levels) and n.page in opens]
    hidden = tasks.hidden_fields(release.workflow, levels)
    shown, linked = {n.page for n in nav}, {n.page for n in apps.nav}
    flows_raw = {f["key"]: f for f in release.workflow["flows"]}
    flows = [
        UiFlow(
            key=f.key,
            name=f.name,
            case_label=f.case_label,
            case_code=f.case_code.pattern,
            stages=ui_stages(release.workflow, flows_raw[f.key]),
            start_fields=form_fields(wf, f.start.form),
            start_form=start_form(release, f.key, levels, groups),
            document_fields=document_fields(wf, f, hidden),
            statuses=[UiStatus(key=x.key, label=x.label) for x in f.statuses],
        )
        for f in wf.flows
    ]
    return AppUi(
        client=UiClient(
            name=client_name,
            theme=apps.theme,
            accent=apps.accent,
            brand=None if slug is None else brand_out(slug, release.ui, SESSION_TTL),
        ),
        release=UiRelease(version=release.version),
        nav=nav,
        pages=[p for p in apps.pages if p.key in opens and (p.key in shown or p.key not in linked)],
        flows=flows,
    )


routes = client_router()


@routes.get("/ui")
async def app_ui(ctx: ClientCtx, uid: Viewer) -> AppUi:
    """The active release's nav, pages and flows, filtered to the user's departments, with the
    start forms of the flows they may start. Under a preview token (#42): the draft's, as
    publishing it now would make them, for the role. 401 once the user is deactivated."""
    if isinstance(uid, Preview):
        view = await preview.open_view(ctx, uid)
        return visible_ui(ctx.client.name, view.release, view.levels, slug=ctx.client.slug)
    async with ctx.db.connect() as conn:
        me = await tasks.person(conn, uid)
        release = await releases.active_release(conn)
    if release is None:
        raise NotFound("Nothing has been published yet")
    return visible_ui(ctx.client.name, release, me.levels, me.groups, slug=ctx.client.slug)
