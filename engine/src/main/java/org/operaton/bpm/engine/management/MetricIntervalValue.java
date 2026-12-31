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

/**
 * The value of one metric, summed up over one time interval, as returned by {@link MetricsQuery#interval()}
 * and {@link MetricsQuery#interval(long)}. It consists of the name of the metric, the reporter (the engine
 * that collected the metric), the timestamp of the interval and the value.
 *
 * @author Christopher Zell <christopher.zell@camunda.com>
 */
public interface MetricIntervalValue {

  /**
   * Returns the name of the metric, one of the constants in {@link Metrics}.
   */
  String getName();

  /**
   * Returns
   *        the reporter name of the metric, identifies the node which generates this metric.
   *        {@code null} when the metrics are aggregated by reporter, see {@link MetricsQuery#aggregateByReporter()}.
   */
  String getReporter();

  /**
   * Returns the start of the time interval over which the metric is summed up.
   */
  Date getTimestamp();

  /**
   * Returns the value of the metric, summed up over the time interval.
   */
  long getValue();
}
