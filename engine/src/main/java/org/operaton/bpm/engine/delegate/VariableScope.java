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

import java.util.Collection;
import java.util.Collections;
import java.util.Map;
import java.util.Set;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.variable.VariableMap;
import org.operaton.bpm.engine.variable.value.TypedValue;

/**
 * @author Tom Baeyens
 */
public @NullMarked interface VariableScope {

  String getVariableScopeKey();

  Map<String, Object> getVariables();

  VariableMap getVariablesTyped();

  VariableMap getVariablesTyped(boolean deserializeValues);

  Map<String, Object> getVariablesLocal();

  VariableMap getVariablesLocalTyped();

  VariableMap getVariablesLocalTyped(boolean deserializeValues);

  @Nullable Object getVariable(String variableName);

  @Nullable Object getVariableLocal(String variableName);

  <T extends TypedValue> @Nullable T getVariableTyped(String variableName);

  <T extends TypedValue> @Nullable T getVariableTyped(String variableName, boolean deserializeValue);

  <T extends TypedValue> @Nullable T getVariableLocalTyped(String variableName);

  <T extends TypedValue> @Nullable T getVariableLocalTyped(String variableName, boolean deserializeValue);

  default Set<String> getVariableNames() {
    return Collections.emptySet();
  }

  default Set<String> getVariableNamesLocal() {
    return Collections.emptySet();
  }

  void setVariable(String variableName, @Nullable Object value);

  void setVariableLocal(String variableName, @Nullable Object value);

  void setVariables(@Nullable Map<String, ?> variables);

  void setVariablesLocal(@Nullable Map<String, ?> variables);

  boolean hasVariables();

  boolean hasVariablesLocal();

  boolean hasVariable(String variableName);

  boolean hasVariableLocal(String variableName);

  /**
   * Removes the variable and creates a new
   * {@link HistoricVariableUpdateEntity}.
   */
  void removeVariable(String variableName);

  /**
   * Removes the local variable and creates a new
   * {@link HistoricVariableUpdateEntity}.
   */
  void removeVariableLocal(String variableName);

  /**
   * Removes the variables and creates a new
   * {@link HistoricVariableUpdateEntity} for each of them.
   */
  void removeVariables(@Nullable Collection<String> variableNames);

  /**
   * Removes the local variables and creates a new
   * {@link HistoricVariableUpdateEntity} for each of them.
   */
  void removeVariablesLocal(@Nullable Collection<String> variableNames);

  /**
   * Removes the (local) variables and creates a new
   * {@link HistoricVariableUpdateEntity} for each of them.
   */
  void removeVariables();

  /**
   * Removes the (local) variables and creates a new
   * {@link HistoricVariableUpdateEntity} for each of them.
   */
  void removeVariablesLocal();

}
