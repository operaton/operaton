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
package org.operaton.bpm.engine.impl.interceptor;

import org.jspecify.annotations.NonNull;
import org.jspecify.annotations.Nullable;

/**
 * A unit of work that the process engine executes within a {@link CommandContext}. Every operation of the engine
 * services is implemented as a command, and custom code can run its own commands to access engine internals
 * with the same transaction and session handling.
 *
 * <p>A command is executed by passing it to a {@link CommandExecutor}, usually
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#getCommandExecutorTxRequired()}:</p>
 *
 * <pre>{@code
 * int jobCount = processEngineConfiguration.getCommandExecutorTxRequired()
 *     .execute(commandContext -> commandContext.getJobManager().findJobsByExecutionId(executionId).size());
 * }</pre>
 *
 * <p>The command executor passes the command through its chain of {@link CommandInterceptor}s. When the outermost
 * command returns normally, the changes made through the command context are flushed to the database and the
 * transaction is committed; when it throws, the transaction is rolled back and the exception is rethrown to the
 * caller of the command executor. If the transaction is managed outside the engine (JTA or Spring), the engine
 * does not commit it and only marks it for rollback.</p>
 *
 * <p>The entities and managers obtained from the command context are only valid while the command executes.
 * A command should return plain values or data that it has fully loaded.</p>
 *
 * @param <T> the type of the result
 * @author Tom Baeyens
 */
public interface Command<T> {

  /**
   * Performs the work of this command.
   *
   * @param commandContext the context of the current command execution, which gives access to the entity managers
   *        and to the process engine configuration
   * @return the result that the command executor returns to its caller
   */
  @Nullable T execute(@NonNull CommandContext commandContext);

}
