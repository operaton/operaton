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

import java.util.Date;
import java.util.Map;

import org.operaton.bpm.engine.ExternalTaskService;

/**
 * Represents an instance of an external task that is created when
 * a service-task like activity (i.e. service task, send task, ...) with
 * attribute {@code operaton:type="external"} is executed.
 *
 * <p>Instances are returned by an {@link ExternalTaskQuery}, see
 * {@link ExternalTaskService#createExternalTaskQuery()}. They are snapshots of the task at the time of the
 * query.</p>
 *
 * @author Thorben Lindhauer
 */
public interface ExternalTask {

  /**
   * @return the id of the task
   */
  String getId();

  /**
   * @return the name of the topic the task belongs to
   */
  String getTopicName();

  /**
   * @return the id of the worker that has most recently locked the task, also if the lock has expired in the
   *   meantime; {@code null} if the task was never locked or was unlocked
   */
  String getWorkerId();

  /**
   * @return the absolute time at which the lock expires; {@code null} if the task was never locked or unlocked
   */
  Date getLockExpirationTime();

  /**
   * @return the absolute time at which the task was created
   */
  Date getCreateTime();

  /**
   * @return the id of the process instance the task exists in
   */
  String getProcessInstanceId();

  /**
   * @return the id of the execution that the task is assigned to
   */
  String getExecutionId();

  /**
   * @return the id of the activity for which the task is created
   */
  String getActivityId();

  /**
   * @return the id of the activity instance in which context the task exists
   */
  String getActivityInstanceId();

  /**
   * @return the id of the process definition the tasks activity belongs to
   */
  String getProcessDefinitionId();

  /**
   * @return the key of the process definition the tasks activity belongs to
   */
  String getProcessDefinitionKey();

  /**
   * @return the version tag of the process definition the tasks activity belongs to
   */
  String getProcessDefinitionVersionTag();

  /**
   * @return the number of retries left. The number of retries is provided by
   *   a task client, therefore the initial value is <code>null</code>.
   *   A task with the value {@code null} is treated as having retries left.
   */
  Integer getRetries();

  /**
   * Returns the short error message submitted with the latest reported failure executing this task.
   * To get the full error details, use {@link ExternalTaskService#getExternalTaskErrorDetails(String)}.
   *
   * @return the error message; {@code null} if no failure was reported previously or if no error message
   *   was submitted
   * @see ExternalTaskService#handleFailure(String, String, String, String, int, long)
   */
  String getErrorMessage();

  /**
   * @return {@code true} if the external task is suspended; a suspended external task
   * cannot be completed, thereby preventing process continuation
   */
  boolean isSuspended();

  /**
   * @return the id of the tenant the task belongs to. Can be {@code null}
   * if the task belongs to no single tenant.
   */
  String getTenantId();

  /**
   * Returns the priority of the external task.
   *
   * @return the priority of the external task
   */
  long getPriority();

  /**
   * Returns the custom extension properties of the external task, if they were loaded.
   *
   * <p>Extension properties are only loaded when tasks are fetched with
   * {@link ExternalTaskQueryTopicBuilder#includeExtensionProperties()}, and are then available with
   * {@link LockedExternalTask#getExtensionProperties()}. An {@link ExternalTaskQuery} does not load them.</p>
   *
   * @return the properties; {@code null} for a task returned by an {@code ExternalTaskQuery}
   */
  Map<String, String> getExtensionProperties();

  /**
   * Returns the business key of the process instance the external task belongs to.
   *
   * @return the business key; {@code null} if the process instance has no business key
   */
  String getBusinessKey();

}
