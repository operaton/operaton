/* Generated from workflow.schema.json by json-schema-to-typescript. Do not edit: run `uv run zm-schema export && pnpm --filter @zm/schema gen`. */

/**
 * One client's `workflow.json` (the class keeps its v1 name; documents are schema v2).
 */
export interface WorkflowV1 {
  schema_version: 4;
  org: Org;
  /**
   * @minItems 1
   */
  flows: [Flow, ...Flow[]];
  subflows?: {
    [k: string]: Subflow;
  };
  fields?: {
    [k: string]: FieldDef;
  };
  forms?: {
    [k: string]: Form;
  };
  apps?: Apps;
  kpis?: Kpi[];
  /**
   * Over whose cases the client's KPIs are counted (S3-41); absent: `viewer`. A KPI's own
   * `scope` wins.
   */
  kpi_scope?: ("viewer" | "client" | "switchable") | null;
  date_rules?: DateRule[];
  /**
   * Master data lists (S3-56): their columns; their rows are the client's data.
   */
  lists?: DataList[];
  /**
   * Rule tables (#228): matrices such as region × category × amount → approver level.
   */
  rules?: {
    [k: string]: RuleTable;
  };
  /**
   * Events from outside (issue 244): webhooks a wait step can wait for.
   */
  events?: EventDef[];
}
export interface Org {
  /**
   * @minItems 1
   */
  departments: [Department, ...Department[]];
  roles?: Role[];
  /**
   * Issue 256, opt-in: set only for region-wise groups (`region_from` approvers); none, and
   * no region group, column or approver exists.
   */
  regions?: Region[];
  /**
   * Issue 257; unset: Asia/Kolkata, Sunday off.
   */
  calendar?: Calendar | null;
}
export interface Department {
  /**
   * Department key; Operaton candidate groups are derived as `<key>__L<n>`.
   */
  key: string;
  name: string;
  /**
   * Contiguous from 1 (L1 = most junior).
   *
   * @minItems 1
   */
  levels: [Level, ...Level[]];
}
export interface Level {
  n: number;
  name: string;
  /**
   * Which cases this level sees (#56, S3-D4): `own` (started, submitted in, or with an open
   * task of theirs), `department` (own, plus every case that has reached a stage of the
   * department) or `all`. Someone in several departments gets the widest of their levels.
   */
  scope?: "own" | "department" | "all";
}
export interface Role {
  /**
   * Operaton group `role__<key>`.
   */
  key: string;
  name: string;
  /**
   * Display only: the department it sits in, if any.
   */
  department?: string | null;
}
export interface Region {
  /**
   * Operaton groups `<dept>__L<n>__r_<key>` (issue 256).
   */
  key: string;
  name: string;
}
/**
 * Issue 257: the client's working week, for `count: working` SLAs and the dates people see.
 * Holidays are data (`app.holidays`), not part of the workflow.
 */
export interface Calendar {
  /**
   * IANA name: deadlines and the times people see are in it.
   */
  timezone?: string;
  /**
   * The days nobody works, e.g. ["sat", "sun"].
   *
   * @maxItems 6
   */
  weekly_off?:
    | []
    | ["mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun"]
    | ["mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun", "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun"]
    | [
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun"
      ]
    | [
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun"
      ]
    | [
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun"
      ]
    | [
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun",
        "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun"
      ];
  /**
   * With regions set: a `select` field whose option ids are the region keys; a regional
   * holiday then moves only the deadlines of cases in that region. None: company-wide only.
   */
  region_field?: string | null;
}
export interface Flow {
  key: string;
  name: string;
  /**
   * What one case is called, e.g. "Site".
   */
  case_label: string;
  case_code: CaseCode;
  start: Start;
  /**
   * @minItems 1
   */
  stages: [Stage | SubflowUse, ...(Stage | SubflowUse)[]];
  /**
   * Who may repair a case of this flow (move it to a stage, skip a stage, reopen it, #243): a
   * user in the department of an entry at its level or above. Unset: the top level of the
   * `management` department; without that department, only platform owners.
   */
  repair_by?: LevelPerformer[] | null;
  /**
   * Who may reassign or delegate this flow's steps (#232). Unset: `level_above`.
   */
  reassign?: ReassignPolicy | null;
  /**
   * Who may correct a submitted value (#260). Unset: client admins only.
   */
  correct_by?: (LevelPerformer | RolePerformer)[] | null;
  /**
   * Cases of this flow start by themselves, every period (issue 246).
   */
  schedule?: Schedule | null;
  /**
   * The business statuses a case of this flow passes through, set by `sets_status` (#231).
   */
  statuses?: StatusDef[];
  /**
   * Withdraw and hold a running case (issue 220). Unset: neither.
   */
  controls?: FlowControls | null;
  /**
   * Who hears about what (#231). Unset: the defaults (task assigned to its performer in the
   * app, approved and rejected to the initiator by email, escalated to its targets in the app);
   * `[]`: nobody.
   */
  notify?: NotifyRule[] | null;
  /**
   * Watch rules over the whole flow (issue 249): each runs in the stages that can change a
   * field it reads. Notify only: a step needs a stage's watch.
   */
  watch?: Watch[];
  /**
   * Who a person may escalate an open step of this flow to, by hand (issue 248): the step
   * stays open and the target gets an "Escalation" task with the reason. Unset: steps can't be
   * escalated by hand (and the flow's stage processes compile without the escalation event).
   */
  escalate_to?: ["next_level" | DeptLevel | RolePerformer, ...("next_level" | DeptLevel | RolePerformer)[]] | null;
  /**
   * Steps the console or a client admin may send to many running cases at once (issue 248).
   */
  broadcasts?: Broadcast[];
}
export interface CaseCode {
  /**
   * e.g. `MX-{seq:4}`; must contain `{seq:N}`.
   */
  pattern: string;
}
export interface Start {
  /**
   * @minItems 1
   */
  performers: [
    LevelPerformer | InitiatorPerformer | FieldPerformer | PeopleFromFieldPerformer | RolePerformer,
    ...(LevelPerformer | InitiatorPerformer | FieldPerformer | PeopleFromFieldPerformer | RolePerformer)[]
  ];
  form: string;
}
export interface LevelPerformer {
  department: string;
  level: number;
  /**
   * Higher levels of the same department may also do the task.
   */
  or_above?: boolean;
}
export interface InitiatorPerformer {
  /**
   * The person who started the case.
   */
  initiator: true;
}
export interface FieldPerformer {
  /**
   * A `user`-type field filled earlier in the case.
   */
  from_field: string;
}
export interface PeopleFromFieldPerformer {
  /**
   * A `user` field with `multiple: true`: each person named in it may take the task (#250).
   */
  people_from_field: string;
}
export interface RolePerformer {
  /**
   * A role of org.roles: whoever holds it when the task is created.
   */
  role: string;
}
export interface Stage {
  key: string;
  name: string;
  /**
   * A short name for tight places (S3-40), e.g. "LOI", "CA CODE"; null: the name.
   */
  short?: string | null;
  /**
   * The stage's icon (S3-40), a Lucide name; null: a generic one.
   */
  icon?:
    | (
        | "badge-check"
        | "banknote"
        | "building-2"
        | "calendar"
        | "camera"
        | "clipboard-check"
        | "file-check"
        | "file-signature"
        | "file-text"
        | "flag"
        | "gavel"
        | "hammer"
        | "handshake"
        | "hard-hat"
        | "key"
        | "landmark"
        | "mail"
        | "map-pin"
        | "package"
        | "paint-roller"
        | "palette"
        | "pen-tool"
        | "phone"
        | "rocket"
        | "ruler"
        | "scale"
        | "search"
        | "shield-check"
        | "store"
        | "truck"
        | "users"
        | "wrench"
      )
    | null;
  department: string;
  /**
   * Stage keys of the same flow that must finish first; several = parallel join.
   */
  after?: string[];
  /**
   * @minItems 1
   */
  tasks: [
    Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep,
    ...(Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep)[]
  ];
  /**
   * Days a case may spend in this stage; longer shows it as overdue (S2-29).
   */
  sla_days?: number | null;
  /**
   * The stage runs only when this holds (#216); else it is skipped (result `skipped`) and its
   * successors go on. Null: always.
   */
  run_if?:
    | (
        | FieldCondition
        | AllOf
        | AnyOf
        | NotOf
        | InitiatorAtLeastRule
        | InitiatorInRule
        | OutcomeRule
        | StageRule
        | RuleOutputRule
        | LegacyRule
      )
    | null;
  sets_status?: StageStatuses | null;
  /**
   * Watch rules while this stage runs (issue 249).
   */
  watch?: Watch[];
  /**
   * Steps that undo this stage's work if the case closes (or is withdrawn) after the stage
   * finished, e.g. refund a deposit (issue 247). Each stage's steps run in order; the cleanup of
   * every finished stage opens at the same time, and the case ends once all are done. A stage
   * still running at the close gets none; a stage an `end_stage` reject ended did finish, so it
   * gets its cleanup; a stage that ran twice (moved back) gets it twice. A flow's own stages
   * only, and a cleanup step can't close the case or end a stage.
   */
  cleanup?: Task[];
}
export interface Task {
  id: string;
  name: string;
  performer: LevelPerformer | InitiatorPerformer | FieldPerformer | PeopleFromFieldPerformer | RolePerformer;
  form?: string | null;
  /**
   * Read-only fields from earlier steps shown on this task.
   */
  show?: string[];
  outcomes?: Outcome[];
  approval?: Approval | null;
  skip_if?:
    | (
        | FieldCondition
        | AllOf
        | AnyOf
        | NotOf
        | InitiatorAtLeastRule
        | InitiatorInRule
        | OutcomeRule
        | StageRule
        | RuleOutputRule
        | LegacyRule
      )
    | null;
  route?: Route[];
  /**
   * Due date, reminders, escalation and breach of the performer's step (#219).
   */
  sla?: Sla | null;
  /**
   * None: Operaton's default, 50 (#250).
   */
  priority?: ("low" | "normal" | "high" | "urgent") | PriorityRule | null;
  /**
   * False: nobody may ask a colleague to help with this step (#232).
   */
  delegable?: boolean;
  /**
   * A key of the flow's `statuses`: the case shows it once the task completes (#231).
   */
  sets_status?: string | null;
}
export interface Outcome {
  id: string;
  label: string;
  /**
   * A task id in the same stage, `@close` (close the case) or `@end`; default: next step.
   */
  to?: string | null;
  comment_required?: boolean;
  /**
   * A key of the flow's `statuses`: choosing this outcome sets it (wins over the task's).
   */
  sets_status?: string | null;
}
export interface Approval {
  /**
   * Approvers in order; each can approve, reject (if allowed) or send back.
   *
   * @minItems 1
   */
  chain: [ApprovalStep, ...ApprovalStep[]];
  /**
   * Whoever submitted the task may approve it too (#217); off: separation of duties.
   */
  allow_self?: boolean;
  /**
   * Where Send back goes: a task of the stage (default: the approved task itself), or several
   * (#52, S3-D6), each a choice the approver makes (outcome `send_back__<task>`).
   */
  send_back_to?: string | string[] | null;
  allow_reject?: boolean;
  /**
   * Reasons an approver picks one of when rejecting (with a comment); none: just the comment.
   */
  reject_reasons?: Option[];
  /**
   * What a reject does (#216): `close_case` ends the whole case; `end_stage` ends this stage
   * with the result `rejected` (later stages decide with `run_if`); `{to: <task>}` sends it back
   * to a task of the stage.
   */
  on_reject?: ("close_case" | "end_stage") | RejectTo;
  /**
   * Applies to every approval step of the chain (#219).
   */
  sla?: Sla | null;
  sets_status?: ApprovalStatuses | null;
}
export interface ApprovalStep {
  approver: DeptLevel | RelativeApprover | FieldApprover | RuleApprover | ManagerApprover | RegionApprover;
  /**
   * The step runs only when this holds (#217); null: always.
   */
  when?:
    | (
        | FieldCondition
        | AllOf
        | AnyOf
        | NotOf
        | InitiatorAtLeastRule
        | InitiatorInRule
        | OutcomeRule
        | StageRule
        | RuleOutputRule
        | LegacyRule
      )
    | null;
  /**
   * Issue 218. `one`: one person of the approver's group decides. `all`: `of` people of the
   * group each decide, and all must approve; `at_least`: `k` approvals of `of` are enough. Each
   * is a different person; a reject or a send-back by any one of them ends the step.
   */
  mode?: "one" | "all" | "at_least";
  /**
   * `all` and `at_least`: how many people decide.
   */
  of?: number | null;
  /**
   * `at_least`: how many approvals are enough, at most `of`.
   */
  k?: number | null;
}
export interface DeptLevel {
  department: string;
  level: number;
}
export interface RelativeApprover {
  relative: "initiator";
  /**
   * Levels above the initiator's, in the flow's starting department (#217).
   */
  up: number;
}
export interface FieldApprover {
  /**
   * A `user`-type field filled by the approved task or earlier.
   */
  from_field: string;
}
export interface RuleApprover {
  /**
   * A `rules` table whose `rule` step runs before the approval (#228).
   */
  rule: string;
  /**
   * Its `group` output: the candidate group, e.g. `finance__L3`, the step goes to.
   */
  output: string;
}
export interface ManagerApprover {
  /**
   * Issue 256: whose reporting manager approves, the initiator's or a `user` field's person.
   */
  manager_of: string;
  /**
   * 1: their manager; 2: their manager's manager.
   */
  up?: 1 | 2;
  /**
   * Who gets the step when there's no such manager; null: the start or submit is refused.
   */
  fallback?: DeptLevel | null;
}
export interface RegionApprover {
  department: string;
  level: number;
  /**
   * Issue 256: a `select` field whose option ids are the `org.regions` keys; the step goes to
   * `<dept>__L<n>__r_<region>`, that level's members in the case's region.
   */
  region_from: string;
}
export interface FieldCondition {
  field: string;
  op:
    | "eq"
    | "ne"
    | "gt"
    | "gte"
    | "lt"
    | "lte"
    | "between"
    | "is_set"
    | "is_empty"
    | "contains"
    | "in"
    | "not_in"
    | "contains_any"
    | "contains_all"
    | "is_true"
    | "is_false"
    | "before"
    | "after"
    | "on_or_before"
    | "on_or_after"
    | "is_uploaded";
  /**
   * A literal, a list (`between`: [low, high]; `in`, `not_in`, `contains_any`,
   * `contains_all`: option ids) or `{field}`; absent for the `is_*` ops.
   */
  value?: number | string | number[] | string[] | FieldRef | null;
}
export interface FieldRef {
  /**
   * Compare with another field's value instead of a literal.
   */
  field: string;
}
export interface AllOf {
  /**
   * @minItems 1
   */
  all: [
    (
      | FieldCondition
      | AllOf
      | AnyOf
      | NotOf
      | InitiatorAtLeastRule
      | InitiatorInRule
      | OutcomeRule
      | StageRule
      | RuleOutputRule
      | LegacyRule
    ),
    ...(
      | FieldCondition
      | AllOf
      | AnyOf
      | NotOf
      | InitiatorAtLeastRule
      | InitiatorInRule
      | OutcomeRule
      | StageRule
      | RuleOutputRule
      | LegacyRule
    )[]
  ];
}
export interface AnyOf {
  /**
   * @minItems 1
   */
  any: [
    (
      | FieldCondition
      | AllOf
      | AnyOf
      | NotOf
      | InitiatorAtLeastRule
      | InitiatorInRule
      | OutcomeRule
      | StageRule
      | RuleOutputRule
      | LegacyRule
    ),
    ...(
      | FieldCondition
      | AllOf
      | AnyOf
      | NotOf
      | InitiatorAtLeastRule
      | InitiatorInRule
      | OutcomeRule
      | StageRule
      | RuleOutputRule
      | LegacyRule
    )[]
  ];
}
export interface NotOf {
  not:
    | FieldCondition
    | AllOf
    | AnyOf
    | NotOf
    | InitiatorAtLeastRule
    | InitiatorInRule
    | OutcomeRule
    | StageRule
    | RuleOutputRule
    | LegacyRule;
}
export interface InitiatorAtLeastRule {
  initiator_at_least: DeptLevel;
}
export interface InitiatorInRule {
  /**
   * A department key: the person who started the case is in it, at any level.
   */
  initiator_in: string;
}
export interface OutcomeRule {
  outcome: OutcomeRef;
}
export interface OutcomeRef {
  task: string;
  /**
   * One of the task's outcome ids, or a waiting start-case step's result: completed, rejected or
   * withdrawn.
   */
  is: string;
}
/**
 * A stage's result (#216): `completed`, `rejected` (an approval with `on_reject:
 * end_stage`) or `skipped` (its `run_if` didn't hold). Only a later stage's `run_if` reads it.
 */
export interface StageRule {
  stage: string;
  is: "completed" | "rejected" | "skipped";
}
/**
 * An output of a rule table (#228), as the table's `rule` step set it: `{rule, output, is}`.
 */
export interface RuleOutputRule {
  /**
   * The key of a `rules` table; a `rule` step for it runs before this point.
   */
  rule: string;
  output: string;
  is: boolean | number | string;
}
export interface LegacyRule {
  /**
   * A schema v1 rule the migration couldn't type: JUEL the compiler passes through, so live
   * releases keep working. A draft or Publish refuses it: the next release rewrites it.
   */
  legacy: string;
}
export interface Option {
  id: string;
  label: string;
}
export interface RejectTo {
  /**
   * A task of the same stage: a reject sends the case back there to rework (#216).
   */
  to: string;
}
export interface Sla {
  /**
   * A duration from the task's creation, or a date field.
   */
  due?: string | DueField | null;
  /**
   * Due-soon reminders: how long before `due` the worker sends each.
   */
  remind?: string[];
  escalate?: Escalation[];
  on_breach?: Breach | null;
  /**
   * Issue 257: `working` counts days on the client's working days (`org.calendar`, holidays
   * skipped) and is set by the worker; `calendar` counts every hour, as the engine does.
   */
  count?: "calendar" | "working";
}
export interface DueField {
  /**
   * A `date` field: the task is due on that date.
   */
  field: string;
}
export interface Escalation {
  /**
   * Time since the task was created.
   */
  after: string;
  /**
   * `next_level`: the level above the performer's (each chain link's, for an approval).
   * `holders_manager` (issue 256): the reporting manager of whoever holds the task then, added by
   * the worker.
   */
  to: "next_level" | "initiator" | "holders_manager" | DeptLevel | RolePerformer | FieldPerformer;
  /**
   * `add`: the target may also do the task. `reassign`: only the target may.
   */
  action?: "add" | "reassign";
}
export interface Breach {
  after: string;
  /**
   * On a task only `close_case`; on an approval, the outcome it takes.
   */
  do: "approve" | "reject" | "send_back" | "close_case";
}
/**
 * Each a key of the flow's `statuses` (#231).
 */
export interface ApprovalStatuses {
  /**
   * Set by the last approval of the chain.
   */
  approved?: string | null;
  rejected?: string | null;
  sent_back?: string | null;
}
export interface Route {
  when:
    | FieldCondition
    | AllOf
    | AnyOf
    | NotOf
    | InitiatorAtLeastRule
    | InitiatorInRule
    | OutcomeRule
    | StageRule
    | RuleOutputRule
    | LegacyRule;
  to: string;
  label: string;
}
export interface PriorityRule {
  when:
    | FieldCondition
    | AllOf
    | AnyOf
    | NotOf
    | InitiatorAtLeastRule
    | InitiatorInRule
    | OutcomeRule
    | StageRule
    | RuleOutputRule
    | LegacyRule;
  then: "low" | "normal" | "high" | "urgent";
  otherwise?: "low" | "normal" | "high" | "urgent";
}
/**
 * Lanes that run at once; the stage goes on once every lane is done (#215).
 */
export interface Parallel {
  key: string;
  /**
   * Each lane is a sequence of steps, blocks included.
   *
   * @minItems 2
   */
  lanes: [
    [
      Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep,
      ...(Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep)[]
    ],
    [
      Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep,
      ...(Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep)[]
    ],
    ...[
      Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep,
      ...(Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep)[]
    ][]
  ];
}
/**
 * A choice among branches (#215). `first`: the first branch whose rule holds, else
 * `otherwise`; `all`: every branch whose rule holds, at once, else `otherwise`. An empty
 * `otherwise` goes on with the next step.
 */
export interface Decision {
  key: string;
  name: string;
  mode?: "first" | "all";
  /**
   * @minItems 1
   */
  branches: [Branch, ...Branch[]];
  otherwise?: (Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep)[];
}
export interface Branch {
  label: string;
  when:
    | FieldCondition
    | AllOf
    | AnyOf
    | NotOf
    | InitiatorAtLeastRule
    | InitiatorInRule
    | OutcomeRule
    | StageRule
    | RuleOutputRule
    | LegacyRule;
  /**
   * @minItems 1
   */
  steps: [
    Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep,
    ...(Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep)[]
  ];
}
/**
 * A step with no performer: the worker opens a case of another flow (#223).
 */
export interface StartCaseStep {
  id: string;
  name: string;
  start_case: StartCase;
}
export interface StartCase {
  /**
   * The key of the flow whose case this step opens.
   */
  flow: string;
  /**
   * Child start-form field <- field of this case filled before the step.
   */
  map?: {
    [k: string]: string;
  };
  /**
   * True: the stage waits until the opened case ends, then routes on `<step>_result`.
   */
  wait?: boolean;
}
/**
 * The steps once per item of a list (issue 218); the stage goes on once each item's steps
 * are done, or once `until` holds. Its steps can't jump out of the block.
 */
export interface ForEachBlock {
  key: string;
  /**
   * A multi_select (its picked options), checklist (its ticked items) or line_items (its rows)
   * field filled before the block.
   */
  for_each: string;
  /**
   * @minItems 1
   */
  steps: [
    Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep,
    ...(Task | Parallel | Decision | StartCaseStep | ForEachBlock | WaitStep | IntegrationStep | RuleStep)[]
  ];
  /**
   * `parallel`: every item at once. `sequential` (issue 262): one item at a time, in the
   * order `blocks.for_each_items` lists them, the next once the one before is done.
   */
  order?: "parallel" | "sequential";
  /**
   * Issue 262, sequential only: checked after each item is done, over what the block's steps
   * fill or decide; once it holds, no further item starts and the stage goes on. Each item
   * starts the fields it reads that the block fills as empty.
   */
  until?:
    | (
        | FieldCondition
        | AllOf
        | AnyOf
        | NotOf
        | InitiatorAtLeastRule
        | InitiatorInRule
        | OutcomeRule
        | StageRule
        | RuleOutputRule
        | LegacyRule
      )
    | null;
}
/**
 * A step with no performer: the stage waits until a date, for a while (issue 220), or for an
 * event from outside (issue 244).
 */
export interface WaitStep {
  id: string;
  name: string;
  wait: WaitFor;
}
export interface WaitFor {
  /**
   * A `date` field filled before the step: the stage goes on on that date.
   */
  until?: string | null;
  /**
   * How long the stage waits, from when it reaches the step.
   */
  after?: string | null;
  /**
   * A key of `events` (issue 244): the stage waits until that event arrives for the case.
   */
  event?: string | null;
  /**
   * With `event`: how long to wait for it, from reaching the step; then `on_timeout`.
   */
  timeout?: string | null;
  /**
   * With `timeout`: `remind` opens a follow-up task for the stage's department, then waits
   * again; `close_case` closes the case; `{to}` goes to that step.
   */
  on_timeout?: ("remind" | "close_case") | TimeoutTo | null;
}
export interface TimeoutTo {
  /**
   * A step of the same stage the case goes to instead.
   */
  to: string;
}
/**
 * A step with no performer: the worker runs a connector (#245).
 */
export interface IntegrationStep {
  id: string;
  name: string;
  integration: Integration;
}
export interface Integration {
  /**
   * Which built-in connector runs the step (`zm_schema.connectors` describes each).
   */
  connector: "http_post" | "email" | "pdf_letter";
  /**
   * `http_post` only: the name of the client's endpoint, e.g. `erp`. The owner sets its URL and
   * secret in the console under this name; the workflow never holds them.
   */
  connection?: string | null;
  /**
   * What the connector gets: param <- a field filled before the step, or a literal, in whose
   * text `{{field}}` puts that field's value.
   */
  inputs: {
    /**
     * This interface was referenced by `undefined`'s JSON-Schema definition
     * via the `patternProperty` "^[A-Za-z0-9_-]{1,64}$".
     */
    [k: string]: FieldRef | boolean | number | string;
  };
  /**
   * What it gives back: result -> the field it fills.
   */
  outputs?: {
    /**
     * This interface was referenced by `undefined`'s JSON-Schema definition
     * via the `patternProperty` "^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*$".
     */
    [k: string]: string;
  };
  /**
   * Where the case goes when the other side refuses the data (e.g. an invalid GSTIN), so a
   * person can correct it. Null: the step waits under "Needs attention".
   */
  on_error?: TimeoutTo | null;
}
/**
 * A step with no performer: the engine looks the case up in a rule table (#228).
 */
export interface RuleStep {
  id: string;
  name: string;
  /**
   * The key of a `rules` table.
   */
  rule: string;
}
/**
 * Each a key of the flow's `statuses` (#231).
 */
export interface StageStatuses {
  start?: string | null;
  end?: string | null;
}
/**
 * React when a value changes mid-stage (issue 249): when `when` starts to hold while a stage
 * runs, do `then`. Compiled as a non-interrupting conditional event subprocess of the stage's
 * process (a flow's watch: of each stage whose forms fill a field it reads).
 */
export interface Watch {
  key: string;
  /**
   * Fields only: no outcome, stage or initiator rule.
   */
  when:
    | FieldCondition
    | AllOf
    | AnyOf
    | NotOf
    | InitiatorAtLeastRule
    | InitiatorInRule
    | OutcomeRule
    | StageRule
    | RuleOutputRule
    | LegacyRule;
  then: WatchThen;
  /**
   * Fire each time a write leaves the rule holding, not once per case; needs a `when` that
   * reads one field.
   */
  repeat?: boolean;
}
/**
 * What a watch does when its rule starts to hold: exactly one of these.
 */
export interface WatchThen {
  /**
   * A step that opens at once beside the stage's own (its stage waits for it too). A stage's
   * watch only; its outcomes and routes stay within it (no `to` a task, no `@end`).
   */
  add_step?: Task | null;
  notify?: [WatchNotice, ...WatchNotice[]] | null;
}
export interface WatchNotice {
  to: "performer" | "initiator" | DeptLevel | RolePerformer | FieldPerformer;
  channel: "email" | "in_app";
}
export interface SubflowUse {
  /**
   * The key of a `subflows` entry.
   */
  use: string;
  /**
   * What the flow's other stages put in `after`; also its call activity's name.
   */
  key: string;
  /**
   * Stage keys of the flow that must finish before the sub-flow starts.
   */
  after?: string[];
}
export interface ReassignPolicy {
  by?: ("level_above" | "same_or_above") | (LevelPerformer | RolePerformer)[];
  reason_required?: boolean;
}
/**
 * Start a case of the flow every period (issue 246), by the system user.
 */
export interface Schedule {
  /**
   * `P<n>Y|M|W|D`, one unit, positive, e.g. `P3M`.
   */
  every: string;
  /**
   * The cycles' anchor; unset, 2000-01-01 (calendar-aligned). A future date runs nothing.
   */
  starts?: string | null;
  /**
   * One case per matching case of that flow, instead of one case per cycle.
   */
  for_each?: ForEach | null;
  /**
   * With `for_each`: fields copied from that case, under the same ids.
   */
  copy_fields?: string[];
}
export interface ForEach {
  /**
   * The flow whose cases each get one scheduled case.
   */
  flow: string;
  /**
   * Which of them: ended well, still running, or every one.
   */
  status?: "completed" | "open" | "any";
}
export interface StatusDef {
  key: string;
  /**
   * What the case header and the case table show.
   */
  label: string;
}
/**
 * What may be done to a running case besides its steps (issue 220); unset: nothing.
 */
export interface FlowControls {
  /**
   * Ends the case as `withdrawn`: every open task goes.
   */
  withdraw?: WithdrawControl | null;
  /**
   * Pauses the case (its tasks can't be done and its timers wait) until resumed.
   */
  hold?: HoldControl | null;
}
export interface WithdrawControl {
  /**
   * @minItems 1
   */
  who: [
    LevelPerformer | RolePerformer | InitiatorPerformer,
    ...(LevelPerformer | RolePerformer | InitiatorPerformer)[]
  ];
  reason_required?: boolean;
}
export interface HoldControl {
  /**
   * @minItems 1
   */
  who: [
    LevelPerformer | RolePerformer | InitiatorPerformer,
    ...(LevelPerformer | RolePerformer | InitiatorPerformer)[]
  ];
}
export interface NotifyRule {
  on: string;
  to: "performer" | "initiator" | DeptLevel | RolePerformer | FieldPerformer;
  channel: "email" | "in_app";
}
/**
 * A step sent to many running cases at once (issue 248), e.g. "Re-check FSSAI" on every open
 * due diligence. Compiled as a non-interrupting message event subprocess of each listed stage's
 * process; the step opens in each case that is in one of those stages when it is sent.
 */
export interface Broadcast {
  key: string;
  /**
   * What the console and the client admin see, e.g. "Re-check FSSAI".
   */
  label: string;
  /**
   * Keys of the flow's own stages (not a sub-flow's) the step opens in.
   *
   * @minItems 1
   */
  stages: [string, ...string[]];
  step: Task1;
}
/**
 * Done by a department level or a role; no approval, routes, skip rule or jump.
 */
export interface Task1 {
  id: string;
  name: string;
  performer: LevelPerformer | InitiatorPerformer | FieldPerformer | PeopleFromFieldPerformer | RolePerformer;
  form?: string | null;
  /**
   * Read-only fields from earlier steps shown on this task.
   */
  show?: string[];
  outcomes?: Outcome[];
  approval?: Approval | null;
  skip_if?:
    | (
        | FieldCondition
        | AllOf
        | AnyOf
        | NotOf
        | InitiatorAtLeastRule
        | InitiatorInRule
        | OutcomeRule
        | StageRule
        | RuleOutputRule
        | LegacyRule
      )
    | null;
  route?: Route[];
  /**
   * Due date, reminders, escalation and breach of the performer's step (#219).
   */
  sla?: Sla | null;
  /**
   * None: Operaton's default, 50 (#250).
   */
  priority?: ("low" | "normal" | "high" | "urgent") | PriorityRule | null;
  /**
   * False: nobody may ask a colleague to help with this step (#232).
   */
  delegable?: boolean;
  /**
   * A key of the flow's `statuses`: the case shows it once the task completes (#231).
   */
  sets_status?: string | null;
}
/**
 * A set of stages several flows use (S3-54); one process, called by each user.
 *
 * This interface was referenced by `undefined`'s JSON-Schema definition
 * via the `patternProperty` "^[A-Za-z][A-Za-z0-9_]{0,63}$".
 */
export interface Subflow {
  name: string;
  /**
   * Their `after` names stages of this sub-flow only.
   *
   * @minItems 1
   */
  stages: [Stage, ...Stage[]];
}
export interface FieldDef {
  type:
    | "text"
    | "textarea"
    | "number"
    | "currency"
    | "percent"
    | "date"
    | "date_range"
    | "select"
    | "multi_select"
    | "yes_no"
    | "rating"
    | "user"
    | "address"
    | "checklist"
    | "line_items"
    | "computed"
    | "document"
    | "info"
    | "lookup";
  label: string;
  required?: boolean;
  options?: Option[] | null;
  document?: DocumentRule | null;
  /**
   * line_items: the rows' labels a new list starts with (amounts left blank), #53.
   */
  template_rows?: string[];
  /**
   * line_items: an earlier line_items field whose rows (labels and amounts) a new list starts
   * with, when the case has it; else `template_rows`.
   */
  seed_from?: string | null;
  /**
   * computed: arithmetic over this form's number, currency, percent and computed fields and
   * `sum(<line_items field>)` or `count(<line_items field>)` (zm_schema.formula); the API computes
   * it on start and submit.
   */
  formula?: string | null;
  /**
   * Release version that added the field (additive versioning, S2-25); publish sets it.
   */
  since?: number | null;
  /**
   * Release version from which the field is required; publish sets it. Sites started on an
   * older release keep its forms (S2-25).
   */
  required_from_version?: number | null;
  /**
   * Hidden from new forms; stored values are kept.
   */
  hidden?: boolean;
  validate?: FieldValidate | null;
  /**
   * Shown only when this holds over the form's values (#221); hidden, it is never required
   * and its value is cleared on submit.
   */
  visible_if?:
    | (
        | FieldCondition
        | AllOf
        | AnyOf
        | NotOf
        | InitiatorAtLeastRule
        | InitiatorInRule
        | OutcomeRule
        | StageRule
        | RuleOutputRule
        | LegacyRule
      )
    | null;
  /**
   * Required when this holds over the form's values (#221).
   */
  required_if?:
    | (
        | FieldCondition
        | AllOf
        | AnyOf
        | NotOf
        | InitiatorAtLeastRule
        | InitiatorInRule
        | OutcomeRule
        | StageRule
        | RuleOutputRule
        | LegacyRule
      )
    | null;
  /**
   * user: who may be picked; unset, the department of the step it assigns, else anyone.
   */
  pick_from?: PickFrom | null;
  /**
   * user: several people (a list of user ids), for a `people_from_field` performer (#250).
   */
  multiple?: boolean;
  /**
   * Guidance shown under the field's input; an `info` field's body (S3-55). Light formatting:
   * paragraphs (a blank line), `**bold**`, `[links](https://...)` and `- ` bullets.
   */
  help?: string | null;
  /**
   * lookup: where the pick comes from, a list's rows or a flow's cases (S3-56).
   */
  source?: ListSource | FlowSource | null;
  /**
   * lookup: the picker's columns (list columns or flow fields, `code` for the case code); the
   * first is the pick's label.
   */
  show?: string[];
  /**
   * lookup: values copied from the picked record into this form's fields at submit: a
   * snapshot, so the case keeps what it was decided with.
   */
  fills?: Fill[];
  /**
   * lookup: may pick a case of the flow the field is used in.
   */
  allow_self?: boolean;
  /**
   * select, multi_select: options from a list's active rows instead of `options` (S3-56).
   */
  options_from?: OptionsFrom | null;
}
export interface DocumentRule {
  /**
   * Allowed file extensions, e.g. `["pdf", "jpg"]`.
   *
   * @minItems 1
   */
  accept: [string, ...string[]];
  max_mb?: number;
  keep_versions?: boolean;
  /**
   * At least this many files (#221). Either count makes the value a list of files, unless
   * `max_files` is 1.
   */
  min_files?: number | null;
  /**
   * At most this many files (#221).
   */
  max_files?: number | null;
}
/**
 * Checks on a value (#221), in the form and, authoritatively, in the API.
 */
export interface FieldValidate {
  /**
   * number, currency, percent: the least value.
   */
  min?: number | null;
  max?: number | null;
  /**
   * text, textarea: the fewest characters.
   */
  min_length?: number | null;
  max_length?: number | null;
  /**
   * text: a regular expression the whole value matches, e.g. `[0-9]{2}[A-Z]{5}[0-9]{4}`; no
   * look-arounds, back-references or nested repeats (RE2-safe).
   */
  pattern?: string | null;
  /**
   * date: the earliest day.
   */
  min_date?: string | FieldRef | null;
  max_date?: string | FieldRef | null;
  /**
   * What a value that fails `pattern` is told, e.g. "Enter a 15-character GSTIN".
   */
  message?: string | null;
}
/**
 * Who a `user` field may pick (#221): members of `department` at `level` (or above).
 */
export interface PickFrom {
  department: string;
  level?: number;
  or_above?: boolean;
}
export interface ListSource {
  /**
   * A `lists` key: the pick is one of its active rows.
   */
  list: string;
}
export interface FlowSource {
  /**
   * A flow key: the pick is one of its cases.
   */
  flow: string;
  /**
   * The states a picked case may be in (`CaseState`); open and completed by default.
   *
   * @minItems 1
   */
  status?: ["open" | "completed" | "closed" | "withdrawn", ...("open" | "completed" | "closed" | "withdrawn")[]];
  /**
   * Only cases whose values pass this (the source flow's fields).
   */
  where?:
    | (
        | FieldCondition
        | AllOf
        | AnyOf
        | NotOf
        | InitiatorAtLeastRule
        | InitiatorInRule
        | OutcomeRule
        | StageRule
        | RuleOutputRule
        | LegacyRule
      )
    | null;
}
export interface Fill {
  /**
   * A column of the list, or a field of the flow (`code` for the case code).
   */
  from: string;
  /**
   * A field of this form: the picked record's value is copied into it at submit.
   */
  to: string;
}
/**
 * A `select` or `multi_select` whose options are a list's active rows (S3-56): they change
 * with the list, with no publish.
 */
export interface OptionsFrom {
  list: string;
  /**
   * The column each option shows; it is also what the field stores (a snapshot, as a fixed
   * option's id), and the API checks it against the list's active rows at submit.
   */
  label: string;
}
export interface Form {
  /**
   * @minItems 1
   */
  sections: [Section, ...Section[]];
}
export interface Section {
  key: string;
  title: string;
  hidden_below_level?: DeptLevel | null;
  /**
   * Who sees the section (#56): `"<dept>"`, `"<dept>:<n>"` (level n or above) or `"*"`;
   * absent = everyone. Its fields drop out of the form and the case's values for anyone else.
   */
  visible_to?: [string, ...string[]] | null;
  /**
   * @minItems 1
   */
  rows: [Cell[], ...Cell[][]];
  /**
   * The section shows only when this holds over the form's values (#221).
   */
  visible_if?:
    | (
        | FieldCondition
        | AllOf
        | AnyOf
        | NotOf
        | InitiatorAtLeastRule
        | InitiatorInRule
        | OutcomeRule
        | StageRule
        | RuleOutputRule
        | LegacyRule
      )
    | null;
  /**
   * Every field of the section is required when this holds (#221).
   */
  required_if?:
    | (
        | FieldCondition
        | AllOf
        | AnyOf
        | NotOf
        | InitiatorAtLeastRule
        | InitiatorInRule
        | OutcomeRule
        | StageRule
        | RuleOutputRule
        | LegacyRule
      )
    | null;
}
export interface Cell {
  field: string;
  span?: number;
}
export interface Apps {
  /**
   * Theme preset key (D19).
   */
  theme?: string;
  accent?: string | null;
  nav?: NavItem[];
  pages?: Page[];
  brand?: Brand;
}
export interface NavItem {
  page: string;
  label: string;
  /**
   * `"<dept>"` (any level), `"<dept>:<n>"` (level n or above), or `"*"` for everyone (#56).
   *
   * @minItems 1
   */
  visible_to: [string, ...string[]];
}
export interface Page {
  key: string;
  layout: string;
  department?: string | null;
  /**
   * Required for the `case` layout.
   */
  flow?: string | null;
  /**
   * Who may open the page (#56), as a nav item's; absent = whoever its nav items show to.
   */
  visible_to?: [string, ...string[]] | null;
  regions?: {
    [k: string]: BlockRef[];
  };
}
export interface BlockRef {
  block: string;
  props?: {
    [k: string]: unknown;
  };
}
/**
 * The client's logo, square mark and photos (S3-39), each a key in its bucket.
 */
export interface Brand {
  /**
   * Absent: the generated mark (the client's initials on a pattern seeded by its slug).
   */
  logo?: string | null;
  /**
   * The square mark for the collapsed sidebar and the favicon; absent: the generated one.
   */
  mark?: string | null;
  /**
   * @maxItems 12
   */
  images?:
    | []
    | [BrandImage]
    | [BrandImage, BrandImage]
    | [BrandImage, BrandImage, BrandImage]
    | [BrandImage, BrandImage, BrandImage, BrandImage]
    | [BrandImage, BrandImage, BrandImage, BrandImage, BrandImage]
    | [BrandImage, BrandImage, BrandImage, BrandImage, BrandImage, BrandImage]
    | [BrandImage, BrandImage, BrandImage, BrandImage, BrandImage, BrandImage, BrandImage]
    | [BrandImage, BrandImage, BrandImage, BrandImage, BrandImage, BrandImage, BrandImage, BrandImage]
    | [BrandImage, BrandImage, BrandImage, BrandImage, BrandImage, BrandImage, BrandImage, BrandImage, BrandImage]
    | [
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage
      ]
    | [
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage
      ]
    | [
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage,
        BrandImage
      ];
  /**
   * Which of the generated mark's patterns the owner kept.
   */
  filler_seed?: number;
}
export interface BrandImage {
  /**
   * What a block's `image` prop names; stored as `<key>-1600.webp` and `<key>-800.webp`.
   */
  key: string;
  /**
   * Required: what a screen reader says for the image.
   */
  alt: string;
  /**
   * Absent: the centre.
   */
  focal?: Focal | null;
}
/**
 * The point a crop keeps in view, as fractions of the width and height from the top left.
 */
export interface Focal {
  x: number;
  y: number;
}
/**
 * A number the client app shows (blueprint §12), computed in the client's database from
 * stage milestones: never SQL. `count`: cases reaching `to` (its first completed run) in the
 * period; `duration`: days from `from` starting to `to` completing, per case reaching `to`;
 * `open`: cases still running at the period's end; `overdue`: of those, cases longer in an
 * open stage than its `sla_days`; `stage_duration`: days a stage run takes, overall and per
 * stage.
 */
export interface Kpi {
  key: string;
  label: string;
  type: "duration" | "count" | "open" | "overdue" | "stage_duration";
  /**
   * Stage key the measurement starts at (`duration` only).
   */
  from?: string | null;
  /**
   * Stage key the measurement ends at (`count`, `duration`).
   */
  to?: string | null;
  /**
   * Only this flow's cases; null: every flow's.
   */
  flow?: string | null;
  /**
   * A series of one point per month or week over the range; null: the value only.
   */
  per?: ("month" | "week") | null;
  /**
   * Also the value over the range just before (the tile's delta).
   */
  compare?: "previous_period" | null;
  /**
   * How durations are summed up.
   */
  stat?: "median" | "mean";
  /**
   * Who gets the KPI, as a nav item's (S3-41); absent: every user.
   */
  visible_to?: [string, ...string[]] | null;
  /**
   * Over whose cases, for this KPI only, whatever the person picks; absent: the document's
   * `kpi_scope`.
   */
  scope?: ("viewer" | "client") | null;
}
/**
 * When a case's date field falls due, start a case of another flow (issue 246).
 */
export interface DateRule {
  key: string;
  /**
   * The flow whose cases the rule watches.
   */
  flow: string;
  /**
   * A `date` field filled in `flow`; its latest value plus `offset` is the due date.
   */
  field: string;
  /**
   * `[-]P<n>Y|M|W|D`, e.g. `-P30D` for 30 days before.
   */
  offset?: string;
  start_flow: string;
  /**
   * Fields copied from the source case, under the same ids.
   */
  copy_fields?: string[];
  /**
   * Show the new case as started from the source case.
   */
  link?: boolean;
}
/**
 * Master data the client keeps (S3-56): its columns are config here, its rows are data in
 * `app.list_rows`, edited by the client admin on the Lists page, so a new row needs no publish.
 */
export interface DataList {
  key: string;
  label: string;
  /**
   * @minItems 1
   */
  columns: [ListColumn, ...ListColumn[]];
}
export interface ListColumn {
  key: string;
  label: string;
  type?: "text" | "number" | "currency" | "date" | "select" | "yes_no" | "user";
}
/**
 * A decision table (#228): compiled to DMN and deployed with the release; a `rule` step
 * looks a case up in it and sets `<key>__<output>` for each output.
 *
 * This interface was referenced by `undefined`'s JSON-Schema definition
 * via the `patternProperty` "^[A-Za-z][A-Za-z0-9_]{0,63}$".
 */
export interface RuleTable {
  name: string;
  /**
   * Field keys, filled before every `rule` step of the table.
   *
   * @minItems 1
   */
  inputs: [string, ...string[]];
  /**
   * @minItems 1
   */
  outputs: [RuleOutput, ...RuleOutput[]];
  /**
   * `first`: the first row that matches wins. `unique`: rows may not overlap.
   */
  hit?: "first" | "unique";
  /**
   * @minItems 1
   */
  rows: [RuleRow, ...RuleRow[]];
}
export interface RuleOutput {
  key: string;
  /**
   * `group`: an Operaton candidate group (`<dept>__L<n>` or `role__<key>`), for an approver.
   */
  type: "text" | "number" | "yes_no" | "select" | "group";
  /**
   * select: the values a row may give.
   */
  options?: Option[] | null;
}
export interface RuleRow {
  /**
   * One cell per input, in the table's input order.
   */
  when: RuleCell[];
  /**
   * Every output's value.
   */
  then: {
    [k: string]: boolean | number | string;
  };
}
/**
 * A test of one input: a #214 op (which ones suit which field type:
 * `zm_schema.rules.CELL_OPS`) or `any`; never free FEEL.
 */
export interface RuleCell {
  op?: "any" | "eq" | "ne" | "gt" | "gte" | "lt" | "lte" | "between" | "in" | "not_in" | "is_true" | "is_false";
  /**
   * As a condition's: absent for `any` and the `is_*` ops.
   */
  value?: number | number | string | (number | number)[] | string[] | null;
}
/**
 * Something another system tells the platform about a case (issue 244), by webhook
 * (`POST /hooks/{client}/{key}`) or by hand ("Mark received"); a wait step can wait for it.
 */
export interface EventDef {
  key: string;
  /**
   * What people see, e.g. "Vendor signed".
   */
  label: string;
  /**
   * Where the case code is in the payload.
   */
  case_code_from: string;
  /**
   * Values it fills, saved as a submission by the system user.
   */
  sets?: EventSet[];
}
export interface EventSet {
  /**
   * Where the value is in the payload.
   */
  from: string;
  /**
   * The field it fills, checked against the field's type.
   */
  field: string;
}
