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
package org.operaton.bpm.engine.delegate;

/**
 * Base interface of listeners that are notified when a variable is created, updated or deleted.
 *
 * <p>The engine invokes variable listeners for CMMN cases only; implement {@link CaseVariableListener} for that.
 * There is no variable listener for BPMN processes: a listener registered on a BPMN activity is not invoked.
 * To react to variable changes in a process, use a conditional event.</p>
 *
 * @param <T> the type of variable instance the listener is notified about
 * @author Thorben Lindhauer
 */
public interface VariableListener<T extends DelegateVariableInstance<?>> {

  /** Event name for the creation of a variable. */
  String CREATE = "create";
  /** Event name for the change of the value of an existing variable. */
  String UPDATE = "update";
  /** Event name for the removal of a variable. */
  String DELETE = "delete";

  /**
   * Invoked when a variable event occurs for which this listener is registered.
   *
   * @param variableInstance the variable the event occurred on, with the
   *        {@link DelegateVariableInstance#getEventName() event name} and the execution that caused the event
   * @throws Exception if the listener fails, which fails the operation that changed the variable
   */
  void notify(T variableInstance) throws Exception;
}
