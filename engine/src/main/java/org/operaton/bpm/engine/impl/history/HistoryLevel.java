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
package org.operaton.bpm.engine.impl.history;

import org.operaton.bpm.engine.ProcessEngineConfiguration;
import org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.operaton.bpm.engine.impl.history.event.HistoryEventType;
import org.operaton.bpm.engine.impl.persistence.entity.ExecutionEntity;
import org.operaton.bpm.engine.impl.persistence.entity.TaskEntity;
import org.operaton.bpm.engine.impl.persistence.entity.VariableInstanceEntity;

/**
 * The history level controls what kind of data is logged to the history database.
 * More formally, it controls which history events are produced by the
 * {@link org.operaton.bpm.engine.impl.history.producer.HistoryEventProducer}.
 *
 * <p>
 * <strong>Built-in history levels:</strong> The process engine provides a set of built-in history levels
 * as default configuration. The built-in history levels are:
 * </p>
 * <ul>
 *   <li>{@link #HISTORY_LEVEL_NONE}</li>
 *   <li>{@link #HISTORY_LEVEL_ACTIVITY}</li>
 *   <li>{@link #HISTORY_LEVEL_AUDIT}</li>
 *   <li>{@link #HISTORY_LEVEL_FULL}</li>
 * </ul>
 * <p>
 * This class provides singleton instances of these history levels as constants.
 * </p>
 *
 * <p>
 * <strong>Custom history levels:</strong>In order to implement a custom history level,
 * the following steps are necessary:
 * </p>
 * <ul>
 *   <li>Provide a custom implementation of this interface. Note: Make sure you choose unique values for
 *   {@link #getName()} and {@link #getId()}</li>
 *   <li>Add an instance of the custom implementation through
 *   {@link ProcessEngineConfigurationImpl#setCustomHistoryLevels(java.util.List)}</li>
 *   <li>use the name of your history level (as returned by {@link #getName()} as value for
 *   {@link ProcessEngineConfiguration#setHistory(String)}</li>
 * </ul>
 *
 * @author Daniel Meyer
 */
public interface HistoryLevel {

  /** Produces no history events. */
  HistoryLevel HISTORY_LEVEL_NONE = new HistoryLevelNone();
  /** Produces the events of {@link HistoryLevelActivity}. */
  HistoryLevel HISTORY_LEVEL_ACTIVITY = new HistoryLevelActivity();
  /** Produces the events of {@link #HISTORY_LEVEL_ACTIVITY} and those added by {@link HistoryLevelAudit}. */
  HistoryLevel HISTORY_LEVEL_AUDIT = new HistoryLevelAudit();
  /** Produces all history events. */
  HistoryLevel HISTORY_LEVEL_FULL = new HistoryLevelFull();

  /** An unique id identifying the history level.
   * The id is used internally to uniquely identify the history level and also stored in the database.
   *
   * <p>The built-in history levels use the ids 0 to 3. The id of the configured history level is written to
   * the database when an engine first starts on it. On every later start it is compared with the configured
   * level, and the engine fails to start if the ids differ or if no history level with the stored id is
   * registered. The id of a custom history level must therefore remain stable.</p>
   */
  int getId();

  /** An unique name identifying the history level.
   * The name of the history level can be used when configuring the process engine.
   * @see ProcessEngineConfiguration#setHistory(String)
   */
  String getName();

  /**
   * Returns true if a given history event should be produced.
   * @param eventType the type of the history event which is about to be produced
   * @param entity the runtime structure used to produce the history event. Examples {@link ExecutionEntity},
   * {@link TaskEntity}, {@link VariableInstanceEntity}, ... If a 'null' value is provided, the implementation
   * should return true if events of this type should be produced "in general".
   */
  boolean isHistoryEventProduced(HistoryEventType eventType, Object entity);

}
