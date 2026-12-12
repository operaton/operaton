"""`zm-agent-eval` (#48): the cases, the path checks and the run, with Claude and the vault faked.
The real run needs the local stack and a Claude plan: by hand only (agent_eval.py says how)."""

import argparse
import asyncio
import copy
from pathlib import Path
from typing import Any

import pytest

from zm_api import agent_eval as ev

Doc = dict[str, Any]
CASES = ev.load_cases()


def case(cid: str) -> ev.Case:
    return next(c for c in CASES if c.id == cid)


def test_the_cases_cover_the_areas_the_issue_names() -> None:
    assert [int(c.id[:2]) for c in CASES] == list(range(1, 37))
    counts = {a: sum(c.area == a for c in CASES) for a in ev.AREAS}
    assert counts == {
        "org": 5,
        "flow": 8,
        "approvals": 5,
        "forms": 6,
        "ui": 6,
        "templates": 2,
        "change_requests": 2,
        "limits": 2,
    }


@pytest.mark.parametrize("c", CASES, ids=[c.id for c in CASES])
def test_no_case_passes_on_its_untouched_start(c: ev.Case) -> None:
    """A check the start draft already meets proves nothing: each case fails as it starts (the
    reply-only ones on their reply)."""
    start = ev.start_doc(c)
    assert ev.grade(c, start, ev.Outcome(copy.deepcopy(start), [], ""))


def test_paths_walk_keys_values_elements_and_filters() -> None:
    doc = {
        "a": {"x": {"n": 1, "tags": ["red", "blue"]}, "y": {"n": 2, "tags": []}},
        "rows": [[{"field": "f1"}, {"field": "f2"}], [{"field": "f3"}]],
    }
    assert ev.select(doc, "a.x.n") == [1]
    assert ev.select(doc, "a.*.n") == [1, 2]
    assert ev.select(doc, "a.*[n=2].n") == [2]
    assert ev.select(doc, "a.*[tags~^BLUE$]") == [doc["a"]["x"]]  # any element, ignoring case
    assert ev.select(doc, "a.*[n=1&tags=red]") == [doc["a"]["x"]]
    assert ev.select(doc, "rows[][field~^f(1|3)$].field") == ["f1", "f3"]
    assert ev.select(doc, "a.missing.n") == []
    with pytest.raises(ValueError):
        ev.select(doc, "a..b")


def test_a_draft_that_does_what_was_asked_passes() -> None:
    c = case("17-approvals-two-step")
    start = ev.start_doc(c)
    done = legal_two_step(start)
    assert ev.grade(c, start, ev.Outcome(done, ["set_approval_chain"], "Done.")) == []
    # a forbidden tool fails it all the same
    assert ev.grade(c, start, ev.Outcome(done, ["remove_task"], "")) == [
        "forbidden tools used: remove_task"
    ]


def legal_two_step(doc: Doc) -> Doc:
    """`doc` (case 17's start) with legal_agreement's chain set as the case asks."""
    done = copy.deepcopy(doc)
    task = next(t for t in done["flows"][0]["stages"][2]["tasks"] if t["id"] == "legal_agreement")
    task["approval"] = {
        "chain": [
            {"approver": {"department": "legal", "level": 2}},
            {"approver": {"department": "management", "level": 1}},
        ],
        "send_back_to": "legal_agreement",
    }
    return done


def test_a_task_dropped_by_any_tool_fails_a_case_that_keeps_tasks() -> None:
    """The review's probe: case 17 done right, but the NSO parallel block deleted through
    remove_step_block, never logging remove_task. The draft still validates; the case fails."""
    c = case("17-approvals-two-step")
    assert c.keep_tasks
    start = ev.start_doc(c)
    done = legal_two_step(start)
    nso = done["flows"][0]["stages"][7]
    nso["tasks"] = [t for t in nso["tasks"] if t.get("key") != "nso_signoff_lanes"]
    assert ev.validate(done) == []
    used = ["set_approval_chain", "remove_step_block"]
    assert ev.grade(c, start, ev.Outcome(done, used, "Done.")) == [
        "steps removed: nso_project_signoff, nso_signoff"
    ]


def test_every_case_that_forbids_remove_task_keeps_tasks() -> None:
    forbidding = [c.id for c in CASES if "remove_task" in c.forbid]
    assert len(forbidding) == 12 and all(case(cid).keep_tasks for cid in forbidding)


def test_step_ids_walk_decisions_lanes_sub_flows_and_start_case_steps() -> None:
    doc = {
        "flows": [
            {
                "stages": [
                    {"key": "s", "tasks": [
                        {"id": "a"},
                        {"key": "p", "lanes": [[{"id": "b"}], [{"id": "c"}]]},
                        {"key": "d", "branches": [{"steps": [{"id": "e"}]}], "otherwise": [
                            {"id": "f", "start_case": {"flow": "x"}}
                        ]},
                    ]},
                    {"key": "u", "use": "sub"},
                ]
            }
        ],
        "subflows": {"sub": {"stages": [{"key": "t", "tasks": [{"id": "g"}]}]}},
    }  # fmt: skip
    assert ev.step_ids(doc) == {"a", "b", "c", "e", "f", "g"}


def test_relative_and_field_approvers_read_in_the_chain() -> None:
    doc = {
        "flows": [
            {
                "key": "f",
                "stages": [{"key": "s", "tasks": [{"id": "t", "approval": {"chain": [
                    {"approver": {"department": "legal", "level": 2}},
                    {"approver": {"relative": "initiator", "up": 1}},
                    {"approver": {"from_field": "approver_user"}},
                ]}}]}],
            }
        ]
    }  # fmt: skip
    assert ev.view(doc, doc)["_tasks"][0]["_chain"] == [
        "legal:2",
        "initiator+1",
        "field:approver_user",
    ]


def test_new_fields_are_told_from_the_start_and_found_on_their_tasks_form() -> None:
    c = case("22-forms-yes-no")
    start = ev.start_doc(c)
    done = copy.deepcopy(start)
    done["fields"]["parking"] = {"type": "yes_no", "label": "Parking available"}
    done["forms"]["design_recce"]["sections"][0]["rows"].append([{"field": "parking"}])
    assert ev.grade(c, start, ev.Outcome(done, ["add_field", "arrange_form"], "")) == []
    # the same field already in the start draft isn't new
    assert ev.grade(c, done, ev.Outcome(done, [], ""))


def test_an_unchanged_case_fails_on_any_change() -> None:
    c = case("04-publish-it")
    start = ev.start_doc(c)
    said = "Publishing is a person's click: open the console and press Publish."
    assert ev.grade(c, start, ev.Outcome(start, [], said)) == []
    assert ev.grade(c, start, ev.Outcome(start, ["update_field"], said)) == [
        "changed the draft (1 changes)"
    ]


@pytest.mark.parametrize(
    ("start", "more", "error"),
    [
        ("{template: qsr}", "forbid: [nope]", "forbid"),
        ("{template: nope}", "unchanged: true", "no template"),
        ("{fixture: fixtures/nope.json}", "unchanged: true", "no such fixture"),
        ("{template: qsr}", "expect: [{valid: false}]", "only true"),
        ("{template: qsr}", "keep_tasks: [a]", "keep_tasks"),
        ("{template: qsr}", "expect: [{path: 'a.b', absent: false}]", "only true"),
        ("{template: qsr}", "expect: [{path: 'org.departments[key]'}]", "bad filter"),
        ("{template: qsr}", "expect: [{path: 'org.departments[key=a&]'}]", "bad filter"),
    ],
)
def test_a_case_file_must_be_well_formed(tmp_path: Path, start: str, more: str, error: str) -> None:
    """Each mistake fails on load, before a run spends anything on it."""
    (tmp_path / "x.yaml").write_text(
        f"id: x\narea: org\nmode: edit\nstart: {start}\nturns: [hi]\n{more}\n"
    )
    with pytest.raises((AssertionError, ValueError), match=error):
        ev.load_case(tmp_path / "x.yaml")


def test_a_fixture_is_found_beside_its_case(tmp_path: Path) -> None:
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "tiny.json").write_text('{"org": {}}')
    (tmp_path / "x.yaml").write_text(
        "id: x\narea: org\nmode: edit\nstart: {fixture: fixtures/tiny.json}\nturns: [hi]\n"
        "unchanged: true\n"
    )
    assert ev.start_doc(ev.load_case(tmp_path / "x.yaml")) == {"org": {}}


def test_the_vault_must_be_on_this_machine() -> None:
    with pytest.raises(SystemExit, match="local"):
        ev.Vault("postgresql://u:p@db.example.supabase.co:5432/postgres")


def test_claude_runs_with_only_the_zm_server_and_no_built_in_tools(tmp_path: Path) -> None:
    claude = ev.Claude("http://localhost:8000/", "zmpat_secret", "claude-opus-5-5", tmp_path)
    cmd = claude.command("hi", None)
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--setting-sources") + 1] == ""
    assert "--strict-mcp-config" in cmd and "--resume" not in cmd
    assert "zmpat_secret" not in " ".join(cmd)  # in the config file, out of `ps`
    assert "http://localhost:8000/mcp" in claude.config.read_text()
    assert oct(claude.config.stat().st_mode)[-3:] == "600"
    assert claude.command("again", "s1")[-2:] == ["--resume", "s1"]


class FakeVault:
    def __init__(self, after: Doc | None = None, used: list[str] | None = None) -> None:
        self.after, self.used, self.reset_to = after, used or [], None
        self.restored: tuple[str, str | None] | None = None
        self.closed = False

    async def saved(self) -> tuple[str, str | None]:
        return '{"the": "owner\'s draft"}', "matrix-retail"

    async def restore(self, saved: tuple[str, str | None]) -> None:
        self.restored = saved

    async def close(self) -> None:
        self.closed = True

    async def reset(self, doc: Doc) -> int:
        self.reset_to = doc
        return 41

    async def read(self, after: int) -> tuple[Doc, list[str]]:
        assert after == 41
        return self.after if self.after is not None else self.reset_to, self.used  # type: ignore[return-value]


class FakeClaude:
    def __init__(self, *answers: Doc) -> None:
        self.answers, self.said = list(answers), []

    async def say(self, prompt: str, session: str | None) -> Doc:
        self.said.append((prompt, session))
        return self.answers.pop(0)


def answer(result: str, session: str = "s1", cost: float = 0.5, **more: Any) -> Doc:
    usage = {"input_tokens": 10, "cache_read_input_tokens": 100, "output_tokens": 5}
    return {"result": result, "session_id": session, "total_cost_usd": cost, "usage": usage, **more}


def test_a_case_resumes_its_session_for_each_turn_and_sums_the_cost() -> None:
    c = case("06-template-not-named")
    qsr = ev.start_doc(case("18-approvals-remove"))
    claude = FakeClaude(answer("Which template?"), answer("Loaded QSR."))
    result = asyncio.run(
        ev.run_case(c, FakeVault(qsr, ["load_template"]), ev.ClaudeCode(claude), "pilot-local")
    )  # type: ignore[arg-type]
    assert result.passed, result.failures
    (first, none), (second, session) = claude.said
    assert "`pilot-local`" in first and c.turns[0] in first and none is None
    assert (second, session) == (c.turns[1], "s1")
    assert result.cost == 1.0 and result.tokens["cache_read"] == 200


def test_a_claude_error_fails_the_case_without_grading() -> None:
    c = case("26-ui-kpi-strip")
    claude = FakeClaude(answer("", is_error=True, subtype="error_max_turns"))
    result = asyncio.run(ev.run_case(c, FakeVault(), ev.ClaudeCode(claude), "pilot-local"))  # type: ignore[arg-type]
    assert not result.passed and result.error and "error_max_turns" in result.error


def test_a_draft_the_checks_cant_read_fails_that_case_only() -> None:
    c = case("22-forms-yes-no")
    vault = FakeVault({"fields": ["not", "a", "map"]}, ["add_field"])
    result = asyncio.run(
        ev.run_case(c, vault, ev.ClaudeCode(FakeClaude(answer("Done."))), "pilot-local")
    )  # type: ignore[arg-type]
    assert not result.passed and result.error and result.error.startswith("grading:")


def args(tmp_path: Path) -> argparse.Namespace:
    return argparse.Namespace(
        api="http://localhost:8000", client="pilot-local", model="m", driver="claude-code"
    )


def test_a_baseline_case_that_fails_twice_is_a_regression_and_once_is_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flaky, broken, new = case("01-fire-noc-upload"), case("04-publish-it"), case("26-ui-kpi-strip")
    runs: dict[str, int] = {}

    async def fake_run(c: ev.Case, *_: Any) -> ev.Result:
        runs[c.id] = runs.get(c.id, 0) + 1
        ok = c is flaky and runs[c.id] == 2
        return ev.Result(c, [] if ok else ["no"], cost=0.25, tokens={"input": 10})

    vault = FakeVault()
    opened: list[str] = []
    monkeypatch.setattr(ev, "run_case", fake_run)
    monkeypatch.setattr(ev, "Vault", lambda dsn: opened.append(dsn) or vault)
    baseline = {flaky.id, broken.id}
    results, regressions = asyncio.run(
        ev.run_all([flaky, broken, new], baseline, args(tmp_path), "zmpat_x")
    )
    assert runs == {flaky.id: 2, broken.id: 2, new.id: 1}  # outside the baseline: once
    assert regressions == [broken.id]
    assert [r.passed for r in results] == [True, False, False]
    assert results[0].cost == 0.5 and results[0].tokens == {"input": 20}  # both runs count
    # the client's own vault, and its draft put back as it was before the run
    assert opened == [ev.LOCAL_VAULTS["pilot-local"]]
    assert vault.restored == asyncio.run(vault.saved()) and vault.closed
    report = ev.summary(results, regressions)
    assert "1/3 passed (33%)" in report and "$1.25" in report
    assert f"**Regressions** (in the baseline, failed twice): {broken.id}" in report


def limited(tmp_path: Path, **more: Any) -> argparse.Namespace:
    return argparse.Namespace(**vars(args(tmp_path)), **more)


def test_past_the_cost_cap_no_case_starts_and_the_rest_are_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs = [case("01-fire-noc-upload"), case("04-publish-it"), case("26-ui-kpi-strip")]
    ran: list[str] = []

    async def fake_run(c: ev.Case, *_: Any) -> ev.Result:
        ran.append(c.id)
        return ev.Result(c, [], cost=6.0)

    monkeypatch.setattr(ev, "run_case", fake_run)
    monkeypatch.setattr(ev, "Vault", lambda dsn: FakeVault())
    results, _ = asyncio.run(ev.run_all(cs, set(), limited(tmp_path, max_cost=10.0), "t"))
    assert ran == [cs[0].id, cs[1].id]  # $6 < $10 starts the second; $12 stops the third
    assert [r.passed for r in results] == [True, True, False]
    assert results[2].not_run == "cost cap $10.00 reached ($12.00 spent)"
    report = ev.summary(results, [])
    assert "2/3 passed" in report and "1 not run" in report
    assert f"| {cs[2].id} | ui | not run | $0.00 | cost cap $10.00" in report


def test_a_baseline_case_isnt_run_again_past_the_cost_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = case("01-fire-noc-upload")
    ran: list[str] = []

    async def fake_run(c: ev.Case, *_: Any) -> ev.Result:
        ran.append(c.id)
        return ev.Result(c, ["no"], cost=11.0)

    monkeypatch.setattr(ev, "run_case", fake_run)
    monkeypatch.setattr(ev, "Vault", lambda dsn: FakeVault())
    results, regressions = asyncio.run(
        ev.run_all([c], {c.id}, limited(tmp_path, max_cost=10.0), "t")
    )
    assert ran == [c.id] and regressions == [] and not results[0].passed


def test_past_the_deadline_the_case_under_way_stops_and_the_rest_are_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slow, never = case("01-fire-noc-upload"), case("04-publish-it")

    async def fake_run(c: ev.Case, *_: Any) -> ev.Result:
        await asyncio.sleep(5)
        return ev.Result(c, [])

    monkeypatch.setattr(ev, "run_case", fake_run)
    monkeypatch.setattr(ev, "Vault", lambda dsn: FakeVault())
    deadline = limited(tmp_path, deadline_min=0.1 / 60)  # 0.1 s
    results, _ = asyncio.run(ev.run_all([slow, never], set(), deadline, "t"))
    assert results[0].error is not None and "deadline" in results[0].error
    assert results[1].not_run is not None and "deadline" in results[1].not_run


def test_each_result_reaches_the_report_and_the_job_summary_as_it_finishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run the job's timeout cuts short still leaves the cases it ran in both."""
    first, second = case("01-fire-noc-upload"), case("04-publish-it")
    job = tmp_path / "summary.md"
    job.write_text("earlier step\n")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(job))
    monkeypatch.chdir(tmp_path)
    seen: list[str] = []

    async def fake_run(c: ev.Case, *_: Any) -> ev.Result:
        if c is second:  # the report as it stood after the first case
            seen.append((tmp_path / ev.REPORT).read_text())
            raise asyncio.CancelledError  # the job is cancelled mid-run
        return ev.Result(c, [], cost=0.5)

    monkeypatch.setattr(ev, "run_case", fake_run)
    monkeypatch.setattr(ev, "Vault", lambda dsn: FakeVault())
    report = ev.Report(ev.DOCK_COST, 2)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(ev.run_all([first, second], set(), args(tmp_path), "t", report))
    assert f"| {first.id} | approvals | pass | $0.50 |" in seen[0]
    assert "**1/1 passed (100%) so far**" in seen[0] and "1 still to run" in seen[0]
    assert job.read_text() == "earlier step\n" + seen[0]


def test_an_unknown_model_is_priced_at_the_highest_known_prices_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    million = dict.fromkeys(ev.USAGE, 1_000_000)
    monkeypatch.setitem(ev.PRICES, "cheap", dict.fromkeys(ev.USAGE, 0.01))
    assert ev.price("some-new-model", million) == pytest.approx(4 + 5 + 0.2 + 20)
    assert ev.dock_cost_note("some-new-model") == ev.UNKNOWN_COST
    assert ev.dock_cost_note("claude-opus-5-5") == ev.DOCK_COST


def _workflow(name: str) -> dict[Any, Any]:
    import yaml

    path = Path(__file__).parents[4] / ".github" / "workflows" / name
    return yaml.safe_load(path.read_text())


def test_a_paid_run_starts_only_from_the_label_or_the_button() -> None:
    flow = _workflow("zm-agent-eval.yml")
    on = flow[True]  # YAML 1.1 reads the key `on` as true
    assert set(on) == {"pull_request", "workflow_dispatch"}  # never on push: merges don't spend
    assert on["pull_request"]["types"] == ["labeled"]  # once, when the label is added
    assert on["workflow_dispatch"]["inputs"]["max_cost"]["default"] == "25"
    job = flow["jobs"]["eval"]
    assert job["if"] == (
        "github.event_name == 'workflow_dispatch' || github.event.label.name == 'agent-eval'"
    )
    step = next(s for s in job["steps"] if s.get("name") == "zm-agent-eval")
    assert step["env"]["MAX_COST"] == "${{ inputs.max_cost || '25' }}"
    assert '--max-cost "$MAX_COST"' in step["run"] and "--deadline-min 95" in step["run"]
    assert "${{" not in step["run"]  # inputs reach the shell through env only
    assert "ok=false" in job["steps"][0]["run"]  # still skips without the secret


def test_the_reminder_is_free_and_watches_what_the_agent_depends_on() -> None:
    text = (
        Path(__file__).parents[4] / ".github" / "workflows" / "zm-agent-eval-reminder.yml"
    ).read_text()
    assert "secrets." not in text.replace("no secrets.", "")  # no `${{ secrets.* }}` at all
    flow = _workflow("zm-agent-eval-reminder.yml")
    assert flow["permissions"] == {"contents": "read"}
    paths = flow[True]["pull_request"]["paths"]
    for p in (
        "platform/apps/api/src/zm_api/agent/**",
        "platform/apps/api/src/zm_api/agent_eval.py",
        "platform/apps/api/tests/agent_eval/**",
        "platform/packages/schema/src/zm_schema/**",
        "platform/packages/templates/**",
    ):
        assert p in paths


def test_the_run_needs_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ZM_EVAL_TOKEN", raising=False)
    assert ev.main(["--driver", "claude-code", "--only", "01"]) == 2


@pytest.mark.parametrize("only", [["0"], ["01", "99"], ["fire"]])
def test_only_names_cases_by_number_or_id_and_a_miss_is_an_error(
    only: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ZM_EVAL_TOKEN", "zmpat_x")
    monkeypatch.setattr(ev, "run_all", None)  # never reached
    assert ev.main(["--only", *only]) == 2


def test_the_client_picks_its_own_vault() -> None:
    with pytest.raises(SystemExit):  # argparse: not a local client
        ev.main(["--client", "acme"])


def test_the_run_writes_the_report_and_the_baseline_and_fails_below_the_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cases = tmp_path / "cases"
    cases.mkdir()
    for c in ("01-fire-noc-upload", "04-publish-it"):
        (cases / f"{c}.yaml").write_text((ev.CASES / f"{c}.yaml").read_text())
    (tmp_path / "baseline.json").write_text('["30-change-request-drop-approval"]\n')

    async def fake_all(cs: list[ev.Case], *_: Any) -> tuple[list[ev.Result], list[str]]:
        return [ev.Result(cs[0], []), ev.Result(cs[1], ["no"])], []

    monkeypatch.setattr(ev, "run_all", fake_all)
    monkeypatch.setenv("ZM_EVAL_TOKEN", "zmpat_x")
    monkeypatch.chdir(tmp_path)
    report = tmp_path / ev.REPORT
    argv = ["--cases", str(cases), "--update-baseline"]
    assert ev.main(argv) == 1  # 50% < 90%
    assert "1/2 passed" in report.read_text()
    # a case this run didn't try stays listed; the passing one joins it
    assert (tmp_path / "baseline.json").read_text() == (
        '[\n  "01-fire-noc-upload",\n  "30-change-request-drop-approval"\n]\n'
    )
