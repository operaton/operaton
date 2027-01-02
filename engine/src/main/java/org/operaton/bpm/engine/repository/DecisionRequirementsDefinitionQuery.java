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

import org.operaton.bpm.engine.query.Query;

/**
 * A fluent query for {@link DecisionRequirementsDefinition}s.
 *
 * <p>A query is created with
 * {@link org.operaton.bpm.engine.RepositoryService#createDecisionRequirementsDefinitionQuery()}. All criteria
 * that are set are combined with a logical AND, and the query is executed by one of the terminating methods
 * {@code list}, {@code listPage}, {@code singleResult} or {@code count}. The following selects the latest
 * version of every decision requirements definition whose key starts with {@code invoice}:</p>
 *
 * <pre>{@code
 * List<DecisionRequirementsDefinition> definitions = repositoryService.createDecisionRequirementsDefinitionQuery()
 *   .decisionRequirementsDefinitionKeyLike("invoice%")
 *   .latestVersion()
 *   .orderByDecisionRequirementsDefinitionKey().asc()
 *   .list();
 * }</pre>
 *
 * <p>If authorization is enabled, the result only contains decision requirements definitions for which the
 * authenticated user has {@link org.operaton.bpm.engine.authorization.Permissions#READ READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#DECISION_REQUIREMENTS_DEFINITION
 * DECISION_REQUIREMENTS_DEFINITION}.
 * If tenant checks
 * apply to the authenticated user, it only contains decision requirements definitions that belong to one of the
 * tenants of that user or to no tenant. If DMN is disabled in the process engine configuration
 * ({@code dmnEnabled}), the query returns no results.</p>
 */
public interface DecisionRequirementsDefinitionQuery extends Query<DecisionRequirementsDefinitionQuery, DecisionRequirementsDefinition> {

  /** Only select the decision requirements definition with the given id. */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionId(String id);

  /**
   * Only select decision requirements definitions with one of the given ids. If no id is given, the result is
   * not restricted.
   */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionIdIn(String... ids);

  /** Only select decision requirements definitions whose category is equal to the given one. */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionCategory(String category);

  /**
   * Only select decision requirements definitions where the category matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %category%}.
   */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionCategoryLike(String categoryLike);

  /** Only select decision requirements definitions whose name is equal to the given one. */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionName(String name);

  /**
   * Only select decision requirements definitions where the name matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %name%}.
   */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionNameLike(String nameLike);

  /** Only select decision requirements definitions with the given key. */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionKey(String key);

  /**
   * Only select decision requirements definitions where the key matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %key%}.
   */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionKeyLike(String keyLike);

  /**
   * Only select decision requirements definitions that are deployed in a deployment with the
   * given deployment id.
   */
  DecisionRequirementsDefinitionQuery deploymentId(String deploymentId);

  /**
   * Only select decision requirements definitions with a certain version.
   * Particularly useful when used in combination with {@link #decisionRequirementsDefinitionKey(String)}.
   *
   * @param version the version of the decision requirements definition, greater than 0
   */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionVersion(Integer version);

  /**
   * Only select the decision requirements definitions which are the latest deployed (i.e.
   * which have the highest version number for their key).
   *
   * <p>
   * Used without any other criteria, the query returns the latest versions of all deployed decision
   * requirements definitions. Other criteria are applied to these latest versions: a decision requirements
   * definition whose latest version does not match them is not selected at all.
   * </p>
   *
   * <p>For multi-tenancy: the latest version is determined for each tenant. If a decision requirements
   * definition is deployed for multiple tenants, the latest version of each tenant is selected.</p>
   *
   * <p>This criterion cannot be combined with {@link #decisionRequirementsDefinitionId(String)},
   * {@link #decisionRequirementsDefinitionName(String)},
   * {@link #decisionRequirementsDefinitionNameLike(String)},
   * {@link #decisionRequirementsDefinitionVersion(Integer)} or {@link #deploymentId(String)}. Executing such a
   * query throws a {@link org.operaton.bpm.engine.exception.NotValidException NotValidException}.</p>
   */
  DecisionRequirementsDefinitionQuery latestVersion();

  /**
   * Only select decision requirements definitions that were created from a deployment resource with the given
   * name.
   */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionResourceName(String resourceName);

  /**
   * Only select decision requirements definitions with a resource name that matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %resourceName%}.
   */
  DecisionRequirementsDefinitionQuery decisionRequirementsDefinitionResourceNameLike(String resourceNameLike);

  /** Only select decision requirements definitions with one of the given tenant ids. */
  DecisionRequirementsDefinitionQuery tenantIdIn(String... tenantIds);

  /**
   * Only select decision requirements definitions which have no tenant id. This criterion and
   * {@link #tenantIdIn(String...)} replace each other: the one that is called last applies.
   */
  DecisionRequirementsDefinitionQuery withoutTenantId();

  /**
   * Select decision requirements definitions which have no tenant id in addition to those of the tenants given
   * with {@link #tenantIdIn(String...)}. Has no effect without {@code tenantIdIn}.
   */
  DecisionRequirementsDefinitionQuery includeDecisionRequirementsDefinitionsWithoutTenantId();

  // ordering ////////////////////////////////////////////////////////////

  /** Order by the category of the decision requirements definition (needs to be followed by
   * {@link #asc()} or {@link #desc()}). */
  DecisionRequirementsDefinitionQuery orderByDecisionRequirementsDefinitionCategory();

  /** Order by decision requirements definition key (needs to be followed by {@link #asc()} or
   * {@link #desc()}). */
  DecisionRequirementsDefinitionQuery orderByDecisionRequirementsDefinitionKey();

  /** Order by the id of the decision requirements definition (needs to be followed by
   * {@link #asc()} or {@link #desc()}). */
  DecisionRequirementsDefinitionQuery orderByDecisionRequirementsDefinitionId();

  /** Order by the version of the decision requirements definition (needs to be followed
   * by {@link #asc()} or {@link #desc()}). */
  DecisionRequirementsDefinitionQuery orderByDecisionRequirementsDefinitionVersion();

  /** Order by the name of the decision requirements definition (needs to be followed by
   * {@link #asc()} or {@link #desc()}). */
  DecisionRequirementsDefinitionQuery orderByDecisionRequirementsDefinitionName();

  /** Order by deployment id (needs to be followed by {@link #asc()}
   * or {@link #desc()}). */
  DecisionRequirementsDefinitionQuery orderByDeploymentId();

  /** Order by tenant id (needs to be followed by {@link #asc()} or {@link #desc()}).
   * Note that the ordering of decision requirements definition without tenant id is database-specific. */
  DecisionRequirementsDefinitionQuery orderByTenantId();

}
