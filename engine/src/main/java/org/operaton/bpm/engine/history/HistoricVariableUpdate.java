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
package org.operaton.bpm.engine.history;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.variable.value.TypedValue;

/** Update of a process variable.  This is only available if history
 * level is configured to FULL.
 *
 * @author Tom Baeyens
 */
public @NullMarked interface HistoricVariableUpdate extends HistoricDetail {

  String getVariableName();

  /**
   * Returns the id of the corresponding variable instance.
   */
  @Nullable String getVariableInstanceId();

  /**
   * Returns the type name of the variable
   *
   * @return the type name of the variable
   */
  String getTypeName();

  /**
   * @return the name of the variable type.
   * @deprecated Use {@link #getTypeName()} instead.
   */
  @Deprecated(forRemoval = true, since = "1.0")
  String getVariableTypeName();

  @Nullable Object getValue();

  /**
   * @return the {@link TypedValue} for this variable update
   */
  @Nullable TypedValue getTypedValue();

  int getRevision();

  /**
   * If the variable value could not be loaded, this returns the error message.
   * @return an error message indicating why the variable value could not be loaded.
   */
  @Nullable String getErrorMessage();

  /**
   * @return true if the detail historic variable update is created during the process instance start
   */
  @Nullable Boolean isInitial();
}
