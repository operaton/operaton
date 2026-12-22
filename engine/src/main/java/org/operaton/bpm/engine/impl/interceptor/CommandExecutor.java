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




/**
 * Executes {@link Command}s. The executors of a process engine are the heads of its {@link CommandInterceptor}
 * chains, which set up the {@link CommandContext} and the transaction around each command.
 *
 * <p>A process engine configuration provides two executors:</p>
 * <ul>
 *   <li>{@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#getCommandExecutorTxRequired()},
 *       which the engine services use. A command executed while another command of the same engine is running on
 *       the current thread reuses the command context of that command and therefore takes part in its
 *       transaction.</li>
 *   <li>{@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#getCommandExecutorTxRequiresNew()},
 *       which always opens a new command context.</li>
 * </ul>
 *
 * @author Tom Baeyens
 */
public interface CommandExecutor {


  /**
   * Executes the given command and returns its result.
   *
   * @param command the command to execute
   * @param <T> the type of the result
   * @return the value returned by {@link Command#execute(CommandContext)}
   */
  <T> T execute(Command<T> command);
}
