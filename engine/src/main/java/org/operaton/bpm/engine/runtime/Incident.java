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
package org.operaton.bpm.engine.runtime;

import java.util.Date;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

/**
 * An {@link Incident} represents a failure in the execution of
 * a process instance.
 *
 * <p>
 * A possible failure could be for example a failed {@link Job}
 * during the execution, so that the job retry is equal zero
 * (<code>job.retries == 0</code>). In that case an incident
 * will be created an the <code>incidentType</code> will be set
 * to <code>failedJobs</code>.
 * </p>
 *
 * <p>
 * Furthermore, it is possible to create custom incidents with
 * an individually <code>incidentType</code> to indicate a failure
 * in the execution.
 * </p>
 *
 * @author roman.smirnov
 *
 */
public @NullMarked interface Incident {

  /**
   * Handler type for incidents created on job execution failure
   */
  String FAILED_JOB_HANDLER_TYPE = "failedJob";

  /**
   * Handler type for incidents created on external task failure
   */
  String EXTERNAL_TASK_HANDLER_TYPE = "failedExternalTask";

  /**
   * Returns the unique identifier for this incident.
   */
  String getId();

  /**
   * Time when the incident happened.
   */
  Date getIncidentTimestamp();

  /**
   * Returns the type of this incident to identify the
   * kind of incident.
   *
   * <p>
   * For example: <code>failedJobs</code> will be returned
   * in the case of an incident, which identify failed job
   * during the execution of a process instance.
   * </p>
   *
   * @see Incident#FAILED_JOB_HANDLER_TYPE
   * @see Incident#EXTERNAL_TASK_HANDLER_TYPE
   */
  String getIncidentType();

  /**
   * Returns the incident message.
   */
  @Nullable String getIncidentMessage();

  /**
   * Returns the specific execution on which this
   * incident has happened.
   */
  @Nullable String getExecutionId();

  /**
   * Returns the id of the activity of the process instance
   * on which this incident has happened.
   */
  @Nullable String getActivityId();

  /**
   * Returns the id of the activity on which the last exception occurred.
   */
  @Nullable String getFailedActivityId();

  /**
   * Returns the specific process instance on which this
   * incident has happened.
   */
  @Nullable String getProcessInstanceId();

  /**
   * Returns the id of the process definition of this
   * process instance on which the incident has happened.
   */
  @Nullable String getProcessDefinitionId();

  /**
   * Returns the id of the incident on which this incident
   * has been triggered.
   */
  String getCauseIncidentId();

  /**
   * Returns the id of the root incident on which
   * this transitive incident has been triggered.
   */
  String getRootCauseIncidentId();

  /**
   * Returns the payload of this incident.
   */
  @Nullable String getConfiguration();

  /**
   * Returns the id of the tenant this incident belongs to. Can be <code>null</code>
   * if the incident belongs to no single tenant.
   */
  @Nullable String getTenantId();

  /**
   * Returns the id of the job definition the incident belongs to. Can be <code>null</code>
   * if the incident belongs to no job definition.
   */
  @Nullable String getJobDefinitionId();

  /**
   * Returns the history payload of this incident.
   */
  @Nullable String getHistoryConfiguration();

  /**
   * Returns the annotation of this incident
   */
  @Nullable String getAnnotation();

}
