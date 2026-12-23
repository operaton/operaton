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
package org.operaton.bpm.engine.impl.core.variable.mapping.value;

import java.util.Map;
import java.util.Map.Entry;
import java.util.SortedMap;
import java.util.TreeMap;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.delegate.VariableScope;

/**
 * @author Daniel Meyer
 *
 */
public @NullMarked class MapValueProvider implements ParameterValueProvider {

  protected SortedMap<ParameterValueProvider, ParameterValueProvider> providerMap;

  public MapValueProvider(SortedMap<ParameterValueProvider, ParameterValueProvider> providerMap) {
    this.providerMap = providerMap;
  }

  @Override
  @SuppressWarnings("ConstantConditions")
  public Object getValue(@Nullable VariableScope variableScope) {
    Map<Object, Object> valueMap = new TreeMap<>();
    for (Entry<ParameterValueProvider, ParameterValueProvider> entry : providerMap.entrySet()) {
      valueMap.put(entry.getKey().getValue(variableScope), entry.getValue().getValue(variableScope));
    }
    return valueMap;
  }

  /** @deprecated Unused method of internal API */
  @Deprecated(forRemoval = true, since = "2.2")
  @SuppressWarnings("unused")
  public SortedMap<ParameterValueProvider, ParameterValueProvider> getProviderMap() {
    return providerMap;
  }

  /** @deprecated Unused method of internal API */
  @Deprecated(forRemoval = true, since = "2.2")
  @SuppressWarnings("unused")
  public void setProviderMap(SortedMap<ParameterValueProvider, ParameterValueProvider> providerMap) {
    this.providerMap = providerMap;
  }

  /**
   * @return this method currently always returns false, but that might change in the future.
   */
  @Override
  public boolean isDynamic() {
    // This implementation is currently not needed and therefore returns a defensive default value
    return true;
  }

}
