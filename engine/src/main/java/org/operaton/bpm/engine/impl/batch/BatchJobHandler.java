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
package org.operaton.bpm.engine.impl.batch;

import org.operaton.bpm.engine.impl.jobexecutor.JobDeclaration;
import org.operaton.bpm.engine.impl.jobexecutor.JobHandler;
import org.operaton.bpm.engine.impl.persistence.entity.MessageEntity;

/**
 * A job handler that defines one type of batch. It creates, executes and deletes the execution jobs of a batch,
 * based on a configuration of type {@code T}.
 *
 * <p>The {@linkplain #getType() type} of the handler is also the type of the batches it serves
 * ({@link org.operaton.bpm.engine.batch.Batch#getType()}). This is a supported extension point even though it
 * lives in an {@code impl} package.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>Custom handlers are set with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomBatchJobHandlers(java.util.List)}
 * before the engine is initialized, for example in
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#preInit}:</p>
 *
 * <pre>{@code
 * public void preInit(ProcessEngineConfigurationImpl configuration) {
 *   configuration.setCustomBatchJobHandlers(List.of(new ArchiveInvoicesBatchJobHandler()));
 * }
 * }</pre>
 *
 * <p>A custom handler replaces a built-in handler of the same type. The engine also registers every batch job
 * handler as a {@link JobHandler}. Registering a batch job handler only with {@code setCustomJobHandlers} is not
 * sufficient, because a batch looks up its handler among the batch job handlers.</p>
 *
 * <h2>Lifecycle</h2>
 *
 * <ol>
 *   <li>When a batch of this type is created with a
 *     {@link org.operaton.bpm.engine.impl.batch.builder.BatchBuilder}, the engine calls
 *     {@link #calculateInvocationsPerBatchJob(String, Object)} and {@link #writeConfiguration(Object)} and stores
 *     both results with the batch. It creates a job definition from {@link #getJobDeclaration()} and a seed job.</li>
 *   <li>The seed job calls {@link #createJobs(BatchEntity)}. As long as the method returns {@code false}, the
 *     engine creates another seed job. When it returns {@code true}, the engine creates a monitor job, which
 *     deletes the batch once no execution job is left.</li>
 *   <li>Each execution job calls {@link #execute}, with a {@link BatchJobConfiguration} that references the
 *     byte array holding the serialized configuration of that job.</li>
 *   <li>When the batch is deleted with
 *     {@link org.operaton.bpm.engine.ManagementService#deleteBatch(String, boolean)}, the engine calls
 *     {@link #deleteJobs(BatchEntity)}.</li>
 * </ol>
 *
 * <h2>Contract for implementations</h2>
 *
 * <p>One handler instance serves all batches of its type on all threads and must be thread-safe. The engine
 * invokes the methods declared here inside a command, so the current
 * {@link org.operaton.bpm.engine.impl.interceptor.CommandContext} is available. An exception thrown from
 * {@code createJobs} or {@code execute} fails the seed job or the execution job like any other failing job.</p>
 *
 * <p>Extend {@link AbstractBatchJobHandler} instead of implementing this interface directly. It serializes the
 * configuration as JSON, splits the ids of a {@link BatchConfiguration} into execution jobs, deletes the jobs
 * and reads the invocations per batch job from the engine configuration. A subclass provides the type, the job
 * declaration (usually a {@link BatchJobDeclaration} for the type), the JSON converter and the work to do for the
 * ids of one job.</p>
 *
 * @param <T> the type of the batch configuration
 * @see AbstractBatchJobHandler
 */
public interface BatchJobHandler<T> extends JobHandler<BatchJobConfiguration> {

  /**
   * Converts the configuration of the batch to a byte array. The engine stores the result with the batch when the
   * batch is created. {@link #readConfiguration(byte[])} must be able to read it.
   *
   * @param configuration the configuration object
   * @return the serialized configuration
   */
  byte[] writeConfiguration(T configuration);

  /**
   * Reads a configuration that was serialized with {@link #writeConfiguration(Object)}.
   *
   * @param serializedConfiguration the serialized configuration
   * @return the deserialized configuration object
   */
  T readConfiguration(byte[] serializedConfiguration);

  /**
   * Returns the declaration of the execution jobs of the batch. The engine creates the job definition of the
   * execution jobs from it when a batch is created.
   *
   * @return the batch job declaration
   */
  JobDeclaration<?, MessageEntity> getJobDeclaration();

  /**
   * Creates execution jobs for a batch. Invoked by the seed job of the batch.
   *
   * <p>An implementation may create only a part of the jobs per invocation, to keep the transaction of the seed
   * job small. It then has to record its progress in the batch, for example in
   * {@link BatchEntity#setConfigurationBytes(byte[])}, because the next invocation happens in a new seed job.</p>
   *
   * @param batch the batch to create jobs for
   * @return {@code true} if no more jobs have to be created for this batch, {@code false} if the engine must
   *         create another seed job that invokes this method again
   */
  boolean createJobs(BatchEntity batch);

  /**
   * Deletes all execution jobs of a batch. Invoked when the batch is deleted with
   * {@link org.operaton.bpm.engine.ManagementService#deleteBatch(String, boolean)}. Not invoked when the monitor
   * job removes a completed batch, because then no execution job is left.
   *
   * @param batch the batch to delete jobs for
   */
  void deleteJobs(BatchEntity batch);

  /**
   * Determines the number of invocations per batch job. This can be defined by
   * the related batch job handler specifically or otherwise taken from the
   * engine configuration. Invoked once when a batch is created. The result is stored with the batch
   * ({@link BatchEntity#getInvocationsPerBatchJob()}).
   *
   * @param batchType
   *          the batch's type to help determine any engine configuration
   *          related to it
   * @param configuration
   *          the configuration object
   * @return the number of invocations per batch job
   */
  int calculateInvocationsPerBatchJob(String batchType, T configuration);
}
