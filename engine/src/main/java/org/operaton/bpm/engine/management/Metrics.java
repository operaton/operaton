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

/**
 * Names of the metrics the process engine collects, to be used with {@link MetricsQuery#name(String)}.
 *
 * <p>A metric counts how often something happened in the engine. The engine counts in memory and writes the
 * counts to the database periodically, together with the id of the reporting engine (the reporter).
 * {@link org.operaton.bpm.engine.ManagementService#reportDbMetricsNow()} writes them immediately. Metrics are
 * only collected if the engine configuration property {@code metricsEnabled} is {@code true}.</p>
 *
 * <p>Some metrics have two names. {@link #FLOW_NODE_INSTANCES}, {@link #PROCESS_INSTANCES},
 * {@link #DECISION_INSTANCES} and {@link #TASK_USERS} are alternative names of
 * {@link #ACTIVTY_INSTANCE_START}, {@link #ROOT_PROCESS_INSTANCE_START}, {@link #EXECUTED_DECISION_INSTANCES}
 * and {@link #UNIQUE_TASK_WORKERS}. A {@link MetricsQuery} accepts both names, and
 * {@link MetricIntervalValue#getName()} returns the alternative name.</p>
 *
 * @author Daniel Meyer
 *
 */
public final class Metrics {

  /**
   * Number of started activity instances. Counted when an activity instance of a BPMN process starts, when a
   * task, stage or milestone of a CMMN case starts or occurs, and when a new task is created with
   * {@link org.operaton.bpm.engine.TaskService#saveTask(org.operaton.bpm.engine.task.Task)}.
   */
  public static final String ACTIVTY_INSTANCE_START = "activity-instance-start";
  /**
   * Number of ended activity instances of BPMN processes.
   */
  public static final String ACTIVTY_INSTANCE_END = "activity-instance-end";
  /**
   * Alternative name of {@link #ACTIVTY_INSTANCE_START}.
   */
  public static final String FLOW_NODE_INSTANCES = "flow-node-instances";

  /**
   * Number of times job acquisition is performed
   */
  public static final String JOB_ACQUISITION_ATTEMPT = "job-acquisition-attempt";

  /**
   * Number of jobs successfully acquired (i.e. selected + locked)
   */
  public static final String JOB_ACQUIRED_SUCCESS = "job-acquired-success";
  /**
   * Number of jobs attempted to acquire but with failure (i.e. selected + lock failed)
   */
  public static final String JOB_ACQUIRED_FAILURE = "job-acquired-failure";

  /**
   * Number of jobs that were submitted for execution but were rejected due to
   * resource shortage. In the default job executor, this is the case when
   * the execution queue is full.
   */
  public static final String JOB_EXECUTION_REJECTED = "job-execution-rejected";

  /**
   * Number of successful job executions.
   */
  public static final String JOB_SUCCESSFUL = "job-successful";
  /**
   * Number of failed job executions. A job that is retried is counted for every failed attempt.
   */
  public static final String JOB_FAILED = "job-failed";

  /**
   * Number of jobs that are immediately locked and executed because they are exclusive
   * and created in the context of job execution
   */
  public static final String JOB_LOCKED_EXCLUSIVE = "job-locked-exclusive";

  /**
   * Number of started root process instances, that is process instances that are not called by another
   * process instance.
   */
  public static final String ROOT_PROCESS_INSTANCE_START = "root-process-instance-start";
  /**
   * Alternative name of {@link #ROOT_PROCESS_INSTANCE_START}.
   */
  public static final String PROCESS_INSTANCES = "process-instances";

  /**
   * Number of executed decision elements in the DMN engine.
   */
  public static final String EXECUTED_DECISION_ELEMENTS = "executed-decision-elements";
  /**
   * Number of executed decision instances in the DMN engine.
   */
  public static final String EXECUTED_DECISION_INSTANCES = "executed-decision-instances";
  /**
   * Alternative name of {@link #EXECUTED_DECISION_INSTANCES}.
   */
  public static final String DECISION_INSTANCES = "decision-instances";

  /**
   * Number of historic process instances removed by history cleanup. The history cleanup metrics are only
   * reported if the engine configuration property {@code historyCleanupMetricsEnabled} is {@code true}.
   */
  public static final String HISTORY_CLEANUP_REMOVED_PROCESS_INSTANCES = "history-cleanup-removed-process-instances";
  /**
   * Number of historic case instances removed by history cleanup.
   */
  public static final String HISTORY_CLEANUP_REMOVED_CASE_INSTANCES = "history-cleanup-removed-case-instances";
  /**
   * Number of historic decision instances removed by history cleanup.
   */
  public static final String HISTORY_CLEANUP_REMOVED_DECISION_INSTANCES = "history-cleanup-removed-decision-instances";
  /**
   * Number of historic batches removed by history cleanup.
   */
  public static final String HISTORY_CLEANUP_REMOVED_BATCH_OPERATIONS = "history-cleanup-removed-batch-operations";
  /**
   * Number of task metrics (see {@link #UNIQUE_TASK_WORKERS}) removed by history cleanup.
   */
  public static final String HISTORY_CLEANUP_REMOVED_TASK_METRICS = "history-cleanup-removed-task-metrics";

  /**
   * Number of unique task workers, that is distinct users that were assigned to a task. The engine records
   * every assignment of a task to a user if the engine configuration property {@code taskMetricsEnabled} is
   * {@code true}. These records are stored separately from the other metrics and are not returned by a
   * {@link MetricsQuery}; use
   * {@link org.operaton.bpm.engine.ManagementService#getUniqueTaskWorkerCount(java.util.Date, java.util.Date)}
   * instead.
   */
  public static final String UNIQUE_TASK_WORKERS = "unique-task-workers";
  /**
   * Alternative name of {@link #UNIQUE_TASK_WORKERS}.
   */
  public static final String TASK_USERS = "task-users";

  private Metrics() {
  }
}
