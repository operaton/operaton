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
 * A query for runtime statistics aggregated by process definition, created with
 * {@link org.operaton.bpm.engine.ManagementService#createProcessDefinitionStatisticsQuery()}.
 *
 * <p>The result contains one {@link ProcessDefinitionStatistics} for every version of every process definition,
 * including process definitions without running process instances. By default only the running process
 * instances are counted. Failed jobs and incidents are counted only if requested with
 * {@link #includeFailedJobs()}, {@link #includeIncidents()}, {@link #includeRootIncidents()} or
 * {@link #includeIncidentsForType(String)}; otherwise {@link ProcessDefinitionStatistics#getFailedJobs()} is
 * {@code 0} and {@link ProcessDefinitionStatistics#getIncidentStatistics()} is empty. The query offers no
 * ordering criteria.</p>
 *
 * <p>The following returns, for each process definition, the number of running process instances, failed jobs
 * and incidents:</p>
 *
 * <pre>{@code
 * List<ProcessDefinitionStatistics> statistics = managementService
 *   .createProcessDefinitionStatisticsQuery()
 *   .includeFailedJobs()
 *   .includeIncidents()
 *   .list();
 * }</pre>
 *
 * <p>Only one of {@code includeIncidents()}, {@code includeRootIncidents()} and
 * {@code includeIncidentsForType(String)} can be used in a query. Executing a query that combines them throws a
 * {@link org.operaton.bpm.engine.ProcessEngineException ProcessEngineException}.</p>
 *
 * <p>If authorization is enabled, the result only contains the process definitions for which the user has
 * {@link org.operaton.bpm.engine.authorization.Permissions#READ READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#PROCESS_DEFINITION PROCESS_DEFINITION}.
 * The numbers of such a process
 * definition cover all its process instances, regardless of the user's permissions on them. The query does not
 * throw an {@link org.operaton.bpm.engine.AuthorizationException AuthorizationException}.</p>
 */
public interface ProcessDefinitionStatisticsQuery extends Query<ProcessDefinitionStatisticsQuery, ProcessDefinitionStatistics> {

  /**
   * Includes the number of failed jobs of each process definition in the result, that is jobs that have no
   * retries left.
   */
  ProcessDefinitionStatisticsQuery includeFailedJobs();

  /**
   * Includes the number of incidents of each process definition in the result, grouped by incident type.
   */
  ProcessDefinitionStatisticsQuery includeIncidents();

  /**
   * Includes the number of root cause incidents of each process definition in the result, grouped by incident
   * type. Unlike {@link #includeIncidents()}, this only counts incidents that are their own root cause (see
   * {@link org.operaton.bpm.engine.runtime.Incident#getRootCauseIncidentId()}).
   */
  ProcessDefinitionStatisticsQuery includeRootIncidents();

  /**
   * Includes the number of incidents of each process definition in the result, restricted to incidents whose
   * type equals the given incident type, for example
   * {@link org.operaton.bpm.engine.runtime.Incident#FAILED_JOB_HANDLER_TYPE}.
   */
  ProcessDefinitionStatisticsQuery includeIncidentsForType(String incidentType);
}
