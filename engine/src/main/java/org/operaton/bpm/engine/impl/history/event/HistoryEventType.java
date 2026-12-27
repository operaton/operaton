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
package org.operaton.bpm.engine.impl.history.event;

import java.io.Serializable;

/**
 * An history event type.
 *
 * <p>
 * See {@link HistoryEventTypes} for a set of built-in events
 * </p>
 *
 * <p>
 * A type identifies the kind of entity an event is about and what happened to it. It is what a
 * {@link org.operaton.bpm.engine.impl.history.HistoryLevel} decides on, and its event name is available from
 * {@link HistoryEvent#getEventType()}.
 * </p>
 *
 * @author Daniel Meyer
 */
public interface HistoryEventType extends Serializable {

  /**
   * The type of the entity, for example {@code "process-instance"} or {@code "task-instance"}.
   */
  String getEntityType();

  /**
   * The name of the event fired on the entity, for example {@code "start"} or {@code "end"}.
   */
  String getEventName();

}
