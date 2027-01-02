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
 * A query for runtime statistics aggregated by deployment, created with
 * {@link org.operaton.bpm.engine.ManagementService#createDeploymentStatisticsQuery()}.
 *
 * <p>The result contains one {@link DeploymentStatistics} for every deployment, including deployments without
 * running process instances. By default only the running process instances are counted. Failed jobs and
 * incidents are counted only if requested with {@link #includeFailedJobs()}, {@link #includeIncidents()} or
 * {@link #includeIncidentsForType(String)}; otherwise {@link DeploymentStatistics#getFailedJobs()} is {@code 0}
 * and {@link DeploymentStatistics#getIncidentStatistics()} is empty. The query offers no ordering criteria.</p>
 *
 * <p>The following returns, for each deployment, the number of running process instances, failed jobs and
 * incidents:</p>
 *
 * <pre>{@code
 * List<DeploymentStatistics> statistics = managementService
 *   .createDeploymentStatisticsQuery()
 *   .includeFailedJobs()
 *   .includeIncidents()
 *   .list();
 * }</pre>
 *
 * <p>Executing the query throws a {@link org.operaton.bpm.engine.ProcessEngineException ProcessEngineException} if both
 * {@code includeIncidents()} and {@code includeIncidentsForType(String)} were called.</p>
 *
 * <p>If authorization is enabled, the result only contains the deployments for which the user has
 * {@link org.operaton.bpm.engine.authorization.Permissions#READ READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#DEPLOYMENT DEPLOYMENT}. Process instances, failed jobs and
 * incidents are only counted for the process instances for which the user has {@code READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#PROCESS_INSTANCE PROCESS_INSTANCE} or
 * {@link org.operaton.bpm.engine.authorization.Permissions#READ_INSTANCE READ_INSTANCE} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#PROCESS_DEFINITION PROCESS_DEFINITION}.
 * The query does not throw an
 * {@link org.operaton.bpm.engine.AuthorizationException AuthorizationException}.</p>
 */
public interface DeploymentStatisticsQuery extends Query<DeploymentStatisticsQuery, DeploymentStatistics> {

  /**
   * Includes the number of failed jobs of each deployment in the result, that is jobs that have no retries left.
   */
  DeploymentStatisticsQuery includeFailedJobs();

  /**
   * Includes the number of incidents of each deployment in the result, grouped by incident type. Cannot be
   * combined with {@link #includeIncidentsForType(String)}.
   */
  DeploymentStatisticsQuery includeIncidents();

  /**
   * Includes the number of incidents of each deployment in the result, restricted to incidents whose type equals
   * the given incident type, for example {@link org.operaton.bpm.engine.runtime.Incident#FAILED_JOB_HANDLER_TYPE}.
   * Cannot be combined with {@link #includeIncidents()}.
   */
  DeploymentStatisticsQuery includeIncidentsForType(String incidentType);
}
