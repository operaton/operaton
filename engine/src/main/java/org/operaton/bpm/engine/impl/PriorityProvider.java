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
package org.operaton.bpm.engine.impl;

import org.operaton.bpm.engine.impl.persistence.entity.ExecutionEntity;

/**
 * Provider that determines the priority of a new job or external task.
 *
 * <p>The engine uses two providers:</p>
 *
 * <ul>
 *   <li>The job priority provider is a {@code PriorityProvider<JobDeclaration<?, ?>>}. It is invoked whenever a
 *     job is created from a job declaration, if
 *     {@link org.operaton.bpm.engine.ProcessEngineConfiguration#isProducePrioritizedJobs()} is {@code true}. It
 *     is set with
 *     {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setJobPriorityProvider}. The default
 *     is {@link org.operaton.bpm.engine.impl.jobexecutor.DefaultJobPriorityProvider}.</li>
 *   <li>The external task priority provider is a {@code PriorityProvider<ExternalTaskActivityBehavior>}. It is
 *     invoked whenever an external task is created. It is set with
 *     {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setExternalTaskPriorityProvider}.
 *     The default is {@link org.operaton.bpm.engine.impl.externaltask.DefaultExternalTaskPriorityProvider}.</li>
 * </ul>
 *
 * <p>A custom provider is set before the engine is initialized, for example in
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#preInit}. This is a supported extension point even
 * though it lives in an {@code impl} package.</p>
 *
 * <h2>Contract for implementations</h2>
 *
 * <p>One provider instance serves all threads of a process engine and must be thread-safe. It is invoked inside
 * the command that creates the job or external task. An exception thrown by the provider fails that command.</p>
 *
 * <p>Extend {@link DefaultPriorityProvider}, or one of the two default providers, to keep the default lookup. It
 * uses the priority defined for the job definition or activity first, then the priority defined for the process
 * definition, and finally {@link DefaultPriorityProvider#DEFAULT_PRIORITY}.</p>
 *
 * @author Christopher Zell <christopher.zell@camunda.com>
 * @param <T> the type of the extra param to determine the priority
 */
public interface PriorityProvider<T> {

  /**
   * Determines the priority that the engine stores with the new job or external task.
   *
   * @param execution may be {@code null} when the job is not created in the context of a
   *   running process instance (for example a timer start event or a batch job)
   * @param param extra parameter to determine priority on. For jobs this is the declaration of the job, for
   *   external tasks the behavior of the activity that creates the external task
   * @param jobDefinitionId the job definition id if related to a job. May be {@code null} for jobs without a job
   *   definition and is always {@code null} for external tasks
   * @return the determined priority
   */
  long determinePriority(ExecutionEntity execution, T param, String jobDefinitionId);

}
