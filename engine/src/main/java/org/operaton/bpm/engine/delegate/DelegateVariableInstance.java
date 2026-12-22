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

import org.operaton.bpm.engine.runtime.VariableInstance;

/**
 * The variable a {@link VariableListener} is notified about, together with the event that occurred. It is a
 * snapshot of the variable at the time of the event.
 *
 * @param <T> the type of execution that caused the event
 * @author Thorben Lindhauer
 *
 */
public interface DelegateVariableInstance<T extends BaseDelegateExecution> extends VariableInstance, ProcessEngineServicesAware {

  /**
   * Returns the event that caused the listener to be notified: {@link VariableListener#CREATE},
   * {@link VariableListener#UPDATE} or {@link VariableListener#DELETE}.
   */
  String getEventName();

  /**
   * Returns the execution on which the variable was set or removed. This is not necessarily the execution that
   * holds the variable, which can be an ancestor.
   */
  T getSourceExecution();
}
