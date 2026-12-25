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

import org.operaton.bpm.engine.impl.interceptor.CommandContext;
import org.operaton.bpm.engine.impl.persistence.entity.ExecutionEntity;
import org.operaton.bpm.engine.impl.persistence.entity.JobEntity;


/**
 * Executes the jobs of one type. A job stores the {@linkplain #getType() type} of its handler and a
 * {@linkplain JobHandlerConfiguration configuration} in string form; when the job is executed, the engine looks up
 * the handler registered for the type and lets it recreate the configuration and do the work.
 *
 * <h2>Registration</h2>
 *
 * <p>Custom handlers are set with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomJobHandlers(java.util.List)}
 * before the engine is initialized, for example in
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#preInit}. A custom handler replaces a built-in
 * handler of the same type. One handler instance serves all jobs of its type on all threads and must be
 * thread-safe.</p>
 *
 * <h2>Creating jobs</h2>
 *
 * <p>A job for a custom handler is created inside a {@link org.operaton.bpm.engine.impl.interceptor.Command}:</p>
 *
 * <pre>{@code
 * MessageEntity job = new MessageEntity();
 * job.setJobHandlerType(NotificationJobHandler.TYPE);
 * job.setJobHandlerConfiguration(new NotificationConfiguration(recipient));
 * commandContext.getJobManager().send(job);
 * }</pre>
 *
 * @param <T> the type of the configuration of the jobs
 * @author Tom Baeyens
 */
public interface JobHandler<T extends JobHandlerConfiguration> {

  /**
   * Returns the identifier under which this handler is registered and which is stored with every job it handles.
   * It must be the same on every node of a cluster and must not change while jobs of this type exist.
   *
   * @return the job handler type
   */
  String getType();

  /**
   * Executes a job. The method runs within the command and transaction that execute the job.
   *
   * <p>When the method returns normally, the engine deletes the job. When it throws, the transaction is rolled
   * back, and a separate command afterwards records the failure and updates the retries of the job.</p>
   *
   * @param configuration the configuration of the job, recreated by {@link #newConfiguration(String)}
   * @param execution the execution the job belongs to, or {@code null} if the job is not bound to an execution
   * @param commandContext the context of the command that executes the job
   * @param tenantId the id of the tenant the job belongs to, or {@code null} if it belongs to no tenant
   */
  void execute(T configuration, ExecutionEntity execution, CommandContext commandContext, String tenantId);

  /**
   * Recreates the configuration of a job from the string stored with the job. It is the inverse of
   * {@link JobHandlerConfiguration#toCanonicalString()}.
   *
   * @param canonicalString the stored configuration, or {@code null} if the job was created without one
   * @return the configuration that is passed to {@link #execute} and {@link #onDelete}
   */
  T newConfiguration(String canonicalString);

  /**
   * Clean up before job is deleted. Like removing of auxiliary entities specific for this job handler.
   *
   * <p>This is also invoked when the job is deleted after it was executed successfully.</p>
   *
   * @param configuration the job handler configuration
   * @param jobEntity the job entity to be deleted
   */
  default void onDelete(T configuration, JobEntity jobEntity) {}

}
