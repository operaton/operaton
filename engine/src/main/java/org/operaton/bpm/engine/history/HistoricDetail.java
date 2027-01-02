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



/** Base class for all kinds of information that is related to
 * either a {@link HistoricProcessInstance} or a {@link HistoricActivityInstance}.
 *
 * @author Tom Baeyens
 */
public @NullMarked interface HistoricDetail {

  /** The unique DB id for this historic detail */
  String getId();

  /** The process definition key reference. */
  @Nullable String getProcessDefinitionKey();

  /** The process definition reference. */
  @Nullable String getProcessDefinitionId();

  /** The root process instance reference */
  @Nullable String getRootProcessInstanceId();

  /** The process instance reference. */
  @Nullable String getProcessInstanceId();

  /** The activity reference in case this detail is related to an activity instance. */
  @Nullable String getActivityInstanceId();

  /** The identifier for the path of execution. */
  @Nullable String getExecutionId();

  /** The case definition key reference. */
  @Nullable String getCaseDefinitionKey();

  /** The case definition reference. */
  @Nullable String getCaseDefinitionId();

  /** The case instance reference. */
  @Nullable String getCaseInstanceId();

  /** The case execution reference. */
  @Nullable String getCaseExecutionId();

  /** The identifier for the task. */
  @Nullable String getTaskId();

  /** The time when this detail occurred */
  Date getTime();

  /**
   * The id of the tenant this historic detail belongs to. Can be <code>null</code>
   * if the historic detail belongs to no single tenant.
   */
  @Nullable String getTenantId();

  /**
   * The id of operation. Helps to link records in different historic tables.
   * References operationId of user operation log entry.
   */
  @Nullable String getUserOperationId();

  /** The time the historic detail will be removed. */
  @Nullable Date getRemovalTime();

}
