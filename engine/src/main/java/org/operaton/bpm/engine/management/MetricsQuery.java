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

import java.util.Date;
import java.util.List;

/**
 * A query for the metrics the process engine has collected, created with
 * {@link org.operaton.bpm.engine.ManagementService#createMetricsQuery()}.
 *
 * <p>The filter criteria are combined with AND. Unlike other queries, a metrics query does not return the
 * single stored entries, but aggregates their values: {@link #sum()} returns one total, and {@link #interval()}
 * and {@link #interval(long)} return one {@link MetricIntervalValue} per metric, reporter and time interval.
 * See {@link Metrics} for the available metrics.</p>
 *
 * <p>The following returns the number of root process instances started since the given date:</p>
 *
 * <pre>{@code
 * long startedInstances = managementService.createMetricsQuery()
 *   .name(Metrics.ROOT_PROCESS_INSTANCE_START)
 *   .startDate(startOfMonth)
 *   .sum();
 * }</pre>
 *
 * @author Daniel Meyer
 */
public interface MetricsQuery {

  /**
   * Only selects the metric with the given name. If no name is set, {@link #sum()} adds up the values of all
   * metrics.
   *
   * @param name the name of the metric, one of the constants in {@link Metrics}
   */
  MetricsQuery name(String name);

  /**
   * Restrict to data collected by the reporter with the given identifier
   */
  MetricsQuery reporter(String reporter);

  /**
   * Restrict to data collected after the given date (inclusive)
   */
  MetricsQuery startDate(Date startTime);

  /**
   * Restrict to data collected before the given date (exclusive)
   */
  MetricsQuery endDate(Date endTime);


  /**
   * Sets the offset of the results returned by {@link #interval()} and {@link #interval(long)}. Has no effect on
   * {@link #sum()}.
   *
   * @param offset indicates after which row the result begins; the default is 0
   */
  MetricsQuery offset(int offset);

  /**
   * Sets the limit row count of the results returned by {@link #interval()} and {@link #interval(long)}. Has no
   * effect on {@link #sum()}.
   * Can't be set larger than 200, since it is the maximum row count which should be returned.
   *
   * @param maxResults the new row limit of the result; the default is 200
   * @throws org.operaton.bpm.engine.ProcessEngineException if the given limit is larger than 200.
   */
  MetricsQuery limit(int maxResults);

  /**
   * Aggregates the values of all reporters, so that {@link #interval()} and {@link #interval(long)} return one
   * value per metric and time interval. {@link MetricIntervalValue#getReporter()} is then {@code null}.
   */
  MetricsQuery aggregateByReporter();

  /**
   * Returns the metrics summed up and aggregated on a time interval.
   * Default interval is 900 (15 minutes). The list size has a maximum of 200
   * the maximum can be decreased with the {@link #limit(int)} method. Paging
   * is enabled with the help of the {@link #offset(int) offset}.
   *
   * @return the aggregated metrics, ordered by time interval with the most recent interval first; empty if no
   *         metrics match
   */
  List<MetricIntervalValue> interval();



  /**
   * Returns the metrics summed up and aggregated on a time interval.
   * The size of the interval is given via parameter.
   * The time unit is seconds! The list size has a maximum of 200
   * the maximum can be decreased with the {@link #limit(int)} method. Paging
   * is enabled with the help of the {@link #offset(int) offset}.
   *
   * @param interval The time interval on which the metrics should be aggregated.
   *                  The time unit is seconds.
   * @return the aggregated metrics, ordered by time interval with the most recent interval first; empty if no
   *         metrics match
   */
  List<MetricIntervalValue> interval(long interval);

  /**
   * Returns the sum of the values of all metrics that match this query, or 0 if none match. If a
   * {@link #name(String) name} is set and the {@link #endDate(Date) end date} is not set or not older than the
   * last reporting interval, the sum also contains the count that this engine has collected in memory and not
   * yet written to the database.
   */
  long sum();

}
