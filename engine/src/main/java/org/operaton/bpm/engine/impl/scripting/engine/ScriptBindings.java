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
package org.operaton.bpm.engine.impl.scripting.engine;

import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import javax.script.Bindings;
import javax.script.ScriptEngine;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.delegate.VariableScope;
import org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.operaton.bpm.engine.impl.context.Context;

import static java.util.Objects.requireNonNull;


/**
 * A {@link Bindings} implementation which wraps an existing binding and enhances the key / value map with
 * <strong>read-only</strong> access to:
 * <ul>
 * <li>variables provided in a {@link VariableScope},</li>
 * <li>additional bindings provided through a set of {@link Resolver Resolvers}.</li>
 * </ul>
 *
 * <p>
 * <strong>Note on backwards compatibility:</strong> before 7.2 the Script
 * bindings behaved in a way that all script variables were automatically exposed
 * as process variables. You can enable this behavior by setting {@link #autoStoreScriptVariables}.
 * </p>
 *
 * @author Tom Baeyens
 * @author Daniel Meyer
 */
public @NullMarked class ScriptBindings implements Bindings {

  /**
   * The script engine implementations put some key/value pairs into the binding.
   * This list contains those keys, such that they wouldn't be stored as process variable.
   *
   * <p>
   * This list contains the keywords for JUEL, Javascript and Groovy.
   * </p>
   */
  protected static final Set<String> UNSTORED_KEYS =
    Set.of(
      "out",
      "out:print",
      "lang:import",
      "context",
      "elcontext",
      "print",
      "println",
      "S", // Spin Internal Variable
      "XML", // Spin Internal Variable
      "JSON", // Spin Internal Variable
      ScriptEngine.ARGV, // jRuby is only setting this variable and execution instead of exporting any other variables
      "execution",
      "__doc__", // do not export python doc string
      "__builtins__" // python built-in functions
      );

  protected List<Resolver> scriptResolvers;
  protected @Nullable VariableScope variableScope;

  protected Bindings wrappedBindings;

  /** if true, all script variables will be set in the variable scope. */
  protected boolean autoStoreScriptVariables;

  public ScriptBindings(List<Resolver> scriptResolvers, @Nullable VariableScope variableScope, Bindings wrappedBindings) {
    this.scriptResolvers = scriptResolvers;
    this.variableScope = variableScope;
    this.wrappedBindings = wrappedBindings;
    autoStoreScriptVariables = isAutoStoreScriptVariablesEnabled();
  }

  protected boolean isAutoStoreScriptVariablesEnabled() {
    return Context.findProcessEngineConfiguration()
      .map(ProcessEngineConfigurationImpl::isAutoStoreScriptVariables)
      .orElse(false);
  }

  @Override
  public boolean containsKey(Object key) {
    for (Resolver scriptResolver: scriptResolvers) {
      if (scriptResolver.containsKey(key)) {
        return true;
      }
    }
    return wrappedBindings.containsKey(key);
  }

  @Override
  public @Nullable Object get(Object key) {
    Object result = null;

    if(wrappedBindings.containsKey(key)) {
      result = wrappedBindings.get(key);

    } else {
      for (Resolver scriptResolver: scriptResolvers) {
        if (scriptResolver.containsKey(key)) {
          result = scriptResolver.get(key);
        }
      }
    }

    return result;
  }

  @Override
  public @Nullable Object put(String name, @Nullable Object value) {

    if(autoStoreScriptVariables && !UNSTORED_KEYS.contains(name)) {
      Object oldValue = requireNonNull(variableScope).getVariable(name);
      variableScope.setVariable(name, value);
      return oldValue;
    }

    return wrappedBindings.put(name, value);
  }

  @Override
  public Set<java.util.Map.Entry<String, @Nullable Object>> entrySet() {
    return calculateBindingMap().entrySet();
  }

  @Override
  public Set<String> keySet() {
    return calculateBindingMap().keySet();
  }

  @Override
  public int size() {
    return calculateBindingMap().size();
  }

  @Override
  public Collection<@Nullable Object> values() {
    return calculateBindingMap().values();
  }

  @Override
  public void putAll(Map< ? extends String, ? extends @Nullable Object> toMerge) {
    for (var entry : toMerge.entrySet()) {
      put(entry.getKey(), entry.getValue());
    }
  }

  @Override
  public @Nullable Object remove(Object key) {
    if (UNSTORED_KEYS.contains(key)) {
      return null;
    }
    return wrappedBindings.remove(key);
  }

  @Override
  public void clear() {
    wrappedBindings.clear();
  }

  @Override
  public boolean containsValue(Object value) {
    return calculateBindingMap().containsValue(value);
  }

  @Override
  public boolean isEmpty() {
    return calculateBindingMap().isEmpty();
  }

  protected Map<String, @Nullable Object> calculateBindingMap() {

    Map<String, @Nullable Object> bindingMap = new HashMap<>();

    for (Resolver resolver : scriptResolvers) {
      for (String key : resolver.keySet()) {
        bindingMap.put(key, resolver.get(key));
      }
    }

    Set<java.util.Map.Entry<String, Object>> wrappedBindingsEntries = wrappedBindings.entrySet();
    for (Entry<String, Object> entry : wrappedBindingsEntries) {
      bindingMap.put(entry.getKey(), entry.getValue());
    }

    return bindingMap;
  }

}
