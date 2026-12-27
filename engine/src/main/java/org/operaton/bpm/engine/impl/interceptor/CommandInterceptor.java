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
 * A link in the chain of command executors that every {@link Command} passes through. An interceptor wraps the
 * execution of commands with additional behavior, for example logging, metrics, retries or the setup of a
 * thread context.
 *
 * <p>An implementation does its work in {@link #execute(Command)} and must call {@code next.execute(command)}
 * to continue the chain, returning its result:</p>
 *
 * <pre>{@code
 * public class TimingInterceptor extends CommandInterceptor {
 *
 *   @Override
 *   public <T> T execute(Command<T> command) {
 *     long start = System.nanoTime();
 *     try {
 *       return next.execute(command);
 *     } finally {
 *       LOG.debug("{} took {} ns", command.getClass().getName(), System.nanoTime() - start);
 *     }
 *   }
 * }
 * }</pre>
 *
 * <h2>Registration</h2>
 *
 * <p>Custom interceptors are configured before the engine is initialized, typically in
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#preInit}, with the {@code customPre…} and
 * {@code customPost…} properties of {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl}.
 * There is one pair for each command executor, {@code …TxRequired} and {@code …TxRequiresNew}; an interceptor
 * instance holds its successor and can therefore be part of only one chain.</p>
 *
 * <p>A chain consists of the custom pre-interceptors, the default interceptors of the engine, the custom
 * post-interceptors and finally the executor that invokes the command. The last default interceptor is the
 * {@link CommandContextInterceptor}, which opens and closes the {@link CommandContext}. Consequently:</p>
 * <ul>
 *   <li>a pre-interceptor runs outside the command context. Once {@code next.execute(command)} has returned or
 *       thrown for the outermost command, the context is closed and, with the standalone configuration, the
 *       transaction has been committed or rolled back;</li>
 *   <li>a post-interceptor runs inside the command context and before the changes of the command are flushed.</li>
 * </ul>
 *
 * <p>Interceptors are invoked for every command that is passed to the command executor, including commands
 * that are executed that way from within another command. They are shared by all threads of the engine and must
 * be thread-safe.</p>
 *
 * @author Tom Baeyens
 */
public abstract class CommandInterceptor implements CommandExecutor {

  /**
   * The next executor in the chain. Set by the process engine configuration when it builds the chain.
   */
  protected CommandExecutor next;

  public CommandExecutor getNext() {
    return next;
  }

  public void setNext(CommandExecutor next) {
    this.next = next;
  }
}
