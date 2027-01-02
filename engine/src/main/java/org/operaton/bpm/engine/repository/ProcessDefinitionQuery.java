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

import org.operaton.bpm.engine.ProcessEngineException;
import org.operaton.bpm.engine.impl.ProcessDefinitionQueryImpl;
import org.operaton.bpm.engine.query.Query;

/**
 * Allows programmatic querying of {@link ProcessDefinition}s.
 *
 * <p>A query is created with {@link org.operaton.bpm.engine.RepositoryService#createProcessDefinitionQuery()}.
 * All criteria that are set are combined with a logical AND, and the query is executed by one of the
 * terminating methods {@code list}, {@code listPage}, {@code singleResult} or {@code count}. The following
 * selects the latest version of every active process definition whose key starts with {@code invoice}:</p>
 *
 * <pre>{@code
 * List<ProcessDefinition> processDefinitions = repositoryService.createProcessDefinitionQuery()
 *   .processDefinitionKeyLike("invoice%")
 *   .latestVersion()
 *   .active()
 *   .orderByProcessDefinitionKey().asc()
 *   .list();
 * }</pre>
 *
 * <p>If authorization is enabled, the result only contains process definitions for which the authenticated
 * user has {@link org.operaton.bpm.engine.authorization.Permissions#READ READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#PROCESS_DEFINITION PROCESS_DEFINITION}.
 * If tenant checks apply to the
 * authenticated user, it only contains process definitions that belong to one of the tenants of that user or
 * to no tenant.</p>
 *
 * @author Tom Baeyens
 * @author Joram Barrez
 * @author Daniel Meyer
 * @author Saeid Mirzaei
 */
public interface ProcessDefinitionQuery extends Query<ProcessDefinitionQuery, ProcessDefinition> {

  /** Only select process definition with the given id.  */
  ProcessDefinitionQuery processDefinitionId(String processDefinitionId);

  /** Only select process definitions with one of the given ids. If no id is given, the result is not restricted. */
  ProcessDefinitionQuery processDefinitionIdIn(String... ids);

  /** Only select process definitions with the given category. */
  ProcessDefinitionQuery processDefinitionCategory(String processDefinitionCategory);

  /**
   * Only select process definitions where the category matches the given parameter.
   * The syntax that should be used is the same as in SQL {@code LIKE}, e.g. {@code %operaton%}.
   */
  ProcessDefinitionQuery processDefinitionCategoryLike(String processDefinitionCategoryLike);

  /** Only select process definitions with the given name. */
  ProcessDefinitionQuery processDefinitionName(String processDefinitionName);

  /**
   * Only select process definitions where the name matches the given parameter.
   * The syntax that should be used is the same as in SQL {@code LIKE}, e.g. {@code %operaton%}.
   * Unlike the other pattern criteria of this query, the name is compared case-insensitively.
   */
  ProcessDefinitionQuery processDefinitionNameLike(String processDefinitionNameLike);

  /**
   * Only select process definitions that are deployed in a deployment with the
   * given deployment id
   */
  ProcessDefinitionQuery deploymentId(String deploymentId);

  /**
   * Only select process definitions that were deployed after the given Date (exclusive).
   */
  ProcessDefinitionQuery deployedAfter(Date deployedAfter);

  /**
   * Only select process definitions that were deployed at the given Date, that is, whose deployment has
   * exactly this deployment time.
   */
  ProcessDefinitionQuery deployedAt(Date deployedAt);

  /**
   * Only select process definition with the given key.
   */
  ProcessDefinitionQuery processDefinitionKey(String processDefinitionKey);

  /**
   * Only select process definitions with the given keys.
   * @deprecated Use {@link #processDefinitionKeyIn(String...)} instead.
   */
  @Deprecated(forRemoval = true, since = "1.0")
  default ProcessDefinitionQueryImpl processDefinitionKeysIn(String... processDefinitionKeys) {
    return (ProcessDefinitionQueryImpl) processDefinitionKeyIn(processDefinitionKeys);
  }

  /**
   * Only select process definitions with one of the given keys. If no key is given, the result is not
   * restricted.
   */
  ProcessDefinitionQuery processDefinitionKeyIn(String... processDefinitionKeys);

  /**
   * Only select process definitions where the key matches the given parameter.
   * The syntax that should be used is the same as in SQL {@code LIKE}, e.g. {@code %operaton%}.
   */
  ProcessDefinitionQuery processDefinitionKeyLike(String processDefinitionKeyLike);

  /**
   * Only select process definition with a certain version.
   * Particularly useful when used in combination with {@link #processDefinitionKey(String)}
   */
  ProcessDefinitionQuery processDefinitionVersion(Integer processDefinitionVersion);

  /**
   * Only select the process definitions which are the latest deployed (i.e.
   * which have the highest version number for their key).
   *
   * <p>
   * Used without any other criteria, the query returns the latest versions of all the deployed process
   * definitions. Other criteria are applied to these latest versions: a process definition whose latest version
   * does not match them is not selected at all.
   * </p>
   *
   * <p>For multi-tenancy: select the latest deployed process definitions for each
   * tenant. If a process definition is deployed for multiple tenants then all
   * process definitions are selected.</p>
   *
   * <p>This criterion cannot be combined with {@link #processDefinitionId(String)},
   * {@link #processDefinitionVersion(Integer)} or {@link #deploymentId(String)}. Executing such a query
   * throws a {@link ProcessEngineException}.</p>
   */
  ProcessDefinitionQuery latestVersion();

  /** Only select process definition with the given resource name. */
  ProcessDefinitionQuery processDefinitionResourceName(String resourceName);

  /**
   * Only select process definitions with a resource name that matches the given pattern.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %invoice.bpmn}.
   */
  ProcessDefinitionQuery processDefinitionResourceNameLike(String resourceNameLike);

  /**
   * Only selects process definitions for which the given user is a candidate starter, either directly or
   * through one of the user's groups. This evaluates the candidate starter users and groups of the process
   * definition, not the authorizations of the user.
   */
  ProcessDefinitionQuery startableByUser(String userId);

  /**
   * Only selects process definitions which are suspended
   */
  ProcessDefinitionQuery suspended();

  /**
   * Only selects process definitions which are active
   */
  ProcessDefinitionQuery active();

  /**
   * Only selects process definitions that have an open incident of the given incident type.
   */
  ProcessDefinitionQuery incidentType(String incidentType);

  /**
   * Only selects process definitions with the given incident id.
   */
  ProcessDefinitionQuery incidentId(String incidentId);

  /**
   * Only selects process definitions with the given incident message.
   */
  ProcessDefinitionQuery incidentMessage(String incidentMessage);

  /**
   * Only selects process definitions with an incident message like the given.
   * The syntax of the pattern is the same as for SQL {@code LIKE}.
   */
  ProcessDefinitionQuery incidentMessageLike(String incidentMessageLike);

  /**
   * Only selects process definitions with a specific version tag
   */
  ProcessDefinitionQuery versionTag(String versionTag);

  /**
   * Only selects process definitions with a version tag like the given.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code 1.%}.
   */
  ProcessDefinitionQuery versionTagLike(String versionTagLike);

  /**
   * Only selects process definitions without a version tag
   */
  ProcessDefinitionQuery withoutVersionTag();

  // Support for event subscriptions /////////////////////////////////////

  /**
   * @deprecated Use {@link #messageEventSubscriptionName(String)} instead.
   */
  @Deprecated(forRemoval = true, since = "1.0")
  default ProcessDefinitionQuery messageEventSubscription(String messageName) {
    return messageEventSubscriptionName(messageName);
  }

  /**
   * Only selects process definitions which have a start message event subscription
   * with the messageName.
   */
  ProcessDefinitionQuery messageEventSubscriptionName(String messageName);

  /** Only select process definitions with one of the given tenant ids. */
  ProcessDefinitionQuery tenantIdIn(String... tenantIds);

  /**
   * Only select process definitions which have no tenant id. This criterion and {@link #tenantIdIn(String...)}
   * replace each other: the one that is called last applies.
   */
  ProcessDefinitionQuery withoutTenantId();

  /**
   * Select process definitions which have no tenant id in addition to those of the tenants given with
   * {@link #tenantIdIn(String...)}. Has no effect without {@code tenantIdIn}.
   */
  ProcessDefinitionQuery includeProcessDefinitionsWithoutTenantId();

  /**
   * Select process definitions which could be started in Tasklist.
   */
  ProcessDefinitionQuery startableInTasklist();

  /**
   * Select process definitions which could not be started in Tasklist.
   */
  ProcessDefinitionQuery notStartableInTasklist();

  /**
   * Only select process definitions for which the authenticated user has
   * {@link org.operaton.bpm.engine.authorization.Permissions#CREATE_INSTANCE CREATE_INSTANCE} permission on
   * {@link org.operaton.bpm.engine.authorization.Resources#PROCESS_DEFINITION PROCESS_DEFINITION}, in addition to the
   * {@code READ} permission that the query requires anyway. Has no effect if authorization is disabled.
   */
  ProcessDefinitionQuery startablePermissionCheck();

  // ordering ////////////////////////////////////////////////////////////

  /** Order by the category of the process definitions (needs to be followed by {@link #asc()} or {@link #desc()}). */
  ProcessDefinitionQuery orderByProcessDefinitionCategory();

  /** Order by process definition key (needs to be followed by {@link #asc()} or {@link #desc()}). */
  ProcessDefinitionQuery orderByProcessDefinitionKey();

  /** Order by the id of the process definitions (needs to be followed by {@link #asc()} or {@link #desc()}). */
  ProcessDefinitionQuery orderByProcessDefinitionId();

  /** Order by the version of the process definitions (needs to be followed by {@link #asc()} or {@link #desc()}). */
  ProcessDefinitionQuery orderByProcessDefinitionVersion();

  /** Order by the name of the process definitions (needs to be followed by {@link #asc()} or {@link #desc()}). */
  ProcessDefinitionQuery orderByProcessDefinitionName();

  /** Order by deployment id (needs to be followed by {@link #asc()} or {@link #desc()}). */
  ProcessDefinitionQuery orderByDeploymentId();

  /** Order by deployment time (needs to be followed by {@link #asc()} or {@link #desc()}). */
  ProcessDefinitionQuery orderByDeploymentTime();

  /** Order by tenant id (needs to be followed by {@link #asc()} or {@link #desc()}).
   * Note that the ordering of process definitions without tenant id is database-specific. */
  ProcessDefinitionQuery orderByTenantId();

  /**
   * Order by version tag (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * <p>
   * <strong>Note:</strong> sorting by versionTag is a string based sort.
   * There is no interpretation of the version which can lead to a sorting like:
   * v0.1.0 v0.10.0 v0.2.0.
   * </p>
   */
  ProcessDefinitionQuery orderByVersionTag();

}
