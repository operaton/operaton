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
package org.operaton.bpm.engine.externaltask;

/**
 * Builder to configure the parameters of a fetch and lock operation that are common to all topics, obtained from
 * {@link org.operaton.bpm.engine.ExternalTaskService#fetchAndLock()}.
 *
 * <p>Compared to {@link org.operaton.bpm.engine.ExternalTaskService#fetchAndLock(int, String, boolean)}, this
 * builder additionally allows to order the tasks by their create time. {@link #subscribe()} ends the
 * configuration and returns the builder on which the topics are specified and the operation is executed, see
 * {@link ExternalTaskQueryBuilder}.</p>
 *
 * <p>The following fetches at most 10 tasks of one topic for the worker {@code "invoiceWorker"} and locks them
 * for 60 seconds. Tasks with a higher priority are fetched first, among tasks of the same priority the oldest
 * ones:</p>
 *
 * <pre>{@code
 * List<LockedExternalTask> tasks = externalTaskService.fetchAndLock()
 *   .workerId("invoiceWorker")
 *   .maxTasks(10)
 *   .usePriority(true)
 *   .orderByCreateTime().asc()
 *   .subscribe()
 *   .topic("createInvoice", 60000L)
 *   .execute();
 * }</pre>
 */
public interface FetchAndLockBuilder {

  /**
   * Configures the worker id that will be used during the fetch and lock operation. A worker id is required:
   * without one, executing the operation fails.
   *
   * @param workerId the id of the worker to lock the tasks for
   */
  FetchAndLockBuilder workerId(String workerId);

  /**
   * Configures the maximum number of tasks that the fetch and lock operation returns across all topics.
   *
   * @param maxTasks the maximum number of tasks to fetch; not negative
   */
  FetchAndLockBuilder maxTasks(int maxTasks);

  /**
   * Configures fetching to consider (or not) priority during the fetch and lock operation. Priority is not
   * considered by default.
   *
   * @param usePriority if {@code true}, tasks will be fetched in descending order of their priority; this
   *   order takes precedence over the order by create time
   */
  FetchAndLockBuilder usePriority(boolean usePriority);

  /**
   * Configures the fetching during the fetch and lock operation to include ordering by create time of the
   * external tasks. This method must be followed by {@link #asc()} or {@link #desc()} to define an ascending
   * or descending order respectively.
   */
  FetchAndLockBuilder orderByCreateTime();

  /**
   * Configures the order to be ascending.
   *
   * @throws org.operaton.bpm.engine.exception.NotValidException
   *   if {@link #orderByCreateTime()} was not called before, or if a direction is already defined for it
   */
  FetchAndLockBuilder asc();

  /**
   * Configures the order to be descending.
   *
   * @throws org.operaton.bpm.engine.exception.NotValidException
   *   if {@link #orderByCreateTime()} was not called before, or if a direction is already defined for it
   */
  FetchAndLockBuilder desc();

  /**
   * Returns the {@link ExternalTaskQueryTopicBuilder} to handle all the configuration that applies per topic.
   * Call {@link ExternalTaskQueryBuilder#topic(String, long)} on it first. The other methods of the returned
   * builder refine a topic and are only valid after a topic is specified.
   *
   * @throws org.operaton.bpm.engine.exception.NotValidException
   *   if {@link #orderByCreateTime()} was not followed by {@link #asc()} or {@link #desc()}
   */
  ExternalTaskQueryTopicBuilder subscribe();
}
