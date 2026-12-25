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
package org.operaton.bpm.engine.delegate;

import java.util.Collection;
import java.util.Date;
import java.util.Set;

import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.ProcessEngineException;
import org.operaton.bpm.engine.task.IdentityLink;
import org.operaton.bpm.engine.task.IdentityLinkType;
import org.operaton.bpm.model.bpmn.instance.UserTask;

/**
 * The task a {@link TaskListener} is notified about. It gives access to the properties, identity links and
 * variables of the task and to the execution or case execution the task belongs to.
 *
 * <p>Changes made through this interface take part in the current command, but differ from the same changes
 * made through {@link org.operaton.bpm.engine.TaskService}:</p>
 * <ul>
 *   <li>They do not fire the {@link TaskListener#EVENTNAME_UPDATE update} event.</li>
 *   <li>A changed assignee fires the {@link TaskListener#EVENTNAME_ASSIGNMENT assignment} event only when the
 *       change is made in a listener for the {@code create} or {@code update} event. The event then fires once
 *       the listeners of that event have been invoked.</li>
 *   <li>The existence of users and groups is not checked.</li>
 * </ul>
 *
 * <h2>Variables</h2>
 *
 * <p>The task is a variable scope of its own, with the execution or case execution as parent scope. As described
 * for {@link VariableScope#setVariable(String, Object)}, {@code setVariable} therefore writes to the execution
 * hierarchy unless the task already has a local variable of that name; use
 * {@link VariableScope#setVariableLocal(String, Object)} to create a variable on the task itself.</p>
 *
 * @author Joram Barrez
 * @author Daniel Meyer
 * @author Sebastian Menski
 */
public interface DelegateTask extends VariableScope, BpmnModelExecutionContext, ProcessEngineServicesAware {

  /** DB id of the task. */
  String getId();

  /** Name or title of the task. */
  String getName();

  /** Change the name of the task. */
  void setName(String name);

  /** Free text description of the task. */
  String getDescription();

  /** Change the description of the task */
  void setDescription(String description);

  /** indication of how important/urgent this task is with a number between
   * 0 and 100 where higher values mean a higher priority and lower values mean
   * lower priority: [0..19] lowest, [20..39] low, [40..59] normal, [60..79] high
   * [80..100] highest */
  int getPriority();

  /** indication of how important/urgent this task is with a number between
   * 0 and 100 where higher values mean a higher priority and lower values mean
   * lower priority: [0..19] lowest, [20..39] low, [40..59] normal, [60..79] high
   * [80..100] highest. The range is a convention, the value is not validated. */
  void setPriority(int priority);

  /** Reference to the process instance or {@code null} if it is not related to a process instance. */
  @Nullable String getProcessInstanceId();

  /** Reference to the path of execution or {@code null} if it is not related to a process instance. */
  @Nullable String getExecutionId();

  /** Reference to the process definition or {@code null} if it is not related to a process. */
  @Nullable String getProcessDefinitionId();

  /** Reference to the case instance or {@code null} if it is not related to a case instance. */
  @Nullable String getCaseInstanceId();

  /** Reference to the case execution or {@code null} if it is not related to a case instance. */
  @Nullable String getCaseExecutionId();

  /** Reference to the case definition or {@code null} if it is not related to a case. */
  @Nullable String getCaseDefinitionId();

  /** The date/time when this task was created */
  Date getCreateTime();

  /**
   * The date/time when this task was last updated.
   * All operations that fire {@link TaskListener#EVENTNAME_UPDATE} count as an update to the task.
   * Returns {@code null} if the task was never updated before (i.e. it was only created).
   * */
  Date getLastUpdated();

  /**
   * The id of the user task in the process or of the human task plan item in the case that defines this task.
   */
  @Nullable String getTaskDefinitionKey();

  /**
   * Returns the execution currently at the task, or {@code null} if the task does not belong to a process
   * instance.
   */
  DelegateExecution getExecution();

  /**
   * Returns the case execution currently at the task, or {@code null} if the task does not belong to a case
   * instance.
   */
  DelegateCaseExecution getCaseExecution();

  /**
   * Returns the event name which triggered the task listener to fire for this task. This is one of the
   * {@code EVENTNAME_*} constants of {@link TaskListener}.
   */
  String getEventName();

  /** Adds the given user as a candidate user to this task. */
  void addCandidateUser(String userId);

  /** Adds multiple users as candidate user to this task. */
  void addCandidateUsers(Collection<String> candidateUsers);

  /** Adds the given group as candidate group to this task */
  void addCandidateGroup(String groupId);

  /** Adds multiple groups as candidate group to this task. */
  void addCandidateGroups(Collection<String> candidateGroups);

  /**
   * The {@link org.operaton.bpm.engine.identity.User#getId() userId} of the person that is responsible for this
   * task. This is used when a task is
   * {@link org.operaton.bpm.engine.TaskService#delegateTask(String, String) delegated}.
   */
  String getOwner();

  /**
   * Sets the {@link org.operaton.bpm.engine.identity.User#getId() userId} of the person that is responsible for
   * this task.
   *
   * @throws ProcessEngineException if the task is suspended
   */
  void setOwner(String owner);

  /**
   * The {@link org.operaton.bpm.engine.identity.User#getId() userId} of the person to which this task is
   * assigned or delegated.
   */
  String getAssignee();

  /**
   * Sets the {@link org.operaton.bpm.engine.identity.User#getId() userId} of the person to which this task is
   * assigned. Whether this fires the {@link TaskListener#EVENTNAME_ASSIGNMENT assignment} event is described in
   * the class comment.
   *
   * @param assignee the user id, or {@code null} to unassign the task
   * @throws ProcessEngineException if the task is suspended
   */
  void setAssignee(String assignee);

  /** Due date of the task. */
  Date getDueDate();

  /** Change due date of the task. */
  void setDueDate(Date dueDate);

  /**
   * Returns the reason why the task is deleted. It is only set while the task is being deleted, that is in
   * listeners for the {@link TaskListener#EVENTNAME_DELETE delete} event, and is {@code null} otherwise,
   * including in listeners for the {@code complete} event.
   */
  String getDeleteReason();

  /**
   * Involves a user with a task. The type of identity link is defined by the given identityLinkType.
   * @param userId id of the user involve, cannot be {@code null}.
   * @param identityLinkType type of identityLink, cannot be {@code null} (@see {@link IdentityLinkType}).
   * @throws ProcessEngineException if the task is suspended
   */
  void addUserIdentityLink(String userId, String identityLinkType);

  /**
   * Involves a group with group task. The type of identityLink is defined by the given identityLink.
   * @param groupId id of the group to involve, cannot be {@code null}.
   * @param identityLinkType type of identity, cannot be {@code null} (@see {@link IdentityLinkType}).
   * @throws ProcessEngineException if the task is suspended
   */
  void addGroupIdentityLink(String groupId, String identityLinkType);

  /**
   * Convenience shorthand for {@link #deleteUserIdentityLink(String, String)}; with type {@link IdentityLinkType#CANDIDATE}
   * @param userId id of the user to remove as candidate; {@code null} is ignored
   * @throws ProcessEngineException if the task is suspended
   */
  void deleteCandidateUser(String userId);

  /**
   * Convenience shorthand for {@link #deleteGroupIdentityLink(String, String)}; with type {@link IdentityLinkType#CANDIDATE}
   * @param groupId id of the group to remove as candidate; {@code null} is ignored
   * @throws ProcessEngineException if the task is suspended
   */
  void deleteCandidateGroup(String groupId);

  /**
   * Removes the association between a user and a task for the given identityLinkType. Does nothing if there is
   * no such association.
   * @param userId id of the user involve; {@code null} is ignored
   * @param identityLinkType type of identityLink, cannot be {@code null} (@see {@link IdentityLinkType}).
   * @throws ProcessEngineException if the task is suspended
   */
  void deleteUserIdentityLink(String userId, String identityLinkType);

  /**
   * Removes the association between a group and a task for the given identityLinkType. Does nothing if there is
   * no such association.
   * @param groupId id of the group to involve; {@code null} is ignored
   * @param identityLinkType type of identity, cannot be {@code null} (@see {@link IdentityLinkType}).
   * @throws ProcessEngineException if the task is suspended
   */
  void deleteGroupIdentityLink(String groupId, String identityLinkType);

  /**
   * Retrieves the candidate users and groups associated with the task.
   * @return set of {@link IdentityLink}s of type {@link IdentityLinkType#CANDIDATE}.
   */
  Set<IdentityLink> getCandidates();

  /**
   * Provides access to the current {@link UserTask} Element from the Bpmn Model.
   * @return the current {@link UserTask} Element from the Bpmn Model, or {@code null} if the task does not
   *         belong to a process instance
   */
  @Override
  UserTask getBpmnModelElementInstance();

  /**
   * Return the id of the tenant this task belongs to. Can be <code>null</code>
   * if the task belongs to no single tenant.
   */
  String getTenantId();

  /** Follow-up date of the task. */
  Date getFollowUpDate();

  /** Change follow-up date of the task. */
  void setFollowUpDate(Date followUpDate);

  /**
   * Completes the task from within a task listener. The listeners for the
   * {@link TaskListener#EVENTNAME_COMPLETE complete} event are invoked and, for a task of a process instance,
   * the execution leaves the user task. For a task of a case instance, the case execution is completed.
   *
   * @throws ProcessEngineException if called in a listener for the {@code complete} or {@code delete} event or if
   *         the task is already completed; the cause is an {@link IllegalStateException}. Also if a task
   *         of a process instance is suspended.
   */
  void complete();
}
