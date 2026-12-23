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
package org.operaton.bpm.engine.history;

import java.util.Date;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.identity.GroupQuery;
import org.operaton.bpm.engine.identity.UserQuery;
import org.operaton.bpm.engine.task.IdentityLinkType;

/**
 * An historic identity link stores the association of a task with a certain identity.
 *
 * <p>
 * For example, historic identity link is logged on the following conditions:
 * </p>
 * <ul>
 *   <li>a user can be an assignee/Candidate/Owner (= identity link type) for a task</li>
 *   <li>a group can be a candidate-group (= identity link type) for a task</li>
 *   <li>a user can be a candidate in the scope of process definition</li>
 *   <li>a group can be a candidate-group in the scope of process definition</li>
 * </ul>
 *
 * <p>
 * For every log, an operation type (add/delete) is added to the database
 * based on the identity link operation
 * </p>
 */
public @NullMarked interface HistoricIdentityLinkLog {

  /**
   * Returns the id of historic identity link (Candidate or Assignee or Owner).
   */
  String getId();
  /**
   * Returns the type of link (Candidate or Assignee or Owner).
   * See {@link IdentityLinkType} for the native supported types by the process engine.
   */
  @Nullable String getType();

  /**
   * If the identity link involves a user, then this will be a non-null id of a user.
   * That userId can be used to query for user information through the {@link UserQuery} API.
   */
  @Nullable String getUserId();

  /**
   * If the identity link involves a group, then this will be a non-null id of a group.
   * That groupId can be used to query for user information through the {@link GroupQuery} API.
   */
  @Nullable String getGroupId();

  /**
   * The id of the task associated with this identity link.
   */
  @Nullable String getTaskId();

  /**
   * Returns the userId of the user who assigns a task to the user
   *
   */
  @Nullable String getAssignerId();

  /**
   * Returns the type of identity link history (add or delete identity link)
   */
  @Nullable String getOperationType();

  /**
   * Returns the time of identity link event (Creation/Deletion)
   */
  Date getTime();

  /**
   * Returns the id of the related process definition
   */
  @Nullable String getProcessDefinitionId();

  /**
   * Returns the key of the related process definition
   */
  @Nullable String getProcessDefinitionKey();

  /**
   * Returns the id of the related tenant
   */
  @Nullable String getTenantId();

  /**
   * Returns the root process instance id of
   * the related process instance
   */
  @Nullable String getRootProcessInstanceId();

  /** The time the historic identity link log will be removed. */
  @Nullable Date getRemovalTime();

}
