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
package org.operaton.bpm.engine.management;

import org.operaton.bpm.engine.query.Query;

/**
 * A query for runtime statistics of the activities of a single process definition, created with
 * {@link org.operaton.bpm.engine.ManagementService#createActivityStatisticsQuery(String)}.
 *
 * <p>The result contains one {@link ActivityStatistics} for every activity of the process definition that
 * currently has runtime data: at least one active execution or, if requested, at least one failed job or
 * incident. Activities without such data are not part of the result, so the result is empty if there is no such
 * data for the process definition. By default only the active executions are counted. Failed jobs and incidents
 * are counted only if requested with {@link #includeFailedJobs()}, {@link #includeIncidents()} or
 * {@link #includeIncidentsForType(String)}; otherwise {@link ActivityStatistics#getFailedJobs()} is {@code 0}
 * and {@link ActivityStatistics#getIncidentStatistics()} is empty. The query offers no ordering criteria.</p>
 *
 * <p>The following returns, for each activity, the number of active executions, failed jobs and incidents:</p>
 *
 * <pre>{@code
 * List<ActivityStatistics> statistics = managementService
 *   .createActivityStatisticsQuery(processDefinitionId)
 *   .includeFailedJobs()
 *   .includeIncidents()
 *   .list();
 * }</pre>
 *
 * <p>Executing the query throws a {@link org.operaton.bpm.engine.ProcessEngineException ProcessEngineException} if the
 * process
 * definition id is {@code null}, or if both {@code includeIncidents()} and {@code includeIncidentsForType(String)}
 * were called.</p>
 *
 * <p>If authorization is enabled, executing the query throws an
 * {@link org.operaton.bpm.engine.AuthorizationException AuthorizationException} if the user has no
 * {@link org.operaton.bpm.engine.authorization.Permissions#READ READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#PROCESS_DEFINITION PROCESS_DEFINITION}.
 * Executions, failed jobs and
 * incidents are only counted for the process instances for which the user has {@code READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#PROCESS_INSTANCE PROCESS_INSTANCE} or
 * {@link org.operaton.bpm.engine.authorization.Permissions#READ_INSTANCE READ_INSTANCE} permission on
 * {@code PROCESS_DEFINITION}.</p>
 */
public interface ActivityStatisticsQuery extends Query<ActivityStatisticsQuery, ActivityStatistics> {

  /**
   * Includes the number of failed jobs of each activity in the result, that is jobs that have no retries left.
   */
  ActivityStatisticsQuery includeFailedJobs();

  /**
   * Includes the number of incidents of each activity in the result, grouped by incident type. Cannot be
   * combined with {@link #includeIncidentsForType(String)}.
   */
  ActivityStatisticsQuery includeIncidents();

  /**
   * Includes the number of incidents of each activity in the result, restricted to incidents whose type equals
   * the given incident type, for example {@link org.operaton.bpm.engine.runtime.Incident#FAILED_JOB_HANDLER_TYPE}.
   * Cannot be combined with {@link #includeIncidents()}.
   */
  ActivityStatisticsQuery includeIncidentsForType(String incidentType);
}
