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

import org.operaton.bpm.engine.impl.ProcessEngineImpl;

/**
 * Strategy for handling jobs that were acquired but cannot be
 * executed at this point (queue-size exceeded).
 *
 * <p>The engine provides two implementations. {@link NotifyAcquisitionRejectedJobsHandler} is the default. It
 * hands the jobs back to the job acquisition, which submits them again in the next acquisition cycle.
 * {@link CallerRunsRejectedJobsHandler} executes the jobs in the calling thread.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>A custom handler is set with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomRejectedJobsHandler} before
 * the engine is initialized, or directly with {@link JobExecutor#setRejectedJobsHandler}. A handler that is
 * already set on the job executor takes precedence over the one of the engine configuration. This is a
 * supported extension point even though it lives in an {@code impl} package.</p>
 *
 * <h2>Contract for implementations</h2>
 *
 * <p>The handler is invoked by the thread that submits the jobs for execution, which is the job acquisition
 * thread, outside of a command. Work done in the handler therefore delays the job acquisition. An exception
 * thrown by the handler is logged and ends the current acquisition cycle.</p>
 *
 * @author Daniel Meyer
 */
public interface RejectedJobsHandler {

  /**
   * Invoked when the job executor cannot execute a batch of acquired jobs.
   *
   * <p>The jobs are locked for the job executor. If the handler neither executes them nor hands them back to the
   * job acquisition, they are not acquired again before their lock expires.</p>
   *
   * @param jobIds the ids of the rejected jobs. They form one batch that has to be executed sequentially, for
   *        example with {@link JobExecutor#getExecuteJobsRunnable(List, ProcessEngineImpl)}
   * @param processEngine the process engine the jobs belong to
   * @param jobExecutor the job executor that rejected the jobs
   */
  void jobsRejected(List<String> jobIds, ProcessEngineImpl processEngine, JobExecutor jobExecutor);

}
