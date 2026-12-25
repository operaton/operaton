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
package org.operaton.bpm.engine.task;

import java.io.Serializable;
import java.util.Date;
import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.BadUserRequestException;
import org.operaton.bpm.engine.ProcessEngineException;
import org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.operaton.bpm.engine.query.Query;
import org.operaton.bpm.engine.variable.type.ValueType;

/**
 * Allows programmatic querying of {@link Task}s;
 *
 * @author Joram Barrez
 * @author Falko Menge
 */
public @NullMarked interface TaskQuery extends Query<TaskQuery, Task> {

  /**
   * Only select tasks with the given task id (in practice, there will be
   * maximum one of this kind)
   */
  TaskQuery taskId(String taskId);

  /**
   * Only select tasks with the given task ids.
   */
  TaskQuery taskIdIn(String... taskIds);

  /**
   * Only select tasks with the given name.
   * The query will match the names of tasks in a case-insensitive way.
   */
  TaskQuery taskName(@Nullable String name);

  /**
   * Only select tasks with a name not matching the given name/
   * The query will match the names of tasks in a case-insensitive way.
   */
  TaskQuery taskNameNotEqual(@Nullable String name);

  /**
   * Only select tasks with a name matching the parameter.
   * The syntax is that of SQL: for example usage: nameLike(%operaton%).
   * The query will match the names of tasks in a case-insensitive way.
   */
  TaskQuery taskNameLike(String nameLike);

  /**
   * Only select tasks with a name not matching the parameter.
   * The syntax is that of SQL: for example usage: nameNotLike(%operaton%)
   * The query will match the names of tasks in a case-insensitive way.
   */
  TaskQuery taskNameNotLike(String nameNotLike);

  /**
   * Only select tasks with the given description.
   * The query will match the descriptions of tasks in a case-insensitive way.
   */
  TaskQuery taskDescription(String description);

  /**
   * Only select tasks with a description matching the parameter .
   * The syntax is that of SQL: for example usage: descriptionLike(%operaton%)
   * The query will match the descriptions of tasks in a case-insensitive way.
   */
  TaskQuery taskDescriptionLike(String descriptionLike);

  /**
   * Only select tasks with the given priority.
   */
  TaskQuery taskPriority(Integer priority);

  /**
   * Only select tasks with the given priority or higher.
   */
  TaskQuery taskMinPriority(Integer minPriority);

  /**
   * Only select tasks with the given priority or lower.
   */
  TaskQuery taskMaxPriority(Integer maxPriority);

  /**
   * Only select tasks which are assigned to the given user.
   */
  TaskQuery taskAssignee(String assignee);

  /**
   * <p>Only select tasks which are assigned to the user described by the given expression.</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery taskAssigneeExpression(String assigneeExpression);

  /**
   * Only select tasks which are matching the given user.
   * The syntax is that of SQL: for example usage: nameLike(%operaton%)
   */
  TaskQuery taskAssigneeLike(String assignee);

  /**
   * <p>Only select tasks which are assigned to the user described by the given expression.
   * The syntax is that of SQL: for example usage: taskAssigneeLikeExpression("${'%test%'}")</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery taskAssigneeLikeExpression(String assigneeLikeExpression);

  /**
   * Only select tasks which are assigned to one of the given users.
   */
  TaskQuery taskAssigneeIn(String... assignees);

  /**
   * Only select tasks which are not assigned to any of the given users.
   */
  TaskQuery taskAssigneeNotIn(String... assignees);

  /**
   * Only select tasks for which the given user is the owner.
   */
  TaskQuery taskOwner(String owner);

  /**
   * <p>Only select tasks for which the described user by the given expression is the owner.</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery taskOwnerExpression(String ownerExpression);

  /**
   * Only select tasks which don't have an assignee.
   */
  TaskQuery taskUnassigned();

  /**
   * @deprecated Use #taskUnassigned() instead.
   */
  @Deprecated(forRemoval = true, since = "1.0")
  TaskQuery taskUnnassigned();

  /**
   * Only select tasks which have an assignee.
   */
  TaskQuery taskAssigned();

  /**
   * Only select tasks with the given {@link DelegationState}.
   */
  TaskQuery taskDelegationState(@Nullable DelegationState delegationState);

  /**
   * Only select tasks for which the given user or one of his groups is a candidate.
   *
   * <p>
   * Per default it only selects tasks which are not already assigned
   * to a user. To also include assigned task in the result specify
   * {@link #includeAssignedTasks()} in your query.
   * </p>
   *
   * @throws ProcessEngineException  <ul><li>When query is executed and {@link #taskCandidateGroup(String)} or
   *                                 {@link #taskCandidateGroupIn(List)} has been executed on the "and query" instance.
   *                                 No exception is thrown when query is executed and {@link #taskCandidateGroup(String)} or
   *                                 {@link #taskCandidateGroupIn(List)} has been executed on the "or query" instance.
   *                                 <li>When passed user is <code>null</code>.
   *                                 </ul>
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery taskCandidateUser(String candidateUser);

  /**
   * Only select tasks for which the described user by the given expression is a candidate.
   *
   * <p>
   * Per default it only selects tasks which are not already assigned
   * to a user. To also include assigned task in the result specify
   * {@link #includeAssignedTasks()} in your query.
   * </p>
   *
   * @throws ProcessEngineException  <ul><li>When query is executed and {@link #taskCandidateGroup(String)} or
   *                                 {@link #taskCandidateGroupIn(List)} has been executed on the query instance.
   *                                 <li>When passed user is <code>null</code>.
   *                                 </ul>
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery taskCandidateUserExpression(String candidateUserExpression);

  /**
   * Only select tasks for which there exist an {@link IdentityLink} with the given user
   */
  TaskQuery taskInvolvedUser(String involvedUser);

  /**
   * <p>Only select tasks for which there exist an {@link IdentityLink} with the
   * described user by the given expression</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery taskInvolvedUserExpression(String involvedUserExpression);

  /**
   * Only select tasks which have a candidate group
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery withCandidateGroups();

  /**
   * Only select tasks which have no candidate group
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery withoutCandidateGroups();

  /**
   * Only select tasks which have a candidate user
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery withCandidateUsers();

  /**
   * Only select tasks which have no candidate user
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery withoutCandidateUsers();

  /**
   * Only select tasks for which users in the given group are candidates.
   *
   * <p>
   * Per default it only selects tasks which are not already assigned
   * to a user. To also include assigned task in the result specify
   * {@link #includeAssignedTasks()} in your query.
   * </p>
   *
   * @throws ProcessEngineException <ul><li>When query is executed and {@link #taskCandidateUser(String)} or
   *                                {@link #taskCandidateGroupIn(List)} has been executed on the "and query" instance.</li>
   *                                No exception is thrown when query is executed and {@link #taskCandidateUser(String)} or
   *                                {@link #taskCandidateGroupIn(List)} has been executed on the "or query" instance.</li>
   *                                <li>When passed group is <code>null</code>.</li></ul>
   */
  TaskQuery taskCandidateGroup(String candidateGroup);

  /**
   * Only select tasks for which users in the described group by the given expression are candidates.
   *
   * <p>
   * Per default it only selects tasks which are not already assigned
   * to a user. To also include assigned task in the result specify
   * {@link #includeAssignedTasks()} in your query.
   * </p>
   *
   * @throws ProcessEngineException  <ul><li>When query is executed and {@link #taskCandidateUser(String)} or
   *                                 {@link #taskCandidateGroupIn(List)} has been executed on the query instance.
   *                                 <li>When passed group is <code>null</code>.
   *                                 </ul>
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery taskCandidateGroupExpression(String candidateGroupExpression);

  /**
   * Only select tasks whose candidate users belong to groups matching the given parameter.
   * The syntax is that of SQL: for example usage: nameLike(%operaton%)
   *
   * <p>
   * Per default it only selects tasks which are not already assigned
   * to a user. To also include assigned task in the result specify
   * {@link #includeAssignedTasks()} in your query.
   * </p>
   *
   * @throws ProcessEngineException <ul><li>When query is executed and {@link #taskCandidateUser(String)} or
   *                                {@link #taskCandidateUserExpression(String)} (List)} has been executed on the
   *                                "and query" instance. <br>
   *                                No exception is thrown when query is executed and {@link #taskCandidateUser(String)} or
   *                                {@link #taskCandidateUserExpression(String)} has been executed on the "or query" instance.</li>
   *                                <li>When passed group is <code>null</code>.</li></ul>
   */
  TaskQuery taskCandidateGroupLike(String candidateGroupLike);

  /**
   * Only select tasks for which the 'candidateGroup' is one of the given groups.
   *
   * <p>
   * Per default it only selects tasks which are not already assigned
   * to a user. To also include assigned task in the result specify
   * {@link #includeAssignedTasks()} in your query.
   * </p>
   *
   * @throws ProcessEngineException <ul><li>When query is executed and {@link #taskCandidateGroup(String)} or
   *                                {@link #taskCandidateUser(String)} has been executed on the "and query" instance.</li>
   *                                No exception is thrown when query is executed and {@link #taskCandidateGroup(String)} or
   *                                {@link #taskCandidateUser(String)} has been executed on the "or query" instance.</li>
   *                                <li>When passed group list is empty or <code>null</code>.</li></ul>
   */
  TaskQuery taskCandidateGroupIn(List<String> candidateGroups);

  /**
   * Only select tasks for which the 'candidateGroup' is one of the described groups of the given expression.
   *
   * <p>
   * Per default it only selects tasks which are not already assigned
   * to a user. To also include assigned task in the result specify
   * {@link #includeAssignedTasks()} in your query.
   * </p>
   *
   * @throws ProcessEngineException  <ul><li>When query is executed and {@link #taskCandidateGroup(String)} or
   *                                 {@link #taskCandidateUser(String)} has been executed on the query instance.
   *                                 <li>When passed group list is empty or <code>null</code>.</ul>
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery taskCandidateGroupInExpression(String candidateGroupsExpression);

  /**
   * Select both assigned and not assigned tasks for candidate user or group queries.
   * <p>
   * By default {@link #taskCandidateUser(String)}, {@link #taskCandidateGroup(String)}
   * and {@link #taskCandidateGroupIn(List)} queries only select not assigned tasks.
   * </p>
   *
   * @throws ProcessEngineException When no candidate user or group(s) are specified beforehand
   */
  TaskQuery includeAssignedTasks();

  /**
   * Only select tasks for the given process instance id.
   */
  TaskQuery processInstanceId(@Nullable String processInstanceId);

  /**
   * Only select tasks for the given process instance ids.
   */
  TaskQuery processInstanceIdIn(String @Nullable... processInstanceIds);

  /**
   * Only select tasks for the given process instance business key
   */
  TaskQuery processInstanceBusinessKey(@Nullable String processInstanceBusinessKey);

  /**
   * Only select tasks for the given process instance business key described by the given expression
   */
  TaskQuery processInstanceBusinessKeyExpression(String processInstanceBusinessKeyExpression);

  /**
   * Only select tasks for any of the given the given process instance business keys.
   */
  TaskQuery processInstanceBusinessKeyIn(String @Nullable... processInstanceBusinessKeys);

  /**
   * Only select tasks matching the given process instance business key.
   * The syntax is that of SQL: for example usage: nameLike(%operaton%)
   */
  TaskQuery processInstanceBusinessKeyLike(@Nullable String processInstanceBusinessKey);

  /**
   * Only select tasks matching the given process instance business key described by the given expression.
   * The syntax is that of SQL: for example usage: processInstanceBusinessKeyLikeExpression("${ '%operaton%' }")
   */
  TaskQuery processInstanceBusinessKeyLikeExpression(String processInstanceBusinessKeyExpression);

  /**
   * Only select tasks for the given execution.
   */
  TaskQuery executionId(@Nullable String executionId);

  /**
   * Only select task which have one of the activity instance ids.
   **/
  TaskQuery activityInstanceIdIn(String @Nullable... activityInstanceIds);

  /**
   * Only select tasks that are created on the given date.
   **/
  TaskQuery taskCreatedOn(@Nullable Date createTime);

  /**
   * Only select tasks that are created on the date resolved from the given expression.
   **/
  TaskQuery taskCreatedOnExpression(@Nullable String createTimeExpression);

  /**
   * Only select tasks that are created before the given date.
   **/
  TaskQuery taskCreatedBefore(@Nullable Date before);

  /**
   * Only select tasks that are created before the date resolved from the given expression.
   **/
  TaskQuery taskCreatedBeforeExpression(@Nullable String beforeExpression);

  /**
   * Only select tasks that are created after the given date.
   **/
  TaskQuery taskCreatedAfter(@Nullable Date after);

  /**
   * Only select tasks that are created after the date resolved from the given expression.
   **/
  TaskQuery taskCreatedAfterExpression(@Nullable String afterExpression);

  /**
   * Only select tasks that were updated after the given date.
   **/
  TaskQuery taskUpdatedAfter(@Nullable Date after);

  /**
   * Only select tasks that were updated after the date resolved from the given expression.
   **/
  TaskQuery taskUpdatedAfterExpression(@Nullable String afterExpression);

  /**
   * Only select tasks that have no parent (i.e. do not select subtasks).
   **/
  TaskQuery excludeSubtasks();

  /**
   * Only select tasks with the given taskDefinitionKey.
   * The task definition key is the id of the userTask:
   * &lt;userTask id="xxx" .../&gt;
   **/
  TaskQuery taskDefinitionKey(@Nullable String key);

  /**
   * Only select tasks with a taskDefinitionKey that match the given parameter.
   * The syntax is that of SQL: for example usage: taskDefinitionKeyLike("%operaton%").
   * The task definition key is the id of the userTask:
   * &lt;userTask id="xxx" .../&gt;
   **/
  TaskQuery taskDefinitionKeyLike(@Nullable String keyLike);

  /**
   * Only select tasks which have one of the taskDefinitionKeys.
   **/
  TaskQuery taskDefinitionKeyIn(String @Nullable... taskDefinitionKeys);

  /**
   * Only select tasks which do not have one of the taskDefinitionKeys.
   **/
  TaskQuery taskDefinitionKeyNotIn(String @Nullable... taskDefinitionKeys);

  /**
   * Select the tasks which are sub tasks of the given parent task.
   */
  TaskQuery taskParentTaskId(@Nullable String parentTaskId);

  /**
   * Only select tasks for the given case instance id.
   */
  TaskQuery caseInstanceId(String caseInstanceId);

  /**
   * Only select tasks for the given case instance business key
   */
  TaskQuery caseInstanceBusinessKey(String caseInstanceBusinessKey);

  /**
   * Only select tasks matching the given case instance business key.
   * The syntax is that of SQL: for example usage: nameLike(%aBusinessKey%)
   */
  TaskQuery caseInstanceBusinessKeyLike(String caseInstanceBusinessKeyLike);

  /**
   * Only select tasks for the given case execution.
   */
  TaskQuery caseExecutionId(String caseExecutionId);

  /**
   * Only select tasks which are part of a case instance which has the given
   * case definition key.
   */
  TaskQuery caseDefinitionKey(String caseDefinitionKey);

  /**
   * Only select tasks which are part of a case instance which has the given
   * case definition id.
   */
  TaskQuery caseDefinitionId(String caseDefinitionId);

  /**
   * Only select tasks which are part of a case instance which has the given
   * case definition name.
   */
  TaskQuery caseDefinitionName(String caseDefinitionName);

  /**
   * Only select tasks which are part of a case instance which case definition
   * name is like the given parameter.
   * The syntax is that of SQL: for example usage: nameLike(%processDefinitionName%)
   */
  TaskQuery caseDefinitionNameLike(String caseDefinitionNameLike);

  /**
   * All queries for task-, process- and case-variables will match the variable names in a case-insensitive way.
   */
  TaskQuery matchVariableNamesIgnoreCase();

  /**
   * All queries for task-, process- and case-variables will match the variable values in a case-insensitive way.
   */
  TaskQuery matchVariableValuesIgnoreCase();

  /**
   * Only select tasks which have a local task variable with the given name
   * set to the given value.
   */
  TaskQuery taskVariableValueEquals(String variableName, @Nullable Object variableValue);

  /**
   * Only select tasks which have a local task variable with the given name, but
   * with a different value than the passed value.
   * Byte-arrays and {@link Serializable} objects (which are not primitive type wrappers)
   * are not supported.
   */
  TaskQuery taskVariableValueNotEquals(String variableName, @Nullable Object variableValue);

  /**
   * Only select tasks which have a local task variable with the given name
   * matching the given value.
   * The syntax is that of SQL: for example usage: valueLike(%value%)
   */
  TaskQuery taskVariableValueLike(String variableName, String variableValue);

  /**
   * Only select tasks which have a local task variable with the given name
   * and a value greater than the given one.
   */
  TaskQuery taskVariableValueGreaterThan(String variableName, Object variableValue);

  /**
   * Only select tasks which have a local task variable with the given name
   * and a value greater than or equal to the given one.
   */
  TaskQuery taskVariableValueGreaterThanOrEquals(String variableName, Object variableValue);

  /**
   * Only select tasks which have a local task variable with the given name
   * and a value less than the given one.
   */
  TaskQuery taskVariableValueLessThan(String variableName, Object variableValue);

  /**
   * Only select tasks which have a local task variable with the given name
   * and a value less than or equal to the given one.
   */
  TaskQuery taskVariableValueLessThanOrEquals(String variableName, Object variableValue);

  /**
   * Only select tasks which have are part of a process that have a variable
   * with the given name set to the given value.
   */
  TaskQuery processVariableValueEquals(String variableName, @Nullable Object variableValue);

  /**
   * Only select tasks which have a variable with the given name, but
   * with a different value than the passed value.
   * Byte-arrays and {@link Serializable} objects (which are not primitive type wrappers)
   * are not supported.
   */
  TaskQuery processVariableValueNotEquals(String variableName, @Nullable Object variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and matching the given value.
   * The syntax is that of SQL: for example usage: valueLike(%value%)
   */
  TaskQuery processVariableValueLike(String variableName, String variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and not matching the given value.
   * The syntax is that of SQL: for example usage: valueNotLike(%value%)
   */
  TaskQuery processVariableValueNotLike(String variableName, String variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and a value greater than the given one.
   */
  TaskQuery processVariableValueGreaterThan(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and a value greater than or equal to the given one.
   */
  TaskQuery processVariableValueGreaterThanOrEquals(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and a value less than the given one.
   */
  TaskQuery processVariableValueLessThan(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a process that have a variable
   * with the given name and a value greater than or equal to the given one.
   */
  TaskQuery processVariableValueLessThanOrEquals(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a case instance that have a variable
   * with the given name set to the given value. The type of variable is determined based
   * on the value, using types configured in {@link ProcessEngineConfigurationImpl#getVariableSerializers()}.
   * <p>
   * Byte-arrays and {@link Serializable} objects (which are not primitive type wrappers)
   * are not supported.
   * </p>
   *
   * @param variableName name of the variable, cannot be {@code null}.
   */
  TaskQuery caseInstanceVariableValueEquals(String variableName, @Nullable Object variableValue);

  /**
   * Only select tasks which are part of a case instance that have a variable
   * with the given name, but with a different value than the passed value. The
   * type of variable is determined based on the value, using types configured
   * in {@link ProcessEngineConfigurationImpl#getVariableSerializers()}.
   * <p>
   * Byte-arrays and {@link Serializable} objects (which are not primitive type wrappers)
   * are not supported.
   * </p>
   *
   * @param variableName name of the variable, cannot be {@code null}.
   */
  TaskQuery caseInstanceVariableValueNotEquals(String variableName, @Nullable Object variableValue);

  /**
   * Only select tasks which are part of a case instance that have a variable value
   * like the given value.
   * <p>
   * This be used on string variables only.
   * </p>
   *
   * @param variableName  variable name, cannot be {@code null}.
   * @param variableValue variable value. The string can include the
   *                      wildcard character '%' to express like-strategy:
   *                      starts with (string%), ends with (%string) or contains (%string%).
   */
  TaskQuery caseInstanceVariableValueLike(String variableName, String variableValue);

  /**
   * Only select tasks which are part of a case instance that have a variable value
   * not like the given value.
   * <p>
   * This be used on string variables only.
   * </p>
   *
   * @param variableName  variable name, cannot be {@code null}.
   * @param variableValue variable value. The string can include the
   *                      wildcard character '%' to express like-strategy:
   *                      starts with (string%), ends with (%string) or contains (%string%).
   */
  TaskQuery caseInstanceVariableValueNotLike(String variableName, String variableValue);

  /**
   * Only select tasks which are part of a case instance that have a variable
   * with the given name and a variable value greater than the passed value.
   * <p>
   * Booleans, Byte-arrays and {@link Serializable} objects (which are not primitive type wrappers)
   * are not supported.
   * </p>
   *
   * @param variableName variable name, cannot be {@code null}.
   */
  TaskQuery caseInstanceVariableValueGreaterThan(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a case instance that have a
   * variable value greater than or equal to the passed value.
   * <p>
   * Booleans, Byte-arrays and {@link Serializable} objects (which
   * are not primitive type wrappers) are not supported.
   * </p>
   *
   * @param variableName variable name, cannot be {@code null}.
   */
  TaskQuery caseInstanceVariableValueGreaterThanOrEquals(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a case instance that have a variable
   * value less than the passed value.
   * <p>
   * Booleans, Byte-arrays and {@link Serializable} objects (which are not primitive type wrappers)
   * are not supported.
   * </p>
   *
   * @param variableName variable name, cannot be {@code null}.
   */
  TaskQuery caseInstanceVariableValueLessThan(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a case instance that have a variable
   * value less than or equal to the passed value.
   * <p>
   * Booleans, Byte-arrays and {@link Serializable} objects (which are not primitive type wrappers)
   * are not supported.
   * </p>
   *
   * @param variableName variable name, cannot be {@code null}.
   */
  TaskQuery caseInstanceVariableValueLessThanOrEquals(String variableName, Object variableValue);

  /**
   * Only select tasks which are part of a process instance which has the given
   * process definition key.
   */
  TaskQuery processDefinitionKey(@Nullable String processDefinitionKey);

  /**
   * Only select tasks which are part of a process instance which has one of the
   * given process definition keys.
   */
  TaskQuery processDefinitionKeyIn(String @Nullable... processDefinitionKeys);

  /**
   * Only select tasks which are part of a process instance which has the given
   * process definition id.
   */
  TaskQuery processDefinitionId(@Nullable String processDefinitionId);

  /**
   * Only select tasks which are part of a process instance which has the given
   * process definition name.
   */
  TaskQuery processDefinitionName(@Nullable String processDefinitionName);

  /**
   * Only select tasks which are part of a process instance which process definition
   * name  is like the given parameter.
   * The syntax is that of SQL: for example usage: nameLike(%processDefinitionName%)
   */
  TaskQuery processDefinitionNameLike(@Nullable String processDefinitionName);

  /**
   * Only select tasks with the given due date.
   */
  TaskQuery dueDate(@Nullable Date dueDate);

  /**
   * <p>Only select tasks with the described due date by the given expression.</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery dueDateExpression(@Nullable String dueDateExpression);

  /**
   * Only select tasks which have a due date before the given date.
   */
  TaskQuery dueBefore(@Nullable Date dueDate);

  /**
   * <p>Only select tasks which have a due date before the described date by the given expression.</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery dueBeforeExpression(@Nullable String dueDateExpression);

  /**
   * Only select tasks which have a due date after the given date.
   */
  TaskQuery dueAfter(@Nullable Date dueDate);

  /**
   * <p>Only select tasks which have a due date after the described date by the given expression.</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery dueAfterExpression(@Nullable String dueDateExpression);

  /**
   * Only select tasks with the given follow-up date.
   */
  TaskQuery followUpDate(@Nullable Date followUpDate);

  /**
   * <p>Only select tasks with the described follow-up date by the given expression.</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery followUpDateExpression(@Nullable String followUpDateExpression);

  /**
   * Only select tasks which have a follow-up date before the given date.
   */
  TaskQuery followUpBefore(@Nullable Date followUpDate);

  /**
   * <p>Only select tasks which have a follow-up date before the described date by the given expression.</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery followUpBeforeExpression(@Nullable String followUpDateExpression);

  /**
   * Only select tasks which have no follow-up date or a follow-up date before the given date.
   * Serves the typical use case "give me all tasks without follow-up or follow-up date which is already due"
   */
  TaskQuery followUpBeforeOrNotExistent(@Nullable Date followUpDate);

  /**
   * <p>Only select tasks which have no follow-up date or a follow-up date before the described date by the given expression.
   * Serves the typical use case "give me all tasks without follow-up or follow-up date which is already due"</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery followUpBeforeOrNotExistentExpression(@Nullable String followUpDateExpression);

  /**
   * Only select tasks which have a follow-up date after the given date.
   */
  TaskQuery followUpAfter(@Nullable Date followUpDate);

  /**
   * <p>Only select tasks which have a follow-up date after the described date by the given expression.</p>
   *
   * @throws BadUserRequestException <ul><li>When the query is executed and expressions are disabled for adhoc queries
   *                                 (in case the query is executed via {@link #list()}, {@link #listPage(int, int)}, {@link #singleResult()}, or {@link #count()})
   *                                 or stored queries (in case the query is stored along with a filter).
   *                                 Expression evaluation can be activated by setting the process engine configuration properties
   *                                 <code>enableExpressionsInAdhocQueries</code> (default <code>false</code>) and
   *                                 <code>enableExpressionsInStoredQueries</code> (default <code>true</code>) to <code>true</code>.
   */
  TaskQuery followUpAfterExpression(@Nullable String followUpDateExpression);

  /**
   * Only select tasks which are suspended, because its process instance was suspended.
   */
  TaskQuery suspended();

  /**
   * Only select tasks which are active (i.e. not suspended)
   */
  TaskQuery active();

  /**
   * If called, the form keys and form references of the fetched tasks are initialized and
   * {@link Task#getFormKey()} and {@link Task#getOperatonFormRef()} will return a value (in
   * case the task has is linked to a form).
   *
   * @return the query itself
   * @throws ProcessEngineException When method has been executed within "or query". Method must be executed on the base query.
   */
  TaskQuery initializeFormKeys();

  /**
   * Only select tasks with one of the given tenant ids.
   *
   * @throws ProcessEngineException <ul>
   *                                <li>When a query is executed and {@link #withoutTenantId()} has been executed on
   *                                the "and query" instance. No exception is thrown when a query is executed
   *                                and {@link #withoutTenantId()} has been executed on the "or query" instance.
   *                                </li>
   *                                <li>When a <code>null</code> tenant id is passed.</li>
   *                                </ul>
   */
  TaskQuery tenantIdIn(String... tenantIds);

  /**
   * Only select tasks which have no tenant id.
   *
   * @throws ProcessEngineException When query is executed and {@link #tenantIdIn(String...)}
   *                                has been executed on the "and query" instance. No exception is thrown when query is
   *                                executed and {@link #tenantIdIn(String...)} has been executed on the "or query" instance.
   */
  TaskQuery withoutTenantId();

  /**
   * Only select tasks which have no due date.
   */
  TaskQuery withoutDueDate();

  // ordering ////////////////////////////////////////////////////////////

  /**
   * Order by task id (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByTaskId();

  /**
   * Order by task name (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByTaskName();

  /**
   * Order by task name case insensitive (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByTaskNameCaseInsensitive();

  /**
   * Order by description (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByTaskDescription();

  /**
   * Order by priority (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByTaskPriority();

  /**
   * Order by assignee (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByTaskAssignee();

  /**
   * Order by the time on which the tasks were created (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByTaskCreateTime();

  /**
   * Order by the time the task was updated last (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByLastUpdated();

  /**
   * Order by process instance id (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByProcessInstanceId();

  /**
   * Order by case instance id (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByCaseInstanceId();

  /**
   * Order by execution id (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByExecutionId();

  /**
   * Order by case execution id (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByCaseExecutionId();

  /**
   * Order by due date (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByDueDate();

  /**
   * Order by follow-up date (needs to be followed by {@link #asc()} or {@link #desc()}).
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByFollowUpDate();

  /**
   * Order by a process instance variable value of a certain type. Calling this method multiple times
   * specifies secondary, tertiary orderings, etc. The ordering of variables with <code>null</code>
   * values is database-specific.
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByProcessVariable(String variableName, ValueType valueType);

  /**
   * Order by an execution variable value of a certain type. Calling this method multiple times
   * specifies secondary, tertiary orderings, etc. The ordering of variables with <code>null</code>
   * values is database-specific.
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByExecutionVariable(String variableName, ValueType valueType);

  /**
   * Order by a task variable value of a certain type. Calling this method multiple times
   * specifies secondary, tertiary orderings, etc. The ordering of variables with <code>null</code>
   * values is database-specific.
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByTaskVariable(String variableName, ValueType valueType);

  /**
   * Order by a task variable value of a certain type. Calling this method multiple times
   * specifies secondary, tertiary orderings, etc. The ordering of variables with <code>null</code>
   * values is database-specific.
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByCaseExecutionVariable(String variableName, ValueType valueType);

  /**
   * Order by a task variable value of a certain type. Calling this method multiple times
   * specifies secondary, tertiary orderings, etc. The ordering of variables with <code>null</code>
   * values is database-specific.
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByCaseInstanceVariable(String variableName, ValueType valueType);

  /**
   * Order by tenant id (needs to be followed by {@link #asc()} or {@link #desc()}).
   * Note that the ordering of tasks without tenant id is database-specific.
   *
   * @throws ProcessEngineException When method has been executed within "or query".
   */
  TaskQuery orderByTenantId();

  /**
   * <p>After calling or(), a chain of several filter criteria could follow. Each filter criterion that follows or()
   * will be linked together with an OR expression until the OR query is terminated. To terminate the OR query right
   * after the last filter criterion was applied, {@link #endOr()} must be invoked.</p>
   *
   * @return an object of the type {@link TaskQuery} on which an arbitrary amount of filter criteria could be applied.
   * The several filter criteria will be linked together by an OR expression.
   * @throws ProcessEngineException when or() has been invoked directly after or() or after or() and trailing filter
   *                                criteria. To prevent throwing this exception, {@link #endOr()} must be invoked after a chain of filter criteria to
   *                                mark the end of the OR query.
   */
  TaskQuery or();

  /**
   * <p>endOr() terminates an OR query on which an arbitrary amount of filter criteria were applied. To terminate the
   * OR query which has been started by invoking {@link #or()}, endOr() must be invoked. Filter criteria which are
   * applied after calling endOr() are linked together by an AND expression.</p>
   *
   * @return an object of the type {@link TaskQuery} on which an arbitrary amount of filter criteria could be applied.
   * The filter criteria will be linked together by an AND expression.
   * @throws ProcessEngineException when endOr() has been invoked before {@link #or()} was invoked. To prevent throwing
   *                                this exception, {@link #or()} must be invoked first.
   */
  TaskQuery endOr();

  /**
   * Evaluates existence of attachment and comments associated with the task, defaults to false.
   * Adding the filter will do additional attachment and comments queries to the database,
   * it might slow down the query in case of tables having high volume of data.
   */
  TaskQuery withCommentAttachmentInfo();
}
