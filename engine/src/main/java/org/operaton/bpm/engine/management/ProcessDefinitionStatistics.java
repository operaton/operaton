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

import java.util.List;

import org.operaton.bpm.engine.repository.ProcessDefinition;

/**
 * A {@link ProcessDefinition} together with its runtime statistics, as returned by a
 * {@link ProcessDefinitionStatisticsQuery}.
 */
public interface ProcessDefinitionStatistics extends ProcessDefinition {

  /**
   * The number of all running process instances of this process definition.
   */
  int getInstances();

  /**
   * The number of all failed jobs of this process definition, that is jobs that have no retries left. Always
   * {@code 0} unless {@link ProcessDefinitionStatisticsQuery#includeFailedJobs()} was called on the query.
   */
  int getFailedJobs();

  /**
   * Returns the number of incidents of this process definition, one element per incident type. The list is empty
   * if there are no incidents, and always empty unless {@link ProcessDefinitionStatisticsQuery#includeIncidents()},
   * {@link ProcessDefinitionStatisticsQuery#includeRootIncidents()} or
   * {@link ProcessDefinitionStatisticsQuery#includeIncidentsForType(String)} was called on the query.
   */
  List<IncidentStatistics> getIncidentStatistics();
}
