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
package org.operaton.bpm.engine.impl.jobexecutor;

import java.util.List;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.ProcessEngineImpl;

import static java.util.Objects.requireNonNull;

/**
 * @author Daniel Meyer
 *
 */
public @NullMarked class ThreadPoolJobExecutor extends JobExecutor {

  protected @Nullable ThreadPoolExecutor threadPoolExecutor;

  @Override
  protected void startExecutingJobs() {
    startJobAcquisitionThread();
  }

  @Override
  protected void stopExecutingJobs() {
    stopJobAcquisitionThread();
  }

  @Override
  public void executeJobs(List<String> jobIds, ProcessEngineImpl processEngine) {
    requireNonNull(threadPoolExecutor);
    try {
      threadPoolExecutor.execute(getExecuteJobsRunnable(jobIds, processEngine));

    } catch (RejectedExecutionException e) {

      logRejectedExecution(processEngine, jobIds.size());
      requireNonNull(rejectedJobsHandler).jobsRejected(jobIds, processEngine, this);

    } finally {
      int totalQueueCapacity = calculateTotalQueueCapacity(threadPoolExecutor.getQueue().size(),
          threadPoolExecutor.getQueue().remainingCapacity());

      logJobExecutionInfo(processEngine, threadPoolExecutor.getQueue().size(), totalQueueCapacity,
          threadPoolExecutor.getMaximumPoolSize(), threadPoolExecutor.getPoolSize());
    }
  }

  // getters / setters

  public @Nullable ThreadPoolExecutor getThreadPoolExecutor() {
    return threadPoolExecutor;
  }

  public void setThreadPoolExecutor(@Nullable ThreadPoolExecutor threadPoolExecutor) {
    this.threadPoolExecutor = threadPoolExecutor;
  }

}
