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

/**
 * Strategy that decides how many jobs the job acquisition tries to acquire per process engine and how long it
 * waits between two acquisition cycles.
 *
 * <p>The {@link SequentialJobAcquisitionRunnable} of a {@link JobExecutor} runs acquisition cycles in a loop. In
 * each cycle it</p>
 *
 * <ol>
 *   <li>calls {@link #getNumJobsToAcquire(String)} for every registered process engine and acquires that many
 *     jobs,</li>
 *   <li>calls {@link #reconfigure(JobAcquisitionContext)} with the results of the cycle,</li>
 *   <li>calls {@link #getWaitTime()} and suspends the acquisition for that time.</li>
 * </ol>
 *
 * <p>The default implementation is {@link BackoffJobAcquisitionStrategy}.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>There is no configuration property for the strategy. The runnable creates it in
 * {@link SequentialJobAcquisitionRunnable#initializeAcquisitionStrategy()} each time the acquisition starts. To
 * use a custom strategy, override that method in a subclass and let a {@link JobExecutor} subclass create that
 * runnable in {@link JobExecutor#ensureInitialization()}.</p>
 *
 * <h2>Contract for implementations</h2>
 *
 * <p>A strategy instance is used by the job acquisition thread only, so it may keep state between the calls and
 * does not have to be thread-safe. The calls happen outside of a command. Process engines are identified by
 * their name. An exception thrown from {@code getNumJobsToAcquire} is logged and no further
 * jobs are acquired in the current cycle. {@code reconfigure} and {@code getWaitTime} must not throw, because
 * an exception from them ends the job acquisition.</p>
 *
 * @author Thorben Lindhauer
 *
 */
public interface JobAcquisitionStrategy {

  /**
   * Invoked at the end of every acquisition cycle to prepare the next one.
   *
   * @param context the results of the cycle that just ended. The same instance is reset and reused for the next
   *        cycle, so implementations must not keep a reference to it or to its collections
   */
  void reconfigure(JobAcquisitionContext context);

  /**
   * Returns the time to wait before the next acquisition cycle starts. The time is counted from the start of the
   * cycle that just ended, so the duration of that cycle is subtracted. The waiting ends early when the job
   * executor is notified of a new job.
   *
   * @return the wait time in milliseconds. With {@code 0} or less, the next cycle starts immediately
   */
  long getWaitTime();

  /**
   * Returns the number of jobs to acquire in the current cycle for the given process engine. In the first cycle,
   * this method is invoked before {@link #reconfigure(JobAcquisitionContext)} was ever called.
   *
   * @param processEngine the name of the process engine
   * @return the number of jobs to acquire. With {@code 0} or less, no jobs are acquired for the engine in this
   *         cycle
   */
  int getNumJobsToAcquire(String processEngine);

}
