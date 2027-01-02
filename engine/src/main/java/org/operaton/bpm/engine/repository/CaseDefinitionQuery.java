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
 * A fluent query for {@link CaseDefinition}s.
 *
 * <p>A query is created with {@link org.operaton.bpm.engine.RepositoryService#createCaseDefinitionQuery()}. All
 * criteria that are set are combined with a logical AND, and the query is executed by one of the terminating
 * methods {@code list}, {@code listPage}, {@code singleResult} or {@code count}. The following selects the
 * latest version of every case definition whose key starts with {@code loan}:</p>
 *
 * <pre>{@code
 * List<CaseDefinition> caseDefinitions = repositoryService.createCaseDefinitionQuery()
 *   .caseDefinitionKeyLike("loan%")
 *   .latestVersion()
 *   .orderByCaseDefinitionKey().asc()
 *   .list();
 * }</pre>
 *
 * <p>The query performs no authorization check. If tenant checks apply to the authenticated user, the result
 * only contains case definitions that belong to one of the tenants of that user or to no tenant. If CMMN is
 * disabled in the process engine configuration ({@code cmmnEnabled}), the query returns no results.</p>
 *
 * @author Roman Smirnov
 *
 */
public interface CaseDefinitionQuery extends Query<CaseDefinitionQuery, CaseDefinition> {

  /** Only select the case definition with the given id. */
  CaseDefinitionQuery caseDefinitionId(String caseDefinitionId);

  /**
   * Only select case definitions with one of the given ids. If no id is given, the result is not restricted.
   */
  CaseDefinitionQuery caseDefinitionIdIn(String... ids);

  /** Only select case definitions whose category is equal to the given one. */
  CaseDefinitionQuery caseDefinitionCategory(String caseDefinitionCategory);

  /**
   * Only select case definitions where the category matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %operaton%}.
   */
  CaseDefinitionQuery caseDefinitionCategoryLike(String caseDefinitionCategoryLike);

  /** Only select case definitions whose name is equal to the given one. */
  CaseDefinitionQuery caseDefinitionName(String caseDefinitionName);

  /** Only select case definitions with the given key. */
  CaseDefinitionQuery caseDefinitionKey(String caseDefinitionKey);

  /**
   * Only select case definitions where the key matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %operaton%}.
   */
  CaseDefinitionQuery caseDefinitionKeyLike(String caseDefinitionKeyLike);

  /**
   * Only select case definitions where the name matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %operaton%}.
   */
  CaseDefinitionQuery caseDefinitionNameLike(String caseDefinitionNameLike);

  /**
   * Only select case definitions that are deployed in a deployment with the
   * given deployment id.
   */
  CaseDefinitionQuery deploymentId(String deploymentId);

  /**
   * Only select case definitions with a certain version.
   * Particularly useful when used in combination with {@link #caseDefinitionKey(String)}.
   *
   * @param caseDefinitionVersion the version of the case definition, greater than 0
   */
  CaseDefinitionQuery caseDefinitionVersion(Integer caseDefinitionVersion);

  /**
   * Only select the case definitions which are the latest deployed (i.e.
   * which have the highest version number for their key).
   *
   * <p>
   * Used without any other criteria, the query returns the latest versions of all deployed case definitions.
   * Other criteria are applied to these latest versions: a case definition whose latest version does not match
   * them is not selected at all.
   * </p>
   *
   * <p>For multi-tenancy: the latest version is determined for each tenant. If a case definition is deployed
   * for multiple tenants, the latest version of each tenant is selected.</p>
   *
   * <p>This criterion cannot be combined with {@link #caseDefinitionId(String)},
   * {@link #caseDefinitionName(String)}, {@link #caseDefinitionNameLike(String)},
   * {@link #caseDefinitionVersion(Integer)} or {@link #deploymentId(String)}. Executing such a query throws a
   * {@link org.operaton.bpm.engine.exception.NotValidException NotValidException}.</p>
   */
  CaseDefinitionQuery latestVersion();

  /**
   * Only select case definitions that were created from a deployment resource with the given name.
   */
  CaseDefinitionQuery caseDefinitionResourceName(String resourceName);

  /**
   * Only select case definitions with a resource name that matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %operaton%}.
   */
  CaseDefinitionQuery caseDefinitionResourceNameLike(String resourceNameLike);

  /** Only select case definitions with one of the given tenant ids. */
  CaseDefinitionQuery tenantIdIn(String... tenantIds);

  /**
   * Only select case definitions which have no tenant id. This criterion and {@link #tenantIdIn(String...)}
   * replace each other: the one that is called last applies.
   */
  CaseDefinitionQuery withoutTenantId();

  /**
   * Select case definitions which have no tenant id in addition to those of the tenants given with
   * {@link #tenantIdIn(String...)}. Has no effect without {@code tenantIdIn}.
   */
  CaseDefinitionQuery includeCaseDefinitionsWithoutTenantId();

  // ordering ////////////////////////////////////////////////////////////

  /** Order by the category of the case definitions (needs to be followed by
   * {@link #asc()} or {@link #desc()}). */
  CaseDefinitionQuery orderByCaseDefinitionCategory();

  /** Order by case definition key (needs to be followed by {@link #asc()} or
   * {@link #desc()}). */
  CaseDefinitionQuery orderByCaseDefinitionKey();

  /** Order by the id of the case definitions (needs to be followed by
   * {@link #asc()} or {@link #desc()}). */
  CaseDefinitionQuery orderByCaseDefinitionId();

  /** Order by the version of the case definitions (needs to be followed
   * by {@link #asc()} or {@link #desc()}). */
  CaseDefinitionQuery orderByCaseDefinitionVersion();

  /** Order by the name of the case definitions (needs to be followed by
   * {@link #asc()} or {@link #desc()}). */
  CaseDefinitionQuery orderByCaseDefinitionName();

  /** Order by deployment id (needs to be followed by {@link #asc()}
   * or {@link #desc()}). */
  CaseDefinitionQuery orderByDeploymentId();

  /** Order by tenant id (needs to be followed by {@link #asc()} or {@link #desc()}).
   * Note that the ordering of case definitions without tenant id is database-specific. */
  CaseDefinitionQuery orderByTenantId();

}
