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
 * Allows programmatic querying of {@link JobDefinition}s. A query is created with
 * {@link org.operaton.bpm.engine.ManagementService#createJobDefinitionQuery()}.
 *
 * <p>The filter criteria are combined with AND. The following returns the suspended job definitions of a
 * process definition:</p>
 *
 * <pre>{@code
 * List<JobDefinition> jobDefinitions = managementService.createJobDefinitionQuery()
 *   .processDefinitionKey("invoice")
 *   .suspended()
 *   .list();
 * }</pre>
 *
 * <p>If authorization is enabled, the result only contains the job definitions for which the user has
 * {@link org.operaton.bpm.engine.authorization.Permissions#READ READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#PROCESS_DEFINITION PROCESS_DEFINITION}.</p>
 *
 * @author roman.smirnov
 */
public interface JobDefinitionQuery extends Query<JobDefinitionQuery, JobDefinition> {

  /** Only select job definitions with the given id. */
  JobDefinitionQuery jobDefinitionId(String jobDefinitionId);

  /** Only select job definitions which exist for one of the listed activity ids. */
  JobDefinitionQuery activityIdIn(String... activityIds);

  /** Only select job definitions which exist for the given process definition id. */
  JobDefinitionQuery processDefinitionId(String processDefinitionId);

  /** Only select job definitions which exist for the given process definition key. */
  JobDefinitionQuery processDefinitionKey(String processDefinitionKey);

  /** Only select job definitions which have the given job type. */
  JobDefinitionQuery jobType(String jobType);

  /** Only select job definitions whose job configuration equals the given configuration. */
  JobDefinitionQuery jobConfiguration(String jobConfiguration);

  /** Only selects job definitions which are active. */
  JobDefinitionQuery active();

  /** Only selects job definitions which are suspended. */
  JobDefinitionQuery suspended();

  /**
   * Only selects job definitions which have an overriding job priority defined, see
   * {@link JobDefinition#getOverridingJobPriority()}.
   */
  JobDefinitionQuery withOverridingJobPriority();

  /** Only select job definitions that belong to one of the given tenant ids. */
  JobDefinitionQuery tenantIdIn(String... tenantIds);

  /** Only select job definitions which have no tenant id. */
  JobDefinitionQuery withoutTenantId();

  /**
   * Select job definitions which have no tenant id. Can be used in combination
   * with {@link #tenantIdIn(String...)}.
   */
  JobDefinitionQuery includeJobDefinitionsWithoutTenantId();

  /** Order by id (needs to be followed by {@link #asc()} or {@link #desc()}). */
  JobDefinitionQuery orderByJobDefinitionId();

  /** Order by activity id (needs to be followed by {@link #asc()} or {@link #desc()}). */
  JobDefinitionQuery orderByActivityId();

  /** Order by process definition id (needs to be followed by {@link #asc()} or {@link #desc()}). */
  JobDefinitionQuery orderByProcessDefinitionId();

  /** Order by process definition key (needs to be followed by {@link #asc()} or {@link #desc()}). */
  JobDefinitionQuery orderByProcessDefinitionKey();

  /** Order by job type (needs to be followed by {@link #asc()} or {@link #desc()}). */
  JobDefinitionQuery orderByJobType();

  /** Order by job configuration (needs to be followed by {@link #asc()} or {@link #desc()}). */
  JobDefinitionQuery orderByJobConfiguration();

  /**
   * Order by tenant id (needs to be followed by {@link #asc()} or {@link #desc()}).
   * Note that the ordering of job definitions without tenant id is database-specific.
   */
  JobDefinitionQuery orderByTenantId();

}
