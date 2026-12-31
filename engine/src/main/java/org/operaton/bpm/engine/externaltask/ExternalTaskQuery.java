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
package org.operaton.bpm.engine.externaltask;


import java.io.Serializable;
import java.util.Date;
import java.util.Set;

import org.operaton.bpm.engine.query.Query;

/**
 * A fluent query for {@link ExternalTask external tasks}, created with
 * {@link org.operaton.bpm.engine.ExternalTaskService#createExternalTaskQuery()}.
 *
 * <p>All criteria are combined with AND: an external task is returned only if it matches every criterion that
 * was set. The query only reads. It does not lock tasks, and it also returns tasks that are locked, suspended
 * or have no retries left unless a criterion excludes them. A worker that wants to process tasks uses
 * {@link org.operaton.bpm.engine.ExternalTaskService#fetchAndLock()} instead.</p>
 *
 * <p>The following returns the tasks of one topic that a worker could fetch, the most urgent ones first:</p>
 *
 * <pre>{@code
 * List<ExternalTask> tasks = externalTaskService.createExternalTaskQuery()
 *   .topicName("createInvoice")
 *   .notLocked()
 *   .active()
 *   .withRetriesLeft()
 *   .orderByPriority().desc()
 *   .list();
 * }</pre>
 *
 * <p>The {@code processVariableValue} criteria consider every variable of the process instance the external task
 * belongs to, regardless of the execution it is set on. Several of them are combined with AND as well.</p>
 *
 * <p>If authorization checks are enabled, the result contains only the tasks for which the authenticated user has
 * {@link org.operaton.bpm.engine.authorization.Permissions#READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#PROCESS_INSTANCE} or
 * {@link org.operaton.bpm.engine.authorization.Permissions#READ_INSTANCE} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#PROCESS_DEFINITION}.</p>
 *
 * @author Thorben Lindhauer
 * @author Christopher Zell
 */
public interface ExternalTaskQuery extends Query<ExternalTaskQuery, ExternalTask> {

  /**
   * Only select the external task with the given id
   */
  ExternalTaskQuery externalTaskId(String externalTaskId);

  /**
   * Only select external tasks with any of the given ids
   */
  ExternalTaskQuery externalTaskIdIn(Set<String> externalTaskIds);

  /**
   * Only select external tasks that were most recently locked by the given worker. This includes tasks whose
   * lock has expired in the meantime, but not tasks that were unlocked.
   */
  ExternalTaskQuery workerId(String workerId);

  /**
   * Only select external tasks that have a lock expiring before the given date (exclusive). Tasks without a
   * lock expiration time do not match.
   */
  ExternalTaskQuery lockExpirationBefore(Date lockExpirationDate);

  /**
   * Only select external tasks that have a lock expiring after the given date (exclusive). Tasks without a
   * lock expiration time do not match.
   */
  ExternalTaskQuery lockExpirationAfter(Date lockExpirationDate);

  /**
   * Only select external tasks of the given topic
   */
  ExternalTaskQuery topicName(String topicName);

  /**
   * Only select external tasks that are currently locked, that is tasks that have a lock expiration
   * time that is in the future
   */
  ExternalTaskQuery locked();

  /**
   * Only select external tasks that are not currently locked, that is tasks that have no
   * lock expiration time or one that is overdue
   */
  ExternalTaskQuery notLocked();

  /**
   * Only select external tasks created in the context of the given execution
   */
  ExternalTaskQuery executionId(String executionId);

  /**
   * Only select external tasks created in the context of the given process instance
   */
  ExternalTaskQuery processInstanceId(String processInstanceId);

  /**
   * Only select external tasks created in the context of any of the given process instances
   */
  ExternalTaskQuery processInstanceIdIn(String... processInstanceIdIn);

  /**
   * Only select tasks which are part of a process instance which has the given
   * process definition key.
   */
  ExternalTaskQuery processDefinitionKey(String processDefinitionKey);

  /**
   * Only select tasks which are part of a process instance which has one of the
   * given process definition keys.
   */
  ExternalTaskQuery processDefinitionKeyIn(String... processDefinitionKeys);

  /**
   * Only select external tasks that belong to an instance of the given process definition
   */
  ExternalTaskQuery processDefinitionId(String processDefinitionId);

  /**
   * Only select tasks which are part of a process instance which has the given
   * process definition name.
   */
  ExternalTaskQuery processDefinitionName(String processDefinitionName);

  /**
   * Only select tasks which are part of a process instance which process definition
   * name is like the given parameter.
   * The syntax is that of SQL {@code LIKE}, for example {@code processDefinitionNameLike("%invoice%")}.
   */
  ExternalTaskQuery processDefinitionNameLike(String processDefinitionName);

  /**
   * Only select external tasks that belong to an instance of the given activity
   */
  ExternalTaskQuery activityId(String activityId);

  /**
   * Only select external tasks that belong to an instance of any of the given activities.
   */
  ExternalTaskQuery activityIdIn(String... activityIdIn);

  /**
   * Only select external tasks with a priority that is higher than or equal to the given priority.
   * The query returns no tasks if this bound is higher than the one set with
   * {@link #priorityLowerThanOrEquals(long)}.
   */
  ExternalTaskQuery priorityHigherThanOrEquals(long priority);

  /**
   * Only select external tasks with a priority that is lower than or equal to the given priority.
   * The query returns no tasks if this bound is lower than the one set with
   * {@link #priorityHigherThanOrEquals(long)}.
   */
  ExternalTaskQuery priorityLowerThanOrEquals(long priority);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name set to the given value.
   */
  ExternalTaskQuery processVariableValueEquals(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a process that have a variable with the given name, but
   * with a different value than the passed value.
   * Byte-arrays and {@link Serializable} objects (which are not primitive type wrappers)
   * are not supported.
   */
  ExternalTaskQuery processVariableValueNotEquals(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and matching the given value.
   * The syntax is that of SQL {@code LIKE}, for example
   * {@code processVariableValueLike("customer", "%Smith%")}.
   */
  ExternalTaskQuery processVariableValueLike(String variableName, String variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and not matching the given value.
   * The syntax is that of SQL {@code LIKE}, for example
   * {@code processVariableValueNotLike("customer", "%Smith%")}.
   */
  ExternalTaskQuery processVariableValueNotLike(String variableName, String variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and a value greater than the given one.
   */
  ExternalTaskQuery processVariableValueGreaterThan(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and a value greater than or equal to the given one.
   */
  ExternalTaskQuery processVariableValueGreaterThanOrEquals(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and a value less than the given one.
   */
  ExternalTaskQuery processVariableValueLessThan(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and a value less than or equal to the given one.
   */
  ExternalTaskQuery processVariableValueLessThanOrEquals(String variableName, Object variableValue);

  /**
   * Matches the variable names of all {@code processVariableValue} criteria of this query in a case-insensitive
   * way, whether they are added before or after this call.
   */
  ExternalTaskQuery matchVariableNamesIgnoreCase();

  /**
   * Matches the variable values of all {@code processVariableValue} criteria of this query in a case-insensitive
   * way.
   */
  ExternalTaskQuery matchVariableValuesIgnoreCase();

  /**
   * Only select external tasks that are currently suspended
   */
  ExternalTaskQuery suspended();

  /**
   * Only select external tasks that are currently not suspended
   */
  ExternalTaskQuery active();

  /**
   * Only select external tasks that have retries left, that is tasks with retries > 0 and tasks whose retries
   * have not been set yet
   */
  ExternalTaskQuery withRetriesLeft();

  /**
   * Only select external tasks that have retries = 0
   */
  ExternalTaskQuery noRetriesLeft();

  /** Only select external tasks that belong to one of the given tenant ids. */
  ExternalTaskQuery tenantIdIn(String... tenantIds);

  /**
   * Order by external task id (needs to be followed by {@link #asc()} or {@link #desc()}).
   */
  ExternalTaskQuery orderById();

  /**
   * Order by lock expiration time (needs to be followed by {@link #asc()} or {@link #desc()}).
   * Ordering of tasks with no lock expiration time is database-dependent.
   */
  ExternalTaskQuery orderByLockExpirationTime();

  /**
   * Order by process instance id (needs to be followed by {@link #asc()} or {@link #desc()}).
   */
  ExternalTaskQuery orderByProcessInstanceId();

  /**
   * Order by process definition id (needs to be followed by {@link #asc()} or {@link #desc()}).
   */
  ExternalTaskQuery orderByProcessDefinitionId();

  /**
   * Order by process definition key (needs to be followed by {@link #asc()} or {@link #desc()}).
   */
  ExternalTaskQuery orderByProcessDefinitionKey();

  /**
   * Order by tenant id (needs to be followed by {@link #asc()} or {@link #desc()}).
   * Note that the ordering of external tasks without tenant id is database-specific.
   */
  ExternalTaskQuery orderByTenantId();

  /**
   * Order by priority (needs to be followed by {@link #asc()} or {@link #desc()}).
   */
  ExternalTaskQuery orderByPriority();

  /**
   * Order by create time (needs to be followed by {@link #asc()} or {@link #desc()}).
   */
  ExternalTaskQuery orderByCreateTime();
}
