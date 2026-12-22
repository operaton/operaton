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
package org.operaton.bpm.engine.impl.history.handler;

import java.util.List;

import org.operaton.bpm.engine.impl.history.event.HistoryEvent;

/**
 * <p>The interface for implementing an history event handler.</p>
 *
 * <p>The {@link HistoryEventHandler} is responsible for consuming the event. Many different
 * implementations of this interface can be imagined. Some implementations might persist the
 * event to a database, others might persist the event to a message queue and handle it
 * asynchronously.</p>
 *
 * <p>The default implementation of this interface is {@link DbHistoryEventHandler} which
 * persists events to a database.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>Custom handlers are added to
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#getCustomHistoryEventHandlers()} before
 * the engine is initialized, for example in
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#preInit}. The engine then creates a
 * {@link CompositeHistoryEventHandler} that calls the custom handlers and, after them, the
 * {@link DbHistoryEventHandler}. Set {@code enableDefaultDbHistoryEventHandler} to {@code false} to leave out
 * the latter, in which case history events are no longer written to the engine database.</p>
 *
 * <p>If a handler is set directly with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setHistoryEventHandler(HistoryEventHandler)},
 * it is the only handler: the custom handlers and {@code enableDefaultDbHistoryEventHandler} are ignored.</p>
 *
 * <h2>Invocation</h2>
 *
 * <p>A handler is invoked synchronously, in the thread and within the command that causes the event, before
 * the transaction is committed. The event therefore describes a change that can still be rolled back, and an
 * exception thrown by a handler fails the command. Which events a handler receives is determined by the
 * {@link org.operaton.bpm.engine.impl.history.HistoryLevel}. One handler instance serves all threads of the
 * engine and must be thread-safe.</p>
 *
 *
 * @author Daniel Meyer
 *
 */
public interface HistoryEventHandler {

  /**
   * Called by the process engine when an history event is fired.
   *
   * @param historyEvent the {@link HistoryEvent} that is about to be fired.
   */
  void handleEvent(HistoryEvent historyEvent);

  /**
   * Called by the process engine when several history events are fired at once.
   *
   * @param historyEvents the {@link HistoryEvent}s that are about to be fired; may be empty
   */
  void handleEvents(List<HistoryEvent> historyEvents);

}
