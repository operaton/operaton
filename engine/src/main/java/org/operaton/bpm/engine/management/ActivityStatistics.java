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

/**
 * Runtime statistics of one activity of a process definition, as returned by an {@link ActivityStatisticsQuery}.
 *
 * <p>The numbers aggregate the current runtime state of all process instances of the process definition. If
 * authorization is enabled, they only cover the process instances the user is allowed to read, see
 * {@link ActivityStatisticsQuery}.</p>
 */
public interface ActivityStatistics {

  /**
   * The activity id.
   */
  String getId();

  /**
   * The number of executions that are currently active in this activity. Every instance of a multi-instance
   * activity is counted. The number is {@code 0} if this activity is only part of the result because of its
   * failed jobs or incidents.
   */
  int getInstances();

  /**
   * The number of failed jobs of this activity, that is jobs that have no retries left. Always {@code 0} unless
   * {@link ActivityStatisticsQuery#includeFailedJobs()} was called on the query.
   */
  int getFailedJobs();

  /**
   * Returns the number of incidents of this activity, one element per incident type. The list is empty if this
   * activity has no incidents, and always empty unless {@link ActivityStatisticsQuery#includeIncidents()} or
   * {@link ActivityStatisticsQuery#includeIncidentsForType(String)} was called on the query.
   */
  List<IncidentStatistics> getIncidentStatistics();
}
