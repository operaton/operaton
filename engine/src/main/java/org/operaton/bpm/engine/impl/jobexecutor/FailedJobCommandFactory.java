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
 * Factory for the command that handles a failed job execution. The command decides what happens to the job, for
 * example how its retries and due date change.
 *
 * <p>When the execution of a job fails, the transaction of the job is rolled back. The engine then starts a new
 * command, notifies the historic job log about the failure and executes the command returned by this factory.
 * This applies to jobs executed by the job executor and to jobs executed with
 * {@link org.operaton.bpm.engine.ManagementService#executeJob(String)}. The factory is not invoked if another
 * job acquisition has locked the job again in the meantime.</p>
 *
 * <p>The default implementation is {@link DefaultFailedJobCommandFactory}. Its
 * {@link org.operaton.bpm.engine.impl.cmd.DefaultJobRetryCmd} unlocks the job, stores the exception message and
 * stack trace with the job and decrements the retries, taking a retry time cycle configured for the activity
 * into account.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>A custom factory is set with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setFailedJobCommandFactory} before the
 * engine is initialized. This is a supported extension point even though it lives in an {@code impl}
 * package.</p>
 *
 * <pre>{@code
 * configuration.setFailedJobCommandFactory(
 *     (jobId, exception) -> new AlertingJobRetryCmd(jobId, exception));
 * }</pre>
 *
 * <p>Here {@code AlertingJobRetryCmd} is a custom subclass of {@link org.operaton.bpm.engine.impl.cmd.DefaultJobRetryCmd DefaultJobRetryCmd}.</p>
 *
 * <h2>Contract for implementations</h2>
 *
 * <p>One factory instance serves all failed jobs of a process engine on all threads and must be thread-safe.
 * The returned command replaces the default failure handling completely. The engine does not unlock the job or
 * change its retries itself. A custom command therefore usually extends
 * {@link org.operaton.bpm.engine.impl.cmd.JobRetryCmd}, which offers the single steps of the default handling.</p>
 *
 * <p>The engine repeats a failure handling that fails with an
 * {@link org.operaton.bpm.engine.OptimisticLockingException}. The number of attempts is limited by
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#getFailedJobListenerMaxRetries()}.
 * The factory is asked for a new command on each attempt.</p>
 */
public interface FailedJobCommandFactory {

  /**
   * Creates the command that handles the failure of the given job. Invoked inside a command, after the transaction
   * of the failed job execution was rolled back.
   *
   * <p>The engine executes the returned command inside its own failure handling command. It does not execute the
   * returned command if the job no longer exists.</p>
   *
   * @param jobId the id of the job that failed
   * @param exception the exception that made the job execution fail
   * @return the command to execute. Its result is ignored
   */
	Command<Object> getCommand(String jobId, Throwable exception);

}
