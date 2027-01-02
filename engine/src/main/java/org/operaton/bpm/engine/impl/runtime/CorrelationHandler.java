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
package org.operaton.bpm.engine.impl.runtime;

import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;
import org.operaton.bpm.engine.impl.interceptor.CommandContext;

/**
 * Strategy that selects the executions and process definitions a message is correlated to.
 *
 * <p>The engine invokes the handler once for every correlation requested through a
 * {@link org.operaton.bpm.engine.runtime.MessageCorrelationBuilder MessageCorrelationBuilder}. This includes the {@code
 * correlateMessage}
 * methods of {@link org.operaton.bpm.engine.RuntimeService RuntimeService} and the jobs of a message correlation batch.
 * The handler
 * only selects the targets. Afterwards the engine checks the authorizations of the current user for every returned
 * target, triggers the matched executions and starts a process instance for each matched process definition.</p>
 *
 * <p>The handler is registered with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCorrelationHandler(CorrelationHandler)}
 * (property {@code correlationHandler}). If none is configured, the engine uses {@link DefaultCorrelationHandler}.
 * Extend that class to change only a part of the matching.</p>
 *
 * <p>An implementation has to observe the following:</p>
 * <ul>
 *   <li>A process engine uses one handler instance in all its threads, so the handler must be thread-safe.</li>
 *   <li>All methods are called inside the correlating command and with authorization checks disabled. Queries that
 *   the handler executes therefore also return executions and process definitions the current user is not
 *   authorized for.</li>
 *   <li>The results are created with {@link CorrelationHandlerResult#matchedExecution} and
 *   {@link CorrelationHandlerResult#matchedProcessDefinition}.</li>
 *   <li>An exception thrown by the handler aborts the correlation and is passed on to the caller of the command.
 *   {@link DefaultCorrelationHandler} throws a
 *   {@link org.operaton.bpm.engine.MismatchingMessageCorrelationException MismatchingMessageCorrelationException} if
 *   {@link #correlateMessage correlateMessage} finds more than one target.</li>
 * </ul>
 *
 * <p>This interface is a supported extension point although it lives in an {@code impl} package.</p>
 *
 * @author Thorben Lindhauer
 * @author Daniel Meyer
 * @author Michael Scholz
 */
public @NullMarked interface CorrelationHandler {

  /**
   * Correlates the given message to either a waiting execution or a process
   * definition with a message start event.
   *
   * <p>Invoked for a correlation to exactly one target, for example
   * {@link org.operaton.bpm.engine.runtime.MessageCorrelationBuilder#correlate()}, unless the correlation is
   * restricted to message start events. Implementations must not return a process definition if
   * {@link CorrelationSet#isExecutionsOnly()} is {@code true}.</p>
   *
   * @param correlationSet
   *          the correlation criteria. The business key, the process instance id, the process definition id
   *          and the tenant id may each be {@code null}
   *
   * @return the matched correlation target or {@code null} if the message
   *         could not be correlated. In the latter case the engine throws a
   *         {@link org.operaton.bpm.engine.MismatchingMessageCorrelationException
   *         MismatchingMessageCorrelationException}.
   */
  @Nullable CorrelationHandlerResult correlateMessage(CommandContext commandContext, String messageName, CorrelationSet correlationSet);

  /**
   * Correlates the given message to all waiting executions and all process
   * definitions which have a message start event.
   *
   * <p>Invoked for a correlation to any number of targets, for example
   * {@link org.operaton.bpm.engine.runtime.MessageCorrelationBuilder#correlateAll()}, unless the correlation is
   * restricted to message start events. Implementations must not return process definitions if
   * {@link CorrelationSet#isExecutionsOnly()} is {@code true}.</p>
   *
   * @param correlationSet
   *          the correlation criteria. The business key, the process instance id, the process definition id
   *          and the tenant id may each be {@code null}
   *
   * @return all matched correlation targets or an empty List if the message
   *         could not be correlated. An empty list is not an error for the engine.
   */
  List<CorrelationHandlerResult> correlateMessages(CommandContext commandContext, String messageName, CorrelationSet correlationSet);

  /**
   * Correlates the given message to process definitions with a message start
   * event.
   *
   * <p>Invoked instead of the other two methods for a correlation that is restricted to message start events, see
   * {@link org.operaton.bpm.engine.runtime.MessageCorrelationBuilder#startMessageOnly()}.</p>
   *
   * @param correlationSet
   *          the correlation criteria. The business key, the process instance id, the process definition id
   *          and the tenant id may each be {@code null}
   *
   * @return the matched correlation targets or an empty list if the message
   *         could not be correlated. The engine throws a
   *         {@link org.operaton.bpm.engine.MismatchingMessageCorrelationException
   *         MismatchingMessageCorrelationException} unless the list contains
   *         exactly one target.
   */
  List<CorrelationHandlerResult> correlateStartMessages(CommandContext commandContext, String messageName, CorrelationSet correlationSet);

}
