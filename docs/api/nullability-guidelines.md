# Operaton Nullability Guidelines

> **Audience:** Contributors and coding agents adding or reviewing JSpecify nullability annotations in this repository.
>
> **Scope:** All Java main sources. Test sources may be annotated where it helps, but are not a target.
>
> **Status:** Authoritative for new and changed annotations. The decision to use JSpecify is recorded in
> [ADR 0001](../decisions/0001-null-safety-strategy-for-operaton.md); this document describes how it is applied.

## Table of Contents

1. [Principles](#1-principles)
2. [Annotations and Dependency](#2-annotations-and-dependency)
3. [Where `@NullMarked` Goes](#3-where-nullmarked-goes)
4. [Deciding Whether Something Is Nullable](#4-deciding-whether-something-is-nullable)
5. [Notation](#5-notation)
6. [Overriding and Implementing](#6-overriding-and-implementing)
7. [Runtime Checks](#7-runtime-checks)
8. [Public API](#8-public-api)
9. [Internal API Used by Engine Plugins](#9-internal-api-used-by-engine-plugins)
10. [Keeping the Change Behavior-Neutral](#10-keeping-the-change-behavior-neutral)
11. [Verification](#11-verification)
12. [Checklist](#12-checklist)

---

## 1. Principles

1. **Users must not break.** An annotation documents a contract that already holds. It never introduces a new
   failure for code that works today: not at runtime, not for callers of the public API, and not for engine plugins
   ([Section 9](#9-internal-api-used-by-engine-plugins)).
2. **Annotate what the code does, not what it should do.** If a method can return `null` on any path, it is
   `@Nullable`, however rare the path. If a parameter is dereferenced without a check on every path, it is non-null.
   In internal API, a parameter that no caller passes as `null` is non-null even if the code would tolerate `null`
   ([Section 4](#prefer-non-null-parameters-in-internal-api)).
3. **Prove non-null, assume nullable.** Leaving a type unannotated inside `@NullMarked` code is a guarantee. Give it
   only after reading the implementation *and* its callers ([Section 4](#4-deciding-whether-something-is-nullable)).
   When the proof is missing, use `@Nullable` or leave the type `@NullUnmarked`.
4. **Annotate as much as can be guaranteed.** The goal is `@NullMarked` code with as few `@Nullable` as the code
   honestly allows. A type full of defensive `@Nullable` is as unhelpful as one without annotations.
5. **A nullability change is not a refactoring.** It changes annotations and, in the narrow cases of
   [Section 7](#7-runtime-checks), adds a check. Everything else belongs in another pull request
   ([Section 10](#10-keeping-the-change-behavior-neutral)).

## 2. Annotations and Dependency

- Use **JSpecify** only: `org.jspecify.annotations.NullMarked`, `NullUnmarked`, `Nullable` and `NonNull`. Do not add
  nullness annotations from Jakarta, Spring, JetBrains, FindBugs or the Checker Framework.
- The version is managed in `bom/internal-dependencies/pom.xml`. A module that starts using the annotations declares
  `org.jspecify:jspecify` without a version.
- `@NonNull` is only meaningful in code that is not null-marked, see [Section 3](#3-where-nullmarked-goes). Inside
  `@NullMarked` code it is noise; do not write it.
- No static checker runs in the build. The annotations are checked by review, by the IDE and by the tools in
  [Section 11](#11-verification). That makes the evidence behind each annotation the only safeguard.

## 3. Where `@NullMarked` Goes

### Type level is the default

Mark each type once it is verified:

```java
public @NullMarked class DbIdGenerator implements IdGenerator {
```

The annotation is written after the modifiers and directly before `class`, `interface`, `enum` or `record`. Nested
types inherit it from the enclosing type.

A type is verified when every field, constructor and method, including the inherited members it overrides, has been
examined as described in [Section 4](#4-deciding-whether-something-is-nullable).

### Package level is a maintainer step

A `package-info.java` carrying `@NullMarked` states that *every* type in the package is verified, including types
added later. Therefore:

- **Coding agents and generated changes annotate at type level only.** They never add `@NullMarked` to a
  `package-info.java` and never remove a type-level annotation in favor of a package-level one.
- A maintainer may move a package to package level once all of its types are verified. That is a separate,
  mechanical commit: add the package annotation, then remove the type-level annotations it makes redundant.
- New types in a package that is already null-marked are covered automatically and must be written accordingly.

### `@NullUnmarked` for what cannot be verified yet

Use `@NullUnmarked` on a type whose members are populated reflectively or by a framework (MyBatis entities, DTOs,
configuration beans), or whose nullability cannot be established without a larger change. Inside it, annotate the
members that *are* known with `@Nullable` and `@NonNull`:

```java
public @NullUnmarked class TopicFetchInstruction implements Serializable {
  protected @NonNull String topicName;
  protected String @Nullable[] tenantIds;
```

`@NullUnmarked` is a marker for remaining work, not a way to silence a finding.

### `@NullUnmarked` for types where almost everything is nullable

A type in which almost every member is nullable gains nothing from `@NullMarked`: it would carry `@Nullable` on
nearly every field, parameter and return type, and promise nothing in return. Keep such a type `@NullUnmarked` and
leave its members unannotated, apart from the few that are proven non-null (`@NonNull`).

The typical case is a value holder that mirrors nullable database columns, such as `ValueFields` and
`ValueFieldsImpl`, whose text, long, double and byte array values are each `null` for most variable types. Use this
sparingly: a type with a handful of nullable members among non-null ones is `@NullMarked` with `@Nullable` where
needed.

Count only members of reference type. Fields, parameters and return types of a primitive type (`int`, `long`,
`boolean`, ...) can never be `null`, and `@NullMarked` says nothing about them. A type whose reference-typed members
are almost all nullable stays `@NullUnmarked`, however many primitive members it has. For example, `Lane` holds a
nullable id and name next to four `int` bounds: it is `@NullUnmarked`, with `@NonNull` only on the lazily created
`getFlowNodeIds()`.

This applies to internal API (`impl` packages) only. Public API types stay `@NullMarked` however many of their
members are `@Nullable`: for Kotlin callers the nullability of each getter is real information, and `@NullUnmarked`
would turn it into platform types ([Section 8](#8-public-api)).

## 4. Deciding Whether Something Is Nullable

Work outward from the declaration. Do not stop at the method body.

1. **Read the implementation**, including every override and every implementation of an interface method. A return
   type is non-null only if no implementation can return `null`.
2. **Traverse to the callers.** A parameter is non-null only if no caller passes `null`. Follow the value back
   through fields, builders and commands until it reaches a public API method, a constructor argument, a database
   column or a value the engine creates itself.
3. **Check what `null` means before assuming it is an error.** In many places `null` is a value with meaning: "no
   filter", "all variables", "no tenant", "not set". `AbstractVariableScope#collectVariables` passes `null` as the
   set of variable names to select all of them; treating that parameter as non-null, or short-circuiting on `null`,
   silently returns nothing.
4. **Use the database schema for entity fields.** A mapped field is non-null only if the column is `NOT NULL` (or
   part of the primary key) in every supported database *and* no code path creates the entity without it.
   `.devenv/scripts/tools/entity-nullability-evidence.py <EntityName>` prints this evidence. Identifiers are
   nullable on the entity before it is inserted even though the column is not.
5. **Mind the lifecycle.** A field assigned in an `init()` method, by a setter or by dependency injection is
   nullable until then, even if it is always set in a running engine. `ProcessEngineConfigurationImpl` is the
   prominent case ([Section 9](#9-internal-api-used-by-engine-plugins)).
   A collection field set this way can instead be initialized to an empty collection (`emptyList()`, `emptySet()`,
   `emptyMap()`, `new HashMap<>()`) and stay non-null, provided no code path assigns `null` to it or checks it for
   `null`. Only then is the empty collection behavior-neutral; otherwise the field is `@Nullable`.
6. **Read the tests.** A test that passes `null` and expects a result documents that `null` is accepted. A test that
   expects a `NullValueException` or `NotValidException` documents that the parameter is non-null *and* which
   exception the check must keep throwing.
7. **Follow the REST layer.** `engine-rest` forwards optional request fields unchecked. A builder or query method
   that receives such a field accepts `null`.

If the evidence is contradictory, the type is nullable.

### Prefer non-null parameters in internal API

A parameter that merely *tolerates* `null` is not therefore `@Nullable`. In internal API (`impl` packages) a
parameter is non-null when

- no caller passes `null`, including the callers in engine plugins and other modules,
- no known subclass or implementation calls or overrides the method with `null`, and
- `null` has no meaning for the parameter ([step 3](#4-deciding-whether-something-is-nullable)).

For example, the `objectTypeName` of `AbstractObjectValueSerializer#deserializeFromByteArray(byte[], String)` is
non-null: the engine writes a type name for every serialized object, and deserializing an object of no type makes no
sense, even though `JavaObjectSerializer` does not read the parameter. The stricter contract documents the intent and
lets the IDE flag a caller that passes `null` in the future.

The same holds for a setter or constructor parameter that stores into a `@Nullable` field. The field stays
`@Nullable` because it is unset before the setter runs or reset elsewhere
([step 5](#4-deciding-whether-something-is-nullable)), but the parameter is non-null when every caller passes a
non-null value, as for `CompiledExecutableScript#setCompiledScript(CompiledScript)`.

This rule does not apply to public API ([Section 8](#8-public-api)), where a parameter that accepts `null` today
stays `@Nullable` for Kotlin callers, and it never justifies a new runtime check
([Section 7](#7-runtime-checks)): a non-null annotation on a parameter that the code tolerates as `null` adds no
check.

## 5. Notation

JSpecify annotations are type-use annotations. They belong to the type, after all modifiers:

| Element | Notation |
|---------|----------|
| Field | `protected @Nullable String tenantId;` |
| Method return | `public @Nullable Date getDueDate()` |
| Static or final member | `public static @Nullable Foo find()`, `private final @Nullable Foo foo;` |
| Parameter | `void setName(@Nullable String name)`, `final @Nullable Foo foo` |
| Nullable array | `String @Nullable[] tenantIds` |
| Array of nullable elements | `@Nullable String[] values` |
| Nullable varargs array | `byIds(String @Nullable... ids)` |
| Both | `@Nullable String @Nullable... ids` |
| Generic type argument | `Map<String, @Nullable Object>` |
| Qualified nested type | `Map.@Nullable Entry<K, V>` |
| `equals` | `public boolean equals(@Nullable Object o)` |

Further conventions:

- Do not annotate local variables. Their nullness is inferred from the value assigned, and JSpecify does not
  recognize `@Nullable` or `@NonNull` on the type of a local variable. Write `String lockOwner = getLockOwner();`,
  not `@Nullable String lockOwner = getLockOwner();`. Type arguments inside a local declaration are still annotated
  where needed (`List<@Nullable String> names = ...`).
- Imports of `org.jspecify.annotations.*` follow the regular import order; run
  `.devenv/scripts/maintenance/code-cleanup.sh --cleanups=imports` before committing.
- A varargs parameter is `@Nullable` only if callers pass a `null` array on purpose, usually because a REST DTO field
  is forwarded. Check the implementation for an explicit `null` branch.
- Collections are returned empty, not `null`. Do not turn an existing `null` return into an empty collection as part
  of an annotation change; annotate it `@Nullable` and leave the behavior alone.
- Do not add `@SuppressWarnings` for IDE inspections that an annotation makes visible unless the warning is a proven
  false positive, and never to hide a real nullability mismatch.

## 6. Overriding and Implementing

- A **parameter** may be widened in an override (`@Nullable` where the supertype is non-null), never narrowed.
- A **return type** may be narrowed in an override (non-null where the supertype is `@Nullable`), never widened.
- When an implementation needs to return `null` or reject `null`, change the supertype declaration first, and with it
  every other implementation and every caller.
- Annotating an interface means annotating all of its implementations in the same change, including those in other
  modules (`engine-plugins`, `engine-spring`, `spring-boot-starter`, `quarkus-extension`).
- For interfaces that users implement, the parameter nullability must reflect **what the engine passes**. If the
  engine calls `setAllowedClasses(null)` when the property is not configured, the parameter is `@Nullable`, whatever
  a typical implementation does with it.

## 7. Runtime Checks

Annotating code often reveals a value that is `@Nullable` by declaration and dereferenced without a check. There are
three ways to deal with it, in this order of preference:

1. **Annotate the flow as it is.** If `null` was tolerated before (stored, passed on, compared, logged), it stays
   tolerated: propagate `@Nullable`.
2. **Use an existing check.** Many values are already guarded by `EnsureUtil`. Keep the existing call, its message
   and its exception type.
3. **Add a hard check**, only where the value is dereferenced unconditionally on the same path. The code would have
   thrown a `NullPointerException` there anyway, so no working user can be affected; the check merely fails earlier
   and more clearly.

Rules for hard checks:

- Never add a check where `null` did not fail before. A check in front of a call that merely *passes the value on*
  is a behavior change, because the callee may have handled `null`. The exception is a value that is `@Nullable`
  only by declaration and cannot be `null` on that path, such as the id of an entity that was loaded from the
  database or has already been inserted. Pass it to a non-null parameter as `requireNonNull(job.getId())` instead of
  widening the parameter to `@Nullable`.
- A getter that returns a nullable field may check it with `ensureNotNull` and declare a non-null return type, but
  only when all of the following hold: the field is non-null whenever the getter can be reached, every caller needs
  a non-null value, the class is not one that engine plugins call before initialization
  ([Section 9](#9-internal-api-used-by-engine-plugins)), and the proof of [Section 4](#4-deciding-whether-something-is-nullable)
  covers every caller. Otherwise the getter returns `@Nullable` and the check goes to the call site that needs the
  value. The pull request description names the callers that were checked.
- A getter of state that is assigned during initialization, or that plugins may read before initialization, never
  throws. It returns `@Nullable`.
- Never remove an existing `null` check, and never change its exception type or message, unless every caller is
  proven to pass non-null. A removed check needs the proof in the pull request description.
- Use `EnsureUtil.ensureNotNull(...)` where the failure can reach a user of the engine API: it throws
  `NullValueException`, a `ProcessEngineException`, with a message that names the missing value.
- Use `Objects.requireNonNull(...)` (static import) for internal invariants that a user cannot violate.
- After an `ensureNotNull(SomeException.class, ...)` call, an additional `requireNonNull(value)` is acceptable to make
  the non-null flow visible to the analysis; it can never fail.
- Prefer a `null`-safe expression where one states the intent as well as a check: `Objects.equals(a, b)` instead of
  `a.equals(b)` when `a` is `@Nullable`.

```java
// before: NullPointerException if the execution has no activity
result.extensionProperties = (Map<String, String>) execution.getActivity().getProperty(...);

// after: same failure condition, explicit
ActivityImpl activity = requireNonNull(execution.getActivity());
result.extensionProperties = (Map<String, String>) activity.getProperty(...);
```

## 8. Public API

Public API is everything in `org.operaton.bpm.engine.*` outside `impl` packages, plus the corresponding packages of
the other modules. Users call it from Java and from Kotlin. Annotations are binary compatible and invisible to Java
compilation, but **Kotlin enforces JSpecify annotations as errors**, so every annotation on public API is a
source-level contract change for Kotlin users:

| Change | Effect on Kotlin users |
|--------|------------------------|
| Return type becomes `@Nullable` | Callers must handle `null` (`?.`, `!!`); existing code stops compiling |
| Return type becomes non-null | Compatible |
| Parameter becomes non-null | Callers passing a nullable value stop compiling |
| Parameter becomes `@Nullable` | Compatible for callers; implementers must accept `T?` |

Rules:

- **Do not weaken a contract that holds for every object the API hands out.** `getId()` and `getKey()` of a deployed
  definition, the id, name and type of a persisted variable, or the process definition id of a running execution are
  never `null` for a user, even though the implementing entity holds `null` before it is persisted. They stay
  non-null on the public interface. If the implementing entity must declare `@Nullable`, leave the interface method
  unannotated in a type that is not null-marked rather than exporting the entity's lifecycle to users.
- A return type is `@Nullable` on public API when users can observe `null`: optional attributes (`getName()`,
  `getTenantId()`, `getDiagramResourceName()`), references that depend on the kind of object (`getCaseInstanceId()`)
  and lookups that may find nothing.
- A parameter is `@Nullable` whenever the implementation accepts `null` today. Check builders and queries carefully:
  many setters only store the value. Marking such a parameter non-null breaks Kotlin callers without making anything
  safer.
- A parameter is non-null when the implementation rejects `null` with `ensureNotNull` or dereferences it
  unconditionally.
- Describe the `null` semantics in the Javadoc where it is not obvious ("`null` if the definition belongs to no
  tenant"), following the [Javadoc guidelines](javadoc-guidelines.md).
- Changes that tighten the contract for Kotlin users on widely used types are listed in the pull request description
  so that they can be mentioned in the release notes.

## 9. Internal API Used by Engine Plugins

Engine plugins (`ProcessEnginePlugin`) are the accepted exception to "clients use public API only". They configure
the engine through `ProcessEngineConfigurationImpl`, replace SPI implementations and sometimes extend engine classes.
The plugins listed in the [Operaton extensions catalogue](https://github.com/kthoms/operaton-extensions#-plugins)
declare which internal API they use; treat those types as API with users.

Before annotating a type that plugins use, check how the plugins use it, not only how the engine does:

- **`ProcessEngineConfigurationImpl` getters return the field.** Plugins call getters in `preInit()`, before `init()`
  has assigned defaults, and check the result for `null` (for example to add to a list that may not exist yet).
  A getter that throws instead of returning `null` breaks them. Getters of state that is assigned during
  initialization are `@Nullable`; engine code that runs after initialization applies the check at the call site.
  Changes to this class are made in dedicated pull requests with a compatibility assessment.
- **Managers and entities return `null` for "not found" and "not set".** Plugins check the results of
  `findXxxById`, `Context.getCommandContext()` and entity getters such as `getTenantId()` for `null`, and pass `null`
  where the engine does (`HistoryLevel#isHistoryEventProduced(type, null)`). These stay `@Nullable`.
- **Setters and constructors that plugins call accept what plugins pass.** If plugins pass `null` (for example a
  `null` user id to `Authentication`), the parameter is `@Nullable`.
- **Classes that plugins extend** (`AbstractProcessEnginePlugin`, `CommandInterceptor`, `AbstractQuery`, `BpmnParse`,
  `CompensationEventHandler`, `DefaultVariableSerializers`, `Meter`) keep their protected members and their `null`
  behavior.
  A hard check in a method that a subclass overrides or calls with other arguments is a behavior change for the
  subclass even if it is not one for the engine.
- **SPI interfaces that plugins implement** (`HistoryEventHandler`, `BpmnParseListener`, `JobHandler`,
  `BatchJobHandler`, `IncidentHandler`, `ReadOnlyIdentityProvider`, `BusinessCalendar`, `TypedValueSerializer`,
  `SessionFactory`, `Deployer`)
  follow [Section 6](#6-overriding-and-implementing): parameters reflect what the engine passes, return types what
  the engine tolerates.

When a pull request annotates such a type, name it in the description together with the plugins that were checked.

## 10. Keeping the Change Behavior-Neutral

- A nullability pull request contains annotations, their imports and the checks permitted by
  [Section 7](#7-runtime-checks). Renames, typo fixes in identifiers, deprecations, Javadoc rewrites, formatting,
  replaced idioms (`a.equals(b)` chains to `Objects.hash`, loops to streams) and IDE-suggested cleanups go into
  their own pull requests, where they can be reviewed for what they are.
- Do not change visibility, `static` or `final` modifiers, class hierarchies or method signatures.
- Run `.devenv/scripts/tools/annotation-only-diff.py <base>..HEAD`. It lists every changed line that is more than an
  annotation or a JSpecify import. Each line it reports must be a check permitted by Section 7 or be explained in
  the pull request description.
- Keep pull requests reviewable: one package or one closely related group of types, with the types that had to be
  touched to keep overrides consistent.

## 11. Verification

| Step | Command |
|------|---------|
| Only annotations changed | `.devenv/scripts/tools/annotation-only-diff.py origin/main..HEAD` |
| Entity field evidence | `.devenv/scripts/tools/entity-nullability-evidence.py JobEntity` |
| Coverage per module | `.devenv/scripts/tools/nullmarked-coverage.py` |
| Import order | `.devenv/scripts/maintenance/code-cleanup.sh --cleanups=imports` |
| Affected tests | `.devenv/scripts/build/build.sh --affected-by=origin/main` |

Run the tests of every module that contains a changed type. A change that adds or removes a single check can alter
behavior far from the changed line; the unit tests of the engine are the only place where that shows.

## 12. Checklist

- [ ] Every non-null declaration is backed by the implementation **and** all callers.
- [ ] `null` with a meaning ("all", "none", "not set") is still accepted where it was accepted before.
- [ ] Internal API parameters that no caller passes as `null` are non-null, not `@Nullable` because `null` happens
      to be tolerated.
- [ ] Internal types in which almost every member of reference type is nullable stay `@NullUnmarked` instead of
      `@NullMarked` with `@Nullable` everywhere; primitive members do not count; public API types stay `@NullMarked`.
- [ ] `@NullMarked` is at type level; no `package-info.java` was changed by a coding agent.
- [ ] Overrides and implementations in all modules are consistent with the annotated supertype.
- [ ] Every added check sits directly in front of an unconditional dereference; no check was removed, and no
      exception type or message changed.
- [ ] No getter of state that is assigned during initialization, or that plugins read before it, throws.
- [ ] Collection fields that are set after construction are initialized to an empty collection only where no code
      path depends on `null`; otherwise they are `@Nullable`.
- [ ] Public API: identifiers of persisted objects are non-null; parameters that accept `null` are `@Nullable`;
      tightened contracts are listed in the description.
- [ ] Types used by engine plugins were checked against plugin usage.
- [ ] `annotation-only-diff.py` reports nothing that is not explained in the description.
- [ ] No local variable is annotated.
- [ ] Imports are ordered, and the tests of all affected modules pass.
