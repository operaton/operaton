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

import java.util.List;

/**
 * Builder to fetch external tasks for a worker and to lock them, obtained from
 * {@link org.operaton.bpm.engine.ExternalTaskService#fetchAndLock(int, String, boolean)} or from
 * {@link FetchAndLockBuilder#subscribe()}.
 *
 * <p>The worker subscribes to a topic by calling {@link #topic(String, long)}. The returned
 * {@link ExternalTaskQueryTopicBuilder} refines the subscription to that topic, for example with the variables to
 * fetch or with filters on the business key, the process definition or the tenant. Calling {@code topic} again
 * starts the subscription to the next topic. {@link #execute()} then fetches and locks the tasks.</p>
 *
 * <p>The following fetches at most 10 tasks of two topics for the worker {@code "invoiceWorker"}, the tasks with
 * the highest priority first. Tasks of the first topic are locked for 60 seconds, tasks of the second topic for
 * 30 seconds:</p>
 *
 * <pre>{@code
 * List<LockedExternalTask> tasks = externalTaskService.fetchAndLock(10, "invoiceWorker", true)
 *   .topic("createInvoice", 60000L)
 *     .variables("amount", "customerId")
 *     .processDefinitionKey("invoice")
 *   .topic("archiveInvoice", 30000L)
 *     .businessKey("order-4711")
 *   .execute();
 * }</pre>
 *
 * <p>A task is a candidate for fetching if it is not suspended, has retries left (see
 * {@link ExternalTask#getRetries()}) and is either not locked or its lock has expired. A candidate is fetched if
 * it matches at least one of the topic subscriptions. See
 * {@link org.operaton.bpm.engine.ExternalTaskService#fetchAndLock(int, String, boolean)} for the distribution of
 * the fetched tasks across the topics and for the required permissions.</p>
 *
 * <p>If priority is enabled, the tasks are fetched in descending order of their priority. An ordering by create
 * time defined with {@link FetchAndLockBuilder#orderByCreateTime()} is applied after the priority. Without any
 * of the two, the order in which candidates are fetched is not defined.</p>
 *
 * @author Thorben Lindhauer
 *
 */
public interface ExternalTaskQueryBuilder {

  /**
   * Subscribes to a topic: specifies that tasks of the topic should be fetched and locked for
   * a certain amount of time. Subscribing to a topic name again replaces the earlier subscription to it.
   *
   * @param topicName the name of the topic
   * @param lockDuration the duration in milliseconds for which tasks should be locked;
   *   begins at the time of fetching; must be greater than 0
   * @return a builder to further configure the fetching for this topic or to add another topic
   */
  ExternalTaskQueryTopicBuilder topic(String topicName, long lockDuration);

  /**
   * Performs the fetching. Locks candidate tasks of the given topics
   * for the specified duration: each fetched task is assigned to the worker, and its lock expires at the time of
   * fetching plus the lock duration of its topic.
   *
   * <p>A task that another worker locks concurrently is left out of the result, so that a task is never
   * returned to two workers.</p>
   *
   * @return fetched external tasks that match the topic and that can be
   *   successfully locked, at most the maximum number of tasks defined for this fetching; empty if no task
   *   matches or if no topic was specified
   * @throws org.operaton.bpm.engine.ProcessEngineException
   *   if the worker id or a topic name is {@code null}, the maximum number of tasks is negative, or a lock
   *   duration is not greater than 0
   */
  List<LockedExternalTask> execute();
}
