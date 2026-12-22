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

import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.variable.VariableMap;
import org.operaton.bpm.engine.variable.value.TypedValue;

/**
 * A container of variables that is part of a hierarchy of scopes, such as an execution, a case
 * execution or a task.
 *
 * <h2>Scope hierarchy</h2>
 * <p>
 * Each scope holds its own, <em>local</em> variables and can have a parent scope. The parent of an
 * execution is its parent execution, up to the process instance. The parent of a task is its
 * execution, its case execution or its parent task; a standalone task has no parent. The variables
 * of a calling process instance are not part of the hierarchy of a called process instance.
 * </p>
 * <p>
 * Methods with {@code Local} in their name only consider the variables of this scope. The other
 * methods also consider the parent scopes: a variable of this scope hides a variable with the same
 * name in a parent scope.
 * </p>
 *
 * <h2>Effect of changes</h2>
 * <p>
 * Changes are written to the database when the current command completes successfully; transient
 * variables are never written. Depending on the configured history level, changes are recorded in
 * the history.
 * </p>
 *
 * @author Tom Baeyens
 */
public interface VariableScope {

  /**
   * Returns the name under which this scope itself is available to scripts, for example
   * {@code execution}, {@code caseExecution} or {@code task}.
   */
  String getVariableScopeKey();

  /**
   * Returns the variables that are visible in this scope: the local variables and the variables of
   * all parent scopes. The returned map is a copy; changing it does not change the variables.
   */
  Map<String, Object> getVariables();

  /**
   * Returns the variables that are visible in this scope as typed values, with deserialized
   * object values.
   *
   * @see #getVariables()
   */
  VariableMap getVariablesTyped();

  /**
   * Returns the variables that are visible in this scope as typed values.
   *
   * @param deserializeValues if {@code false}, object values are returned in their serialized
   *   form without being deserialized
   * @see #getVariables()
   */
  VariableMap getVariablesTyped(boolean deserializeValues);

  /**
   * Returns the local variables of this scope. The returned map is a copy; changing it does not
   * change the variables.
   */
  Map<String, Object> getVariablesLocal();

  /** Returns the local variables of this scope as typed values, with deserialized object values. */
  VariableMap getVariablesLocalTyped();

  /**
   * Returns the local variables of this scope as typed values.
   *
   * @param deserializeValues if {@code false}, object values are returned in their serialized
   *   form without being deserialized
   */
  VariableMap getVariablesLocalTyped(boolean deserializeValues);

  /**
   * Returns the value of the variable with the given name, searching this scope first and then
   * the parent scopes.
   *
   * @return the value; {@code null} if the variable does not exist or its value is {@code null}.
   *   Use {@link #hasVariable(String)} to tell the two cases apart.
   * @throws org.operaton.bpm.engine.ProcessEngineException
   *   if the value is a serialized object that cannot be deserialized
   */
  @Nullable Object getVariable(String variableName);

  /**
   * Returns the value of the local variable with the given name.
   *
   * @return the value; {@code null} if this scope has no such variable or its value is {@code null}
   * @throws org.operaton.bpm.engine.ProcessEngineException
   *   if the value is a serialized object that cannot be deserialized
   */
  @Nullable Object getVariableLocal(String variableName);

  /**
   * Returns the typed value of the variable with the given name, searching this scope first and
   * then the parent scopes. Object values are deserialized.
   *
   * @return the typed value; {@code null} if the variable does not exist. A variable whose value is
   *   {@code null} yields a typed value that represents {@code null}.
   */
  <T extends TypedValue> @Nullable T getVariableTyped(String variableName);

  /**
   * Returns the typed value of the variable with the given name, searching this scope first and
   * then the parent scopes.
   *
   * @param deserializeValue if {@code false}, an object value is returned in its serialized form
   *   without being deserialized
   * @return the typed value; {@code null} if the variable does not exist
   */
  <T extends TypedValue> @Nullable T getVariableTyped(String variableName, boolean deserializeValue);

  /**
   * Returns the typed value of the local variable with the given name. Object values are
   * deserialized.
   *
   * @return the typed value; {@code null} if this scope has no such variable
   */
  <T extends TypedValue> @Nullable T getVariableLocalTyped(String variableName);

  /**
   * Returns the typed value of the local variable with the given name.
   *
   * @param deserializeValue if {@code false}, an object value is returned in its serialized form
   *   without being deserialized
   * @return the typed value; {@code null} if this scope has no such variable
   */
  <T extends TypedValue> @Nullable T getVariableLocalTyped(String variableName, boolean deserializeValue);

  /**
   * Returns the names of the variables that are visible in this scope: the local variables and
   * the variables of all parent scopes.
   */
  default Set<String> getVariableNames() {
    return Collections.emptySet();
  }

  /** Returns the names of the local variables of this scope. */
  default Set<String> getVariableNamesLocal() {
    return Collections.emptySet();
  }

  /**
   * Sets the variable with the given name. If this scope or one of its parent scopes has a variable
   * with that name, the variable in the nearest such scope is updated. Otherwise the variable is
   * created in the outermost scope, which for an execution is the process instance.
   *
   * @param value the new value, either a plain object or a {@link TypedValue}; may be {@code null}
   */
  void setVariable(String variableName, Object value);

  /**
   * Sets the variable with the given name in this scope, creating it if this scope has no such
   * variable. A variable with the same name in a parent scope is not changed, but is hidden by the
   * local variable.
   *
   * @param value the new value, either a plain object or a {@link TypedValue}; may be {@code null}
   */
  void setVariableLocal(String variableName, Object value);

  /**
   * Sets each of the given variables as {@link #setVariable(String, Object)} does.
   *
   * @param variables the variables by name; {@code null} is ignored
   */
  void setVariables(Map<String, ? extends Object> variables);

  /**
   * Sets each of the given variables as {@link #setVariableLocal(String, Object)} does.
   *
   * @param variables the variables by name; {@code null} is ignored
   */
  void setVariablesLocal(Map<String, ? extends Object> variables);

  /** Returns {@code true} if this scope or one of its parent scopes has at least one variable. */
  boolean hasVariables();

  /** Returns {@code true} if this scope has at least one local variable. */
  boolean hasVariablesLocal();

  /**
   * Returns {@code true} if this scope or one of its parent scopes has a variable with the given
   * name, even if its value is {@code null}.
   */
  boolean hasVariable(String variableName);

  /**
   * Returns {@code true} if this scope has a local variable with the given name, even if its value
   * is {@code null}.
   */
  boolean hasVariableLocal(String variableName);

  /**
   * Removes the variable with the given name from the nearest scope that has it, searching this
   * scope first and then the parent scopes. Does nothing if there is no such variable.
   */
  void removeVariable(String variableName);

  /**
   * Removes the local variable with the given name. Does nothing if this scope has no such
   * variable.
   */
  void removeVariableLocal(String variableName);

  /**
   * Removes each of the given variables as {@link #removeVariable(String)} does.
   *
   * @param variableNames the names of the variables to remove; {@code null} is ignored
   */
  void removeVariables(Collection<String> variableNames);

  /**
   * Removes each of the given variables as {@link #removeVariableLocal(String)} does.
   *
   * @param variableNames the names of the variables to remove; {@code null} is ignored
   */
  void removeVariablesLocal(Collection<String> variableNames);

  /**
   * Removes all local variables of this scope. Variables of parent scopes are not removed.
   */
  void removeVariables();

  /**
   * Removes all local variables of this scope.
   */
  void removeVariablesLocal();

}
