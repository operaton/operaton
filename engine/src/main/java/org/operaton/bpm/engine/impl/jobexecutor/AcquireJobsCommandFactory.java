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

import org.operaton.bpm.engine.impl.interceptor.Command;

/**
 * Factory for the command with which a {@link JobExecutor} acquires jobs.
 *
 * <p>In each acquisition cycle, the job acquisition thread asks the factory for one command per registered
 * process engine for which jobs are to be acquired. It executes the command with the command executor of that
 * engine. The default implementation is {@link DefaultAcquireJobsCommandFactory}, which creates an
 * {@link org.operaton.bpm.engine.impl.cmd.AcquireJobsCmd}.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>A custom factory is set with {@link JobExecutor#setAcquireJobsCmdFactory} before the job executor is
 * started. The job executor discards the factory when it shuts down, so the factory has to be set again before
 * a restart. This is a supported extension point even though it lives in an {@code impl} package.</p>
 *
 * <h2>Contract for implementations</h2>
 *
 * <p>The factory is invoked by the job acquisition thread only, outside of a command. A job executor can serve
 * several process engines, and the factory is not told for which engine the command is created.</p>
 *
 * @author Thorben Lindhauer
 *
 */
public interface AcquireJobsCommandFactory {

  /**
   * Creates the command for one acquisition attempt.
   *
   * <p>The command has to lock the jobs it acquires for the job executor, as {@link org.operaton.bpm.engine.impl.cmd.AcquireJobsCmd AcquireJobsCmd} does with
   * {@link JobExecutor#getLockOwner()} and {@link JobExecutor#getLockTimeInMillis()}. The job executor executes
   * each batch of job ids of the returned {@link AcquiredJobs} sequentially in one thread.</p>
   *
   * @param numJobsToAcquire the maximum number of jobs to acquire, greater than {@code 0}
   * @return the command, never {@code null}
   */
  Command<AcquiredJobs> getCommand(int numJobsToAcquire);
}
