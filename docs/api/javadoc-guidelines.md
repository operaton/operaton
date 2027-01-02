# Operaton Javadoc Guidelines

> **Audience:** Contributors and coding agents writing or reviewing Javadoc in this repository.
>
> **Scope:** All Java sources. [Section 2](#2-what-to-document) defines how much documentation each kind of code gets.
>
> **Status:** Authoritative for new and changed Javadoc. Existing comments are brought up to this standard when
> they are touched, or in dedicated documentation PRs.

## Table of Contents

1. [Principles](#1-principles)
2. [What to Document](#2-what-to-document)
3. [No Obvious Documentation](#3-no-obvious-documentation)
4. [Writing Style](#4-writing-style)
5. [Type-Level Documentation](#5-type-level-documentation)
6. [Method Documentation](#6-method-documentation)
7. [Block Tags](#7-block-tags)
8. [Examples](#8-examples)
9. [Markup](#9-markup)
10. [Extension Points](#10-extension-points)
11. [Engine Internals](#11-engine-internals)
12. [Package Documentation](#12-package-documentation)
13. [Inherited Camunda and Activiti Content](#13-inherited-camunda-and-activiti-content)
14. [Working Rules for Documentation PRs](#14-working-rules-for-documentation-prs)
15. [Checklist](#15-checklist)
16. [Sources](#16-sources)

---

## 1. Principles

1. **Write for the developer who uses or extends Operaton.** The reader embeds the engine, implements a delegate or
   listener, writes a plugin, or tries to understand why the engine behaves as it does. They are not reading the
   source, so the comment must stand on its own.
2. **Document the contract, not the code.** State what the caller may rely on: what the element does, which inputs are
   legal, what comes back, what changes as a side effect, what fails and when. Keep it independent of how it is
   implemented today, unless the implementation is what the reader needs (see [Section 11](#11-engine-internals)).
3. **A comment has to tell the reader something the signature does not.** If it cannot, leave it out
   ([Section 3](#3-no-obvious-documentation)).
4. **A wrong comment is worse than no comment.** Every statement must be verified against the implementation and its
   tests. Never describe behavior you have only inferred from a name.
5. **Document intention and background, not the result.** The code already shows what happens. The comment says
   what the element is for, why it exists and what the reader has to know to use it correctly.
6. **Say it once.** Explain a concept at one central place, which is the type that owns it or, for longer material,
   the user manual or `docs/engine/`, and link to it from everywhere else. Repeated explanations drift apart.
7. **Less is better.** Documentation has a maintenance cost, and readers must filter out whatever carries no
   information. Keep comments as short as the contract allows.
8. **Javadoc is read in the source too.** Most readers see it in the IDE or the source file, not as generated HTML.
   Keep markup light and the text readable as plain text.
9. **Explain the engine's concepts where they surface.** Operaton's API is full of domain semantics, such as business
   keys, executions versus activity instances, scopes, delegation state, authorizations and tenants. The most valuable
   existing Javadoc explains these, and new Javadoc should too.

---

## 2. What to Document

Coverage depends on who reads the code. "Document everything" is explicitly not the goal.

| Tier | Code | Expectation |
|------|------|-------------|
| **1. Public API** | Types outside `impl` packages in modules that users program against: `engine`, `engine-dmn`, `model-api`, `commons`, `spin`, `connect`, `juel`, `engine-spring`, `engine-cdi`, `spring-boot-starter`, `quarkus-extension`, `engine-plugins`, `clients/java`, the public Java API of `engine-rest`, and the test support libraries in `test-utils` | Complete. Every public type, and every public or protected member that is not trivial ([Section 3](#3-no-obvious-documentation)). |
| **2. Extension points** | Interfaces and base classes that users implement or configure, wherever they live. Many are in `impl` packages ([Section 10](#10-extension-points)). | Complete, to the same standard as tier 1, plus the implementor's contract. |
| **3. Engine internals** | Everything else under `impl` | Selective. Document design, invariants and non-obvious behavior ([Section 11](#11-engine-internals)). No blanket coverage. |
| **4. Not targeted** | `qa`, `examples`, `distro`, `database`, test sources (`src/test`), generated code, the web applications | Not required. Leave existing Javadoc in place. Add a comment where it helps the next maintainer, for example on a reusable test base class. Never add Javadoc to reach coverage. |

Notes:

- The `impl` package name is the only marker of internal code, and it is not reliable: many extension points live
  there. When in doubt, ask whether a user is expected to implement, subclass, configure or call the type. If yes, it
  is tier 2.
- The REST API has its own guide: [REST API Documentation Style Guide](rest-api-documentation-guidelines.md).
  Javadoc on JAX-RS resources and DTOs should not duplicate the OpenAPI descriptions.
- `test-utils` is tier 1 because process developers use it in their own tests.

---

## 3. No Obvious Documentation

Do not write a comment that only restates the name or signature. This applies everywhere and most strictly to engine
internals.

**Do not write:**

```java
/** the parent execution */
protected ExecutionEntity parent;

/**
 * Gets the id.
 *
 * @return the id
 */
String getId();

/**
 * Evaluates the condition.
 *
 * @param scope the scope
 * @return the result
 */
boolean evaluate(VariableScope scope);
```

**Do write**, when there is something to say:

```java
/** Reference to the process instance or {@code null} if it is not related to a process instance. */
String getProcessInstanceId();
```

Rules:

- **Trivial accessors need no Javadoc.** A getter or setter is trivial if its name says everything. It stops being
  trivial as soon as there is a fact the name does not carry: the value may be `null`, has a unit, a default, a legal
  range, a format, a side effect, or a meaning that needs the domain to understand.
- **Overrides need no Javadoc** unless they add to or deviate from the documented contract of the overridden method.
  Javadoc inherits the comment automatically. Do not add `{@inheritDoc}`-only comments.
- **Tags must carry information.** `@param task the task` and `@return the result` are noise. Either say something
  useful ("the task to complete; must be assigned to the current user") or omit the tag. This deliberately deviates
  from the Atlassian standard, which asks for every tag even when trivial.
- **Never leave a tag empty.** `@param processEngine` with no description, an empty `@return`, or a bare
  `@throws Exception` must be completed or removed.
- **No generated stubs.** Do not commit the comment skeleton an IDE or tool generates. A stub that lists every
  parameter without describing it is an empty comment.
- **Boilerplate is not documentation.** Do not add lines such as "when an internal exception happens during the
  execution of the command" to every method.
- When you touch code that has an obvious or empty comment, fix it: complete it if there is something to say,
  otherwise delete it.

A one-sentence comment with no tags is perfectly good Javadoc when that sentence is all there is to say.

---

## 4. Writing Style

These follow Oracle's conventions for doc comments.

- **First sentence is the summary.** It appears alone in overview tables, so it must be complete, concise and end at
  the first period followed by whitespace. Keep it short and to the point. A type that can be resolved is linked
  with `{@link}` even in the first sentence, see [Section 7.6](#76-see-and-link).
- **Latin abbreviations.** "e.g." is an accepted abbreviation, especially in parentheses, and is not rewritten.
  Do not use it in the first sentence, where its period ends the summary early. Write "for example" and
  "that is" instead of "i.e." and in running text where it reads better.
- **Methods: start with a verb in third person.** "Starts a new process instance …", "Returns the …", "Deletes …".
  Not "Start a …", not "This method starts …".
- **Types and fields: start with a noun phrase.** "Service for …", "Builder to …", "A fluent query for …".
  Not "This class is …" or "This interface provides …".
- **Do not repeat the name.** "Sets the tenant id" for `setTenantId` adds nothing. Say what setting it implies.
- **Use "this" for the current object**: "Returns the variables of this execution", not "of the execution".
- **Present tense, active voice, short sentences.** Write "Throws … if", not "will throw … in case that".
- **Phrases are fine** where they are complete in meaning, especially in the summary and in `@param` descriptions.
- **Referring to methods**: write `claim(String, String)` with parameter types when you mean one overload, and the
  bare name without parentheses ("the `claim` method") when you mean all of them. `claim()` would denote a method
  without parameters.
- **Be specific about quantities and states.** "the latest version", "all tenants the user is authenticated for",
  "in ascending order by creation time".
- **American English.** Use BPMN, CMMN and DMN terms exactly as the specifications and the rest of the API do
  (process instance, execution, activity instance, user task, incident, job, external task).
- **Engine concepts are written in lower case.** Nouns that name a concept of the engine are common nouns: process
  engine, deployment, resource, process definition, process instance, execution, task, job, incident, batch, tenant,
  authorization, user, group, variable, process application. This is the spelling of nearly all existing Javadoc, and
  the goal is consistency. Do not write "Process Engine", "Deployment" or "Resource" in running text. Capitalize such
  a noun only at the start of a sentence, in a heading, or when it is the name of a type in `{@link}` or `{@code}`.
  When you touch a comment that capitalizes these nouns, convert them.
- **No history in Javadoc.** Who wrote it, which ticket caused it and how it used to work belong in version control.
  The exceptions are `@since` and `@deprecated`.
- **No TODOs in Javadoc.** Use a normal `//` comment with an issue reference.

---

## 5. Type-Level Documentation

Every tier 1 and tier 2 type has a class comment. It answers:

1. **What is it?** One summary sentence.
2. **How do I get one, or how do I register one?** For services: from `ProcessEngine`. For builders and queries: the
   factory method. For extension points: the configuration property or mechanism
   ([Section 10](#10-extension-points)).
3. **What concepts do I need?** Explain domain semantics here, once, rather than in every method.
4. **How is it used?** A short example for entry points, builders, queries and extension points
   ([Section 8](#8-examples)).
5. **Constraints.** Thread safety, lifecycle, transaction behavior and required call order, where they are not
   self-evident.

Good models in the engine:

- `org.operaton.bpm.engine.authorization.Authorization` explains identities, permissions, resources, authorization
  types and their precedence in titled sections.
- `org.operaton.bpm.engine.AuthorizationService` walks through creating and granting an authorization step by step.
- `org.operaton.bpm.engine.authorization.Permission` explains the bit-mask design and how to define a custom
  permission.
- `org.operaton.bpm.engine.repository.DeploymentBuilder` maps resource name suffixes to definition types in a table.

For long class comments, structure the text with `<h2>` headings as `Authorization` does.

Enum constants and public constants are documented when their meaning is not evident from the name. The history level
and schema update constants in `ProcessEngineConfiguration` are a good model: each says what the value causes.

---

## 6. Method Documentation

A method comment in tier 1 and tier 2 covers, as far as each point applies:

- **What it does**, including side effects: what is persisted, which listeners or events fire, whether execution
  continues synchronously, whether a job is created.
- **How it differs from its neighbors.** Where two methods look alike, say what distinguishes them. `TaskService.claim`
  is the model: it explains that, unlike `setAssignee`, it checks for an existing assignee and that it does not check
  the identity store.
- **Null handling.** The API uses JSpecify annotations (`@NullMarked`, `@Nullable`), which appear in the generated
  Javadoc and state *whether* `null` is allowed
  ([ADR 0001](../decisions/0001-null-safety-strategy-for-operaton.md)). The Javadoc states what `null` *means*:
  "When `userId` is `null` the task is unclaimed", "`null` if no such variable exists". Do not write
  "cannot be `null`" for a parameter that the annotations already declare non-null, unless you are stating the
  consequence (which exception). For nullable values use a consistent wording in the `@param` or `@return` text:
  "may be `null`" followed by what that means, "`null` is treated as …", or "`null` if …". State this at the
  method, not only in the class comment, because the method comment is what the IDE shows while coding.
- **Simple constraints** belong in the `@param` text as well: "not empty", "not negative", "from 1 to 5".
- **Empty results.** Say whether a method returns `null`, an empty collection or throws when nothing is found.
- **Collections and maps.** Say what the elements are, whether the order is defined and whether the result is
  modifiable, when this is not evident from the type.
- **Units, formats and ranges** for numbers, strings and dates: milliseconds or seconds, ISO 8601, inclusive or
  exclusive bounds, the legal constants for an `int` or `String` parameter (as links).
- **Preconditions and ordering**: "must be called within an active command context", "only valid before `execute()`".
- **Authorization requirements**, in a `@throws AuthorizationException` tag ([Section 7.3](#73-throws)).
- **Engine configuration that changes the behavior**, with the property name.

### Overloads

Do not copy the same paragraphs onto every overload. Document the most complete overload fully. On the others, write
the summary sentence, document what differs, and link to the full description:

```java
/**
 * Starts a new process instance in the latest version of the process definition with the given key
 * and sets the given variables.
 *
 * <p>See {@link #startProcessInstanceByKey(String, String, Map)} for the semantics of the lookup.</p>
 *
 * @param variables the variables to set on the new process instance
 */
```

`@throws` tags are repeated on every overload, because callers read them per method.

### Fluent builders and queries

- The type comment explains how criteria combine (for queries: AND by default, and how `or()` / `endOr()` change that)
  and shows one complete example.
- A filter method gets a single sentence stating the match semantics: exact match or `LIKE` pattern, case sensitivity,
  whether repeated calls add or replace. Do not add `@return` on methods that return the builder itself.

---

## 7. Block Tags

### 7.1 Order

Use this order, with one blank ` *` line between the description and the first tag:

```
@param      (type parameters <T> first, then parameters in declaration order)
@return
@throws     (in the order of the examples in 7.3)
@see
@since
@deprecated
```

### 7.2 `@param` and `@return`

- Begin with a lowercase noun phrase and do not end a single phrase with a period:
  `@param processDefinitionKey the key of the process definition to start`.
- Do not repeat the type; the signature shows it.
- Include a tag only if it adds information ([Section 3](#3-no-obvious-documentation)). If you document one parameter
  of a method, document all of them that have something to be said, in declaration order.
- `@return` is omitted for `void`, for fluent methods returning `this`, and where the summary sentence already says
  everything ("Returns the id of the root process instance …").

### 7.3 `@throws`

Document every exception a caller can reasonably react to, checked or unchecked. The engine's exceptions are
unchecked, so the Javadoc is the only place they are declared.

Use the phrasing already established in the engine services, one condition per exception type, starting with a
lowercase "if" or "when":

```java
 * @throws NotFoundException
 *          when no process instance is found for the given id.
 * @throws BadUserRequestException
 *          when the given variables cannot be serialized.
 * @throws ProcessEngineException
 *          when no process definition is deployed with the given key.
 * @throws AuthorizationException
 *          if the user has no {@link Permissions#CREATE CREATE} permission on
 *          {@link Resources#PROCESS_INSTANCE PROCESS_INSTANCE} and no
 *          {@link Permissions#CREATE_INSTANCE CREATE_INSTANCE} permission on
 *          {@link Resources#PROCESS_DEFINITION PROCESS_DEFINITION}.
```

- Name the most specific exception type the method actually throws.
- For `AuthorizationException`, name the exact permissions and resources as `{@link}`s, and use "and" / "or" exactly
  as the check is implemented. Verify against the command's authorization check, not against a similar method.
- For several conditions under one exception type, use a `<ul>` inside the tag.
- Both the hanging layout above and the single-line layout exist in the code base. Follow the layout of the file you
  are editing.
- Document exceptions that are part of the contract, not those tied to the current implementation. An
  `ArrayIndexOutOfBoundsException` that escapes from an internal array is not a contract.
- Do not add `@throws NullPointerException` for arguments that must not be `null`. The nullness annotations and the
  parameter description cover that.
- Do not document exceptions that signal a bug in the engine or a broken database connection.

### 7.4 `@since`

- Required on every **new** public API type and on every new method added to an existing public API type.
- Format: `@since MAJOR.MINOR` using the version in the root `pom.xml`, without patch level or `-SNAPSHOT`.
- Use Operaton versions only. Do not add `@since` retroactively to existing API unless the version is verified from
  the release history, and never write a Camunda version (7.x).

### 7.5 Deprecation

Use the annotation and the tag together:

```java
/**
 * ...
 *
 * @deprecated Use {@link #startedAfter(Date)} and {@link #startedBefore(Date)} instead.
 */
@Deprecated(since = "2.3", forRemoval = true)
```

- The annotation carries the version (`since` first, then `forRemoval`). Do not repeat the version in the text.
- The `@deprecated` text names the replacement as a `{@link}`. If there is none, say why the element is going away and
  what the caller should do instead. An empty `@deprecated` tag is not acceptable.

### 7.6 `@see` and `{@link}`

- Link a type or member the **first time** it is mentioned in a comment, and only if the reader is likely to want to
  follow it. For later mentions in the same comment use `{@code}`. Do not link `java.lang` types or other API every
  Java developer knows.
- Use `{@link}` instead of `{@code}` whenever the type or member can be resolved, in the first sentence as well. Use
  `{@code}` for names that cannot be resolved, such as a configuration property or a type of another library, and for
  a type mentioned in its own comment.
- Use `{@link Type#member label}` when the plain form reads badly in a sentence.
- Link a `Permissions`, `SystemPermissions` or `Resources` constant with its short name as the label, for example
  `{@link org.operaton.bpm.engine.authorization.Permissions#READ READ}` or `{@link Resources#DEPLOYMENT DEPLOYMENT}`,
  so that the rendered documentation shows `READ` and `DEPLOYMENT` and not the qualified name.
- In running text, show a linked type by its short name. Label a fully qualified link with the simple name, for example
  `throws a {@link org.operaton.bpm.engine.ProcessEngineException ProcessEngineException}`, so that the rendered text
  reads "throws a ProcessEngineException".
- Use `@see` for related elements that are not mentioned in the text: the counterpart method, the query that finds
  what this method creates, the implementation to extend.
- Refer to code with a link or `{@code}`, never with a quoted fully qualified name in plain text.
- Links to the user manual go to `https://docs.operaton.org/` and only to pages that exist.

### 7.7 Tags not to use

- **`@author`**: do not add. Authorship is in version control. Existing `@author` tags stay as they are; do not
  remove them in bulk and do not edit them. A class comment that consists only of `@author` counts as undocumented.
- **`@version`**: do not use.
- **`{@inheritDoc}`** as the only content of a comment: do not use.

---

## 8. Examples

Examples are the fastest way to understand an API, and the engine's best Javadoc has them. Add an example where it
saves the reader from working out the usage themselves. Do not add examples to methods whose call is self-evident.

### When to add an example

- **Entry points and bootstrap**: how to obtain or build the object
  (`ProcessEngineConfiguration` shows building an engine).
- **Fluent builders and queries**: one complete chain, including the terminating call
  (`AuthorizationQuery`, `CaseExecutionCommandBuilder`).
- **Multi-step protocols**: operations that must be called in a certain order
  (`AuthorizationService`, `ProcessEngineContext` with its `try` / `finally` idiom).
- **Extension points**: a minimal implementation and its registration ([Section 10](#10-extension-points)).
- **Semantics that are hard to put in words**: show input and resulting output
  (`HistoricDetailQuery#orderPartiallyByOccurrence` lists a code sequence and the exact result;
  `ExternalTaskService#fetchAndLock` gives sample distributions across topics).
- **Formulas, invariants and structures**: a formula or ASCII diagram in `<pre>`
  (`BatchStatistics`, `BackoffJobAcquisitionStrategy`, the execution tree diagrams in `PvmExecutionImpl#replace`).
- **The link between API and model**: a short BPMN XML fragment where an API element corresponds to a model attribute
  (`TaskQuery` relating `taskDefinitionKey` to the `id` of a `userTask`).

### Rules for examples

- **Minimal and focused.** Three to ten lines showing the one thing the element is for. No imports, no class
  scaffolding, no logging, no unrelated setup.
- **Correct.** The snippet must compile in context and reflect current API. Prefer taking it from an existing test,
  reduced to the essentials. Do not use deprecated API in examples.
- **Realistic names.** `"invoice"`, `"approveInvoice"`, `"john"`, not `"foo"` or `"xxx"`.
- **Narrative around it.** One sentence before the snippet says what it shows. If the result is not evident, one
  sentence after it says what happens.
- **One example per concept**, placed at the type or at the primary overload. Do not repeat it on sibling methods.
- **Use `<pre>{@code ... }</pre>`** ([Section 9](#9-markup)).

Template:

```java
/**
 * Defines a correlation of a message to waiting executions or process definitions.
 *
 * <p>The following correlates a message to exactly one process instance identified by its business key
 * and passes a variable to it:</p>
 *
 * <pre>{@code
 * runtimeService.createMessageCorrelation("paymentReceived")
 *   .processInstanceBusinessKey("order-4711")
 *   .setVariable("amount", 250)
 *   .correlate();
 * }</pre>
 *
 * <p>If more than one execution matches, the call fails with a {@link MismatchingMessageCorrelationException}.</p>
 */
```

---

## 9. Markup

The project compiles with Java 17. Javadoc is written in **HTML with Javadoc inline tags**. Markdown comments (`///`)
and `{@snippet}` are not available and must not be used. Do not use backticks.

| Purpose | Use | Do not use |
|---------|-----|------------|
| Code, identifiers, literals, values | `{@code null}`, `{@code true}`, `{@code "invoice"}` | `<code>…</code>`, `<tt>`, backticks |
| Multi-line code, XML, formulas, diagrams | `<pre>{@code … }</pre>` | `<code>` with `<br>` and `&nbsp;`, plain `<pre>` with escaped entities |
| Paragraphs | `<p>…</p>`, closed | bare `<p>` separators, blank lines only |
| Lists | `<ul>` / `<ol>` with `<li>…</li>` | lines starting with `-` or `*` |
| Emphasis | `<strong>`, `<em>` | `<b>`, `<i>`, upper case |
| Sections in long comments | `<h2>` | `<h1>`, bold pseudo-headings |
| Tables | `<table>` with `<caption>`, `<thead>`, `<tbody>` | ASCII tables for tabular data |
| Constant values | `{@value #CONSTANT}` | the value typed out by hand |

Further rules:

- The first paragraph (the summary) is not wrapped in `<p>`. Every following paragraph is.
- Block elements (`<pre>`, `<ul>`, `<ol>`, `<table>`, `<h2>`) are not nested inside `<p>`.
- Inside `{@code}`, `<`, `>` and `&` need no escaping, which is why XML examples go in `<pre>{@code}`. Braces must be
  balanced. Avoid example lines that begin with `@` (an annotation on its own line), because some tools read them as
  block tags; put the annotation on the same line as the declaration or leave it out.
- Close every tag you open. HTML errors do not fail the build today, so check the comment by reading it.
- Keep lines within 120 characters. Do not re-wrap comment lines you are not otherwise changing.
- The license header is a plain `/* … */` block comment before the `package` statement, never a Javadoc comment.

---

## 10. Extension Points

Extension points are what a developer extending the engine works with, and they are where documentation is currently
weakest. They deserve the most attention.

An extension point is any type a user is meant to implement, subclass or plug into the configuration, for example:

- Delegation: `JavaDelegate`, `ExecutionListener`, `TaskListener`, `DelegateExecution`, `DelegateTask`,
  `VariableScope`, `ActivityBehavior`, `SignallableActivityBehavior`
- Engine bootstrap: `ProcessEnginePlugin`, `ProcessEngineConfigurationImpl` and its `custom*` properties,
  `ProcessEngineConfigurationFactory`
- Parsing and deployment: `BpmnParseListener`, `CmmnTransformListener`, `DeploymentHandler`
- Commands: `Command`, `CommandInterceptor`, `CommandContext`, `DelegateInterceptor`
- Jobs: `JobHandler`, `BatchJobHandler`, `JobAcquisitionStrategy`, `FailedJobCommandFactory`
- History: `HistoryEventHandler`, `HistoryEventProducer`, `HistoryLevel`, `HistoryRemovalTimeProvider`
- Incidents: `IncidentHandler`
- Variables: `TypedValueSerializer`, `VariableSerializers`
- Identity and security: `ReadOnlyIdentityProvider`, `WritableIdentityProvider`, `PasswordEncryptor`,
  `SaltGenerator`, `PasswordPolicy`, `ResourceAuthorizationProvider`, `PermissionProvider`
- Other providers: `IdGenerator`, `TenantIdProvider`, `PriorityProvider`, `CorrelationHandler`,
  `ExceptionCodeProvider`, `ArtifactFactory`, `ScriptEnvResolver`, `FormFieldValidator`
- Process applications: `ProcessApplicationInterface`, `AbstractProcessApplication`, `ProcessApplicationElResolver`

The list is not exhaustive. The same applies to the corresponding types of other modules (DMN engine, Spin data
formats, connectors, Spring and CDI integration).

The type comment of an extension point states:

1. **Purpose**: what the engine delegates to this type.
2. **When it is invoked**: at which point of engine startup, deployment, execution or command processing, how often,
   and in which order relative to other implementations.
3. **How it is registered**: the configuration property, plugin hook, annotation, BPMN attribute or `ServiceLoader`
   file, with a link.
4. **The implementor's contract**:
   - whether instances are shared between threads and engines, and must therefore be stateless or thread-safe
   - whether calls happen inside a command and transaction, and what the implementation may access
   - what each method must or may return, including the meaning of `null`
   - what happens when the implementation throws
   - which base class to extend instead of implementing the interface directly, and why
5. **A minimal example** of an implementation and its registration.
6. **Stability**, if the type lives in an `impl` package: say that it is a supported extension point even though the
   package is internal.

Good models: `TenantIdProvider` (when invoked, how registered, `null` semantics per method),
`DelegateInterceptor` (what counts as user code, obligation to call `proceed()`),
`HistoryEventHandler`, `IncidentHandler`, `HistoryLevel` (recipe for custom levels) and
`BpmnParseListener` (invocation and listener order, registration, a comment on every callback).

Each method of an extension point is documented from the **implementor's** point of view ("Invoked when …",
"Implementations must …"), not from the caller's. This applies to every method, including callbacks whose name seems
to say everything: the implementor still needs to know when exactly the method is invoked and what its arguments
are. A callback the engine never invokes says so.

---

## 11. Engine Internals

Internal code is documented for the developer who needs to understand or change the engine. Coverage is not a goal.
Most internal methods need no Javadoc, and adding obvious comments to them is unwanted.

Document an internal type or member when one of these applies:

- **It is a central abstraction.** Types that structure the engine deserve a class comment explaining their role and
  collaborators: the command and interceptor infrastructure, `CommandContext`, the PVM (`PvmExecutionImpl`, atomic
  operations, scopes), `DbEntityManager` and the entity cache, the job executor, the BPMN parser and the activity
  behaviors. Longer conceptual explanations go into `docs/engine/` (see
  [command-pattern.md](../engine/command-pattern.md)) and are linked from the class comment.
- **The reason is not visible in the code.** Explain *why*: a database-specific workaround, an ordering constraint, a
  performance or locking consideration, a backward-compatibility rule, a deliberate deviation from the BPMN
  specification.
- **There is an invariant or state model** that callers must respect: which fields move together, what is `null` in
  which state, what must hold after the method returns.
- **Threading, transaction or lifecycle rules** apply: "not reused, not thread-safe", "must be called before flush".
- **The algorithm is not self-evident.** Describe it briefly; use a formula or an ASCII diagram if it helps.

Good models:

- `DbEntityManager#selectListCursorLimited` says why the row limit is enforced on the cursor instead of in SQL.
- `PvmExecutionImpl#replace` shows the execution tree before and after expansion and compaction.
- `PvmScope` distinguishes scope, sub-process scope, event scope and flow scope.
- `BackoffJobAcquisitionStrategy` gives the backoff formulas.
- `ActivityStartBehavior` documents the semantics and an example for each enum constant.
- `CommandInvocationContext` explains itself by contrast to `CommandContext`.

Do not document in internals:

- getters, setters, constructors and fields whose names are sufficient
- commands, entities, mappers, DTOs and similar classes whose single purpose is in the name; a one-sentence class
  comment is enough, and only if it adds something
- what the next lines of code visibly do

Inside method bodies, use `//` comments for the *why*. Javadoc is for the declaration's contract.

---

## 12. Package Documentation

- Every package has a `package-info.java` with a short Javadoc comment. A new package gets one.
- The comment says, in one to three sentences, what the package contains and names the central types as links, so a
  reader knows where to start.
- For an `impl` package that contains extension points, name them.
- Package comments are not the place for long tutorials. Put those at the central type or in `docs/`.
- Links in package comments use fully qualified names and must point to existing types.

---

## 13. Inherited Camunda and Activiti Content

The code base is a fork, and old comments still carry its history. When you touch a comment, correct the following:

- **Product names and references**: "Activiti", "Camunda", sample values such as `jdbc:h2:tcp://localhost/activiti`,
  file names such as `activiti-context.xml`, and references to "the userguide". Replace them with the Operaton
  equivalent or remove them.
- **Versions**: "since 7.4" and similar Camunda versions in prose or `@since`. Remove them; do not translate them into
  Operaton versions.
- **Links**: to Camunda or Activiti documentation, forums or issue trackers. Replace with a `docs.operaton.org` page if
  one exists, otherwise remove.
- **Legacy markup**: `<code>null</code>`, `<code>` blocks with `<br>` and `&nbsp;`, `<b>`, plain `<pre>` with escaped
  entities. Convert to the forms in [Section 9](#9-markup).
- **Statements that no longer hold.** Verify against the implementation.

Do not alter the license header of an existing file, and leave existing `@author` tags untouched.

For backports from Camunda 7-compatible sources, the rules in `AGENTS.md` apply in addition: adapt the Javadoc of the
backported code to this guide, and add `@since` with the Operaton version to new public API.

---

## 14. Working Rules for Documentation PRs

These rules apply to contributors and coding agents alike when improving existing Javadoc.

1. **Verify every statement.** Before describing a method, read its implementation down to the command that does the
   work, including the authorization and validation checks, and read the tests that cover it. Use the user manual at
   <https://docs.operaton.org/> for concepts. If the behavior cannot be determined with confidence, do not guess:
   leave the comment as it is and mention the open question in the PR description.
2. **Documentation only.** Do not change signatures, behavior, annotations or code formatting in a documentation PR.
   If you find a bug or an API inconsistency, report it in an issue instead of documenting around it or fixing it
   in passing. A doc PR must not be a breaking change.
3. **Fix what is wrong before adding what is missing.** Priority order:
   1. incorrect statements, broken links and invalid tags (`{@param …}`, `{@see …}`)
   2. empty tags and comments consisting only of `@author` on tier 1 and tier 2 types
   3. missing documentation on extension points
   4. missing documentation on public API
   5. examples on entry points, builders and queries
   6. central abstractions of the internals
4. **Keep diffs focused.** Change only the comments you are improving. Do not re-wrap, re-indent or reorder
   neighboring comments, and do not run formatters over the file.
5. **Work in reviewable units**: one package or one group of related types per PR, so a maintainer who knows the area
   can review it.
6. **Do not delete information.** When rewriting a comment, keep every correct fact it contained. Remove only what is
   wrong, obsolete or obvious.
7. **Do not write for coverage.** If there is nothing to say about an element beyond its name, leave it without a
   comment ([Section 3](#3-no-obvious-documentation)).
8. **Stay within the tiers** of [Section 2](#2-what-to-document). Do not add Javadoc to tier 4 code as part of a
   documentation sweep.
9. **Check the result.** The build runs Javadoc with `-Xdoclint:none` and does not fail on errors, so broken HTML and
   unresolved links go unnoticed. Re-read every changed comment for unclosed tags, unbalanced braces in `{@code}`, and
   link targets that exist and are imported or fully qualified. The complete Javadoc is generated with
   `.devenv/scripts/build/javadoc.sh`.
10. **Commit convention**: `docs(<scope>): …`, for example `docs(engine): document JobHandler extension point`.

---

## 15. Checklist

Before submitting new or changed Javadoc:

- [ ] Every statement is verified against the implementation and tests.
- [ ] The first sentence is a complete summary, starts with a verb (methods) or noun phrase (types), and does not
      restate the name.
- [ ] No comment or tag merely repeats the signature; no tag is empty.
- [ ] The meaning of `null` arguments and results, empty results and side effects is stated where relevant.
- [ ] `@throws` lists the exceptions a caller can react to, with conditions; authorization requirements name
      permissions and resources.
- [ ] New public API has `@since MAJOR.MINOR`; deprecations have `@Deprecated(since, forRemoval)` and a
      `@deprecated` text with the replacement.
- [ ] Examples are minimal, correct, use `<pre>{@code}` and current, non-deprecated API.
- [ ] Extension points state when they are invoked, how they are registered and what an implementation must
      guarantee.
- [ ] Markup follows [Section 9](#9-markup): `{@code}`, closed `<p>`, no block elements inside `<p>`, no Markdown.
- [ ] No Activiti or Camunda names, versions or links remain in the touched comments.
- [ ] No `@author` or `@version` was added; no existing `@author` was changed.
- [ ] The diff contains only intended comment changes.

---

## 16. Sources

This guide combines four external sources with the conventions found in the engine's existing Javadoc.

- Oracle, [How to Write Doc Comments for the Javadoc Tool](https://www.oracle.com/java/technologies/javase/writing-doc-comments.html):
  summary sentence, third-person verb phrases, "this" for the current object, description beyond the API name,
  economical links, tag conventions and tag order, which exceptions to document, implementation independence.
- Atlassian, [Javadoc Standards](https://developer.atlassian.com/server/confluence/javadoc-standards/): what must be
  documented, the exemptions for trivial accessors and plain overrides, documenting side effects, `null` handling,
  collection element types and undeclared exceptions, no `@author` and `@version`, deprecation with a version and a
  replacement.

- Stephen Colebourne, [Javadoc coding standards](https://blog.joda.org/2012/11/javadoc-coding-standards.html):
  Javadoc is read as source, a short first sentence without links, `{@link}` on first mention and `{@code}` after,
  phrases for `@param` and `@return`, "if" clauses for `@throws`, null handling stated per parameter and return value,
  no `@throws NullPointerException`, a stated contract for implementors of an interface, no `@author`.
- Adam Bien, [How to JavaDoc (efficient and maintainable)](https://www.adam-bien.com/roller/abien/entry/how_to_javadoc_efficient_and):
  document intention and background instead of the result, keep concepts in one place and refer to them, include
  samples, reject generated stubs, and prefer no documentation over obvious documentation.

Deliberate deviations:

| Topic | External standard | Operaton |
|-------|-------------------|----------|
| Trivial `@param` / `@return` | Atlassian: always include, even when trivial | Omit tags that add nothing ([Section 3](#3-no-obvious-documentation)) |
| Package documentation | Atlassian: do not bother | Required, short ([Section 12](#12-package-documentation)) |
| `@since` | Atlassian: on every interface and interface method | On new public API only; no retroactive guesses ([Section 7.4](#74-since)) |
| Deprecation version | Atlassian: in the `@deprecated` text | In the `@Deprecated(since = …)` annotation ([Section 7.5](#75-deprecation)) |
| Code markup | Oracle: `<code>` | `{@code}` ([Section 9](#9-markup)) |
| Internals | Atlassian: every class has a comment | Selective, no obvious comments ([Section 11](#11-engine-internals)) |
| Examples in Javadoc | Oracle: keep examples out of the API specification, in separate guides | Examples belong in Javadoc where they help ([Section 8](#8-examples)); long conceptual material goes to the manual |
| Obvious members | Adam Bien: mark with an `@Obvious` tag. Colebourne: full Javadoc on every public and protected method | Leave them without a comment ([Section 3](#3-no-obvious-documentation)) |
| Paragraph and list markup | Colebourne: single unclosed `<p>` and `<li>` | Closed `<p>…</p>` and `<li>…</li>`, as the code base was already converted to this form ([Section 9](#9-markup)) |
| `null`, `true`, `false` | Colebourne: plain text, no `{@code}` | `{@code null}`, as established in the code base |
| Null handling wording | Colebourne: "not null" / "may be null" on every parameter | JSpecify annotations state nullability; the text states what `null` means ([Section 6](#6-method-documentation)) |
| `@param` layout | Oracle, Colebourne: two spaces after the parameter name | One space, as in the existing code |
| Sentence layout | Colebourne: one sentence per line | Free wrapping within 120 characters |
