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
 * Common base of the listeners that are notified about events on an execution: {@link ExecutionListener} for
 * BPMN processes and {@link CaseExecutionListener} for CMMN cases. Implement one of these, not this interface.
 *
 * @param <T> the type of execution the listener is notified about
 * @author Daniel Meyer
 * @author Roman Smirnov
 * @author Sebastian Menski
 *
 */
public interface DelegateListener<T extends BaseDelegateExecution> {

  /**
   * Invoked when the event occurs for which this listener is registered.
   *
   * @param instance the execution the event occurs on
   * @throws Exception if the listener fails; the remaining listeners of the event are then not invoked
   */
  void notify(T instance) throws Exception;

}
