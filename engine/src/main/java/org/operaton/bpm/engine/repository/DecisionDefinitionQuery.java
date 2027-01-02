/*
 * Copyright Camunda Services GmbH and/or licensed to Camunda Services GmbH
 * under one or more contributor license agreements. See the NOTICE file
 * distributed with this work for additional information regarding copyright
 * ownership. Camunda licenses this file to you under the Apache License,
 * Version 2.0; you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     https://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package org.operaton.bpm.engine.repository;

import java.util.Date;

import org.operaton.bpm.engine.query.Query;

/**
 * A fluent query for {@link DecisionDefinition}s.
 *
 * <p>A query is created with {@link org.operaton.bpm.engine.RepositoryService#createDecisionDefinitionQuery()}.
 * All criteria that are set are combined with a logical AND, and the query is executed by one of the
 * terminating methods {@code list}, {@code listPage}, {@code singleResult} or {@code count}. The following
 * selects the latest version of every decision definition whose key starts with {@code invoice}:</p>
 *
 * <pre>{@code
 * List<DecisionDefinition> decisionDefinitions = repositoryService.createDecisionDefinitionQuery()
 *   .decisionDefinitionKeyLike("invoice%")
 *   .latestVersion()
 *   .orderByDecisionDefinitionKey().asc()
 *   .list();
 * }</pre>
 *
 * <p>If authorization is enabled, the result only contains decision definitions for which the authenticated
 * user has {@link org.operaton.bpm.engine.authorization.Permissions#READ READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#DECISION_DEFINITION DECISION_DEFINITION}.
 * If tenant checks apply to the
 * authenticated user, it only contains decision definitions that belong to one of the tenants of that user or
 * to no tenant. If DMN is disabled in the process engine configuration ({@code dmnEnabled}), the query returns
 * no results.</p>
 */
public interface DecisionDefinitionQuery extends Query<DecisionDefinitionQuery, DecisionDefinition> {

  /** Only select the decision definition with the given id. */
  DecisionDefinitionQuery decisionDefinitionId(String decisionDefinitionId);

  /**
   * Only select decision definitions with one of the given ids. If no id is given, the result is not restricted.
   */
  DecisionDefinitionQuery decisionDefinitionIdIn(String... ids);

  /** Only select decision definitions whose category is equal to the given one. */
  DecisionDefinitionQuery decisionDefinitionCategory(String decisionDefinitionCategory);

  /**
   * Only select decision definitions where the category matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %category%}.
   */
  DecisionDefinitionQuery decisionDefinitionCategoryLike(String decisionDefinitionCategoryLike);

  /** Only select decision definitions whose name is equal to the given one. */
  DecisionDefinitionQuery decisionDefinitionName(String decisionDefinitionName);

  /** Only select decision definitions with the given key. */
  DecisionDefinitionQuery decisionDefinitionKey(String decisionDefinitionKey);

  /**
   * Only select decision definitions where the key matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %key%}.
   */
  DecisionDefinitionQuery decisionDefinitionKeyLike(String decisionDefinitionKeyLike);

  /**
   * Only select decision definitions where the name matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %name%}.
   */
  DecisionDefinitionQuery decisionDefinitionNameLike(String decisionDefinitionNameLike);

  /**
   * Only select decision definitions that are deployed in a deployment with the
   * given deployment id.
   */
  DecisionDefinitionQuery deploymentId(String deploymentId);

  /**
   * Only select decision definitions that were deployed after the given Date (exclusive).
   *
   * @param deployedAfter the lower boundary for the time of the deployment that contains the decision definition
   */
  DecisionDefinitionQuery deployedAfter(Date deployedAfter);

  /**
   * Only select decision definitions that were deployed at the given Date.
   *
   * @param deployedAt the exact time of the deployment that contains the decision definition
   */
  DecisionDefinitionQuery deployedAt(Date deployedAt);

  /**
   * Only select decision definitions with a certain version.
   * Particularly useful when used in combination with {@link #decisionDefinitionKey(String)}.
   *
   * @param decisionDefinitionVersion the version of the decision definition, greater than 0
   */
  DecisionDefinitionQuery decisionDefinitionVersion(Integer decisionDefinitionVersion);

  /**
   * Only select the decision definitions which are the latest deployed (i.e.
   * which have the highest version number for their key).
   *
   * <p>
   * Used without any other criteria, the query returns the latest versions of all deployed decision
   * definitions. Other criteria are applied to these latest versions: a decision definition whose latest
   * version does not match them is not selected at all.
   * </p>
   *
   * <p>For multi-tenancy: the latest version is determined for each tenant. If a decision definition is
   * deployed for multiple tenants, the latest version of each tenant is selected.</p>
   *
   * <p>This criterion cannot be combined with {@link #decisionDefinitionId(String)},
   * {@link #decisionDefinitionName(String)}, {@link #decisionDefinitionNameLike(String)},
   * {@link #decisionDefinitionVersion(Integer)} or {@link #deploymentId(String)}. Executing such a query throws
   * a {@link org.operaton.bpm.engine.exception.NotValidException NotValidException}.</p>
   */
  DecisionDefinitionQuery latestVersion();

  /**
   * Only select decision definitions that were created from a deployment resource with the given name.
   */
  DecisionDefinitionQuery decisionDefinitionResourceName(String resourceName);

  /**
   * Only select decision definitions with a resource name that matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %resourceName%}.
   */
  DecisionDefinitionQuery decisionDefinitionResourceNameLike(String resourceNameLike);

  /**
   * Only select decision definitions which belong to the decision requirements definition with the given id.
   */
  DecisionDefinitionQuery decisionRequirementsDefinitionId(String decisionRequirementsDefinitionId);

  /**
   * Only select decision definitions which belong to a decision requirements definition with the given key.
   */
  DecisionDefinitionQuery decisionRequirementsDefinitionKey(String decisionRequirementsDefinitionKey);

  /**
   * Only select decision definitions which belong to no decision requirements definition. These are the
   * decisions that are the only decision of their DMN resource.
   */
  DecisionDefinitionQuery withoutDecisionRequirementsDefinition();

  /** Only select decision definitions with one of the given tenant ids. */
  DecisionDefinitionQuery tenantIdIn(String... tenantIds);

  /**
   * Only select decision definitions which have no tenant id. This criterion and {@link #tenantIdIn(String...)}
   * replace each other: the one that is called last applies.
   */
  DecisionDefinitionQuery withoutTenantId();

  /**
   * Select decision definitions which have no tenant id in addition to those of the tenants given with
   * {@link #tenantIdIn(String...)}. Has no effect without {@code tenantIdIn}.
   */
  DecisionDefinitionQuery includeDecisionDefinitionsWithoutTenantId();

  /**
   * Only selects decision definitions whose version tag is equal to the given one.
   */
  DecisionDefinitionQuery versionTag(String versionTag);

  /**
   * Only selects decision definitions with a version tag that matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code 1.%}.
   */
  DecisionDefinitionQuery versionTagLike(String versionTagLike);

  // ordering ////////////////////////////////////////////////////////////

  /** Order by the category of the decision definitions (needs to be followed by
   * {@link #asc()} or {@link #desc()}). */
  DecisionDefinitionQuery orderByDecisionDefinitionCategory();

  /** Order by decision definition key (needs to be followed by {@link #asc()} or
   * {@link #desc()}). */
  DecisionDefinitionQuery orderByDecisionDefinitionKey();

  /** Order by the id of the decision definitions (needs to be followed by
   * {@link #asc()} or {@link #desc()}). */
  DecisionDefinitionQuery orderByDecisionDefinitionId();

  /** Order by the version of the decision definitions (needs to be followed
   * by {@link #asc()} or {@link #desc()}). */
  DecisionDefinitionQuery orderByDecisionDefinitionVersion();

  /** Order by the name of the decision definitions (needs to be followed by
   * {@link #asc()} or {@link #desc()}). */
  DecisionDefinitionQuery orderByDecisionDefinitionName();

  /** Order by deployment id (needs to be followed by {@link #asc()}
   * or {@link #desc()}). */
  DecisionDefinitionQuery orderByDeploymentId();

  /** Order by deployment time (needs to be followed by {@link #asc()}
   * or {@link #desc()}). */
  DecisionDefinitionQuery orderByDeploymentTime();

  /** Order by tenant id (needs to be followed by {@link #asc()} or {@link #desc()}).
   * Note that the ordering of decision definitions without tenant id is database-specific. */
  DecisionDefinitionQuery orderByTenantId();

  /** Order by key of the decision requirements definition
   * (needs to be followed by {@link #asc()} or {@link #desc()}).
   * Note that the ordering of decision definitions without decision requirements definition
   * is database-specific. */
  DecisionDefinitionQuery orderByDecisionRequirementsDefinitionKey();

  /**
   * Order by version tag (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * <p>
   * <strong>Note:</strong> sorting by versionTag is a string based sort.
   * There is no interpretation of the version which can lead to a sorting like:
   * v0.1.0 v0.10.0 v0.2.0.
   * </p>
   */
  DecisionDefinitionQuery orderByVersionTag();

}
