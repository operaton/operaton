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
package org.operaton.bpm.engine.impl.variable.serializer;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.operaton.bpm.engine.ProcessEngineException;

import org.jspecify.annotations.Nullable;
import org.operaton.bpm.engine.impl.context.Context;
import org.operaton.bpm.engine.variable.type.ValueType;
import org.operaton.bpm.engine.variable.value.TypedValue;

/**
 * Default {@link VariableSerializers} implementation, which keeps the serializers in a list and in an index by
 * serializer name.
 *
 * <h2>Selecting a serializer for a value</h2>
 *
 * <p>{@link #findSerializerForValue(TypedValue, VariableSerializerFactory)} walks through the list from the first
 * to the last serializer and collects the serializers that match the value:</p>
 *
 * <ul>
 *   <li>For a value that carries a type, only the serializers whose {@link TypedValueSerializer#getType() type}
 *   equals that type are candidates. For a value that was set without a type, all serializers are candidates.</li>
 *   <li>A candidate matches if {@link TypedValueSerializer#canHandle(TypedValue)} returns {@code true}.</li>
 *   <li>The walk ends at the first match whose type is a
 *   {@link ValueType#isPrimitiveValueType() primitive value type}. Serializers behind it are not asked.</li>
 * </ul>
 *
 * <p>A single match is used. If several serializers match, the first one whose
 * {@link TypedValueSerializer#getSerializationDataformat() serialization data format} equals the
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#getDefaultSerializationFormat()
 * default serialization format} of the engine is used. If there is none, the first match is used. If no serializer
 * matches, the fallback {@link VariableSerializerFactory} is asked. If that does not provide a serializer either,
 * the method throws a {@link ProcessEngineException}. A value of an {@link ValueType#isAbstract() abstract} type
 * is rejected with a {@link ProcessEngineException} before any serializer is asked.</p>
 *
 * <p>As a consequence, a serializer for a primitive value type takes precedence over the built-in one if it is
 * registered in front of it. A serializer for object values that is registered in front of the built-in Java object
 * serializer does not: for a {@link java.io.Serializable Serializable} object that both can handle, the Java object
 * serializer
 * is used as long as the default serialization format of the engine is the Java serialization format.</p>
 *
 * <h2>Serializer names</h2>
 *
 * <p>A serializer is found by its {@link TypedValueSerializer#getName() name} when a variable is read. If a
 * serializer is added whose name is already in use, it replaces the earlier serializer in the lookup by name. Both
 * remain in the list and take part in the selection for a value.</p>
 *
 * <p>This class is not synchronized. The engine populates its instance while the process engine configuration is
 * initialized.</p>
 *
 * @author Tom Baeyens
 * @author Daniel Meyer
 */
public class DefaultVariableSerializers implements VariableSerializers {

  protected List<TypedValueSerializer<?>> serializerList = new ArrayList<>();
  protected Map<String, TypedValueSerializer<?>> serializerMap = new HashMap<>();

  public DefaultVariableSerializers() {
  }

  public DefaultVariableSerializers(DefaultVariableSerializers serializers) {
    this.serializerList.addAll(serializers.serializerList);
    this.serializerMap.putAll(serializers.serializerMap);
  }

  @Override
  public @Nullable TypedValueSerializer<?> getSerializerByName(String serializerName) {
     return serializerMap.get(serializerName);
  }

  @Override
  public TypedValueSerializer<?> findSerializerForValue(TypedValue value, VariableSerializerFactory fallBackSerializerFactory) {
    assertValueTypeNotNull(value);
    List<TypedValueSerializer<?>> matchedSerializers = findMatchingSerializers(value);

    if(matchedSerializers.isEmpty()) {
      return handleNoMatchingSerializers(value, fallBackSerializerFactory);
    } else if(matchedSerializers.size() == 1) {
      return matchedSerializers.get(0);
    } else {
      // ambiguous match, use default serializer
      return handleAmbiguousMatches(matchedSerializers);
    }
  }

  private void assertValueTypeNotNull(TypedValue value) {
    ValueType type = value.getType();
    if (type != null && type.isAbstract()) {
      throw new ProcessEngineException("Cannot serialize value of abstract type %s".formatted(type.getName()));
    }
  }

  private List<TypedValueSerializer<?>> findMatchingSerializers(TypedValue value) {
    List<TypedValueSerializer<?>> matchedSerializers = new ArrayList<>();
    ValueType type = value.getType();
    for (TypedValueSerializer<?> serializer : serializerList) {
      // if type is null => ask handler whether it can handle the value
      // OR if types match, this handler can handle values of this type
      //    => BUT we still need to ask as the handler may not be able to handle ALL values of this type.
      if((type == null || serializer.getType().equals(type)) && serializer.canHandle(value)) {
        matchedSerializers.add(serializer);
        if(serializer.getType().isPrimitiveValueType()) {
          break;
        }
      }
    }
    return matchedSerializers;
  }

  private TypedValueSerializer<?> handleNoMatchingSerializers(TypedValue value, VariableSerializerFactory fallBackSerializerFactory) {
    if (fallBackSerializerFactory != null) {
      TypedValueSerializer<?> serializer = fallBackSerializerFactory.getSerializer(value);
      if (serializer != null) {
        return serializer;
      }
    }
    throw new ProcessEngineException("Cannot find serializer for value '%s'.".formatted(value));
  }

  private TypedValueSerializer<?> handleAmbiguousMatches(List<TypedValueSerializer<?>> matchedSerializers) {
    String defaultSerializationFormat = Context.getProcessEngineConfiguration().getDefaultSerializationFormat();
    if(defaultSerializationFormat != null) {
      for (TypedValueSerializer<?> typedValueSerializer : matchedSerializers) {
        if(defaultSerializationFormat.equals(typedValueSerializer.getSerializationDataformat())) {
          return typedValueSerializer;
        }
      }
    }

    // no default serialization dataformat defined or default dataformat cannot serialize this value => use first serializer
    return matchedSerializers.get(0);
  }

  @Override
  public TypedValueSerializer<?> findSerializerForValue(TypedValue value) {
    return findSerializerForValue(value, null);
  }

  @Override
  public DefaultVariableSerializers addSerializer(TypedValueSerializer<?> serializer) {
    return addSerializer(serializer, serializerList.size());
  }

  @Override
  public DefaultVariableSerializers addSerializer(TypedValueSerializer<?> serializer, int index) {
    serializerList.add(index, serializer);
    serializerMap.put(serializer.getName(), serializer);
    return this;
  }

  public void setSerializerList(List<TypedValueSerializer<?>> serializerList) {
    this.serializerList.clear();
    this.serializerList.addAll(serializerList);
    this.serializerMap.clear();
    for (TypedValueSerializer<?> serializer : serializerList) {
      serializerMap.put(serializer.getName(), serializer);
    }
  }

  @Override
  public int getSerializerIndex(TypedValueSerializer<?> serializer) {
    return serializerList.indexOf(serializer);
  }

  @Override
  public int getSerializerIndexByName(String serializerName) {
    TypedValueSerializer<?> serializer = serializerMap.get(serializerName);
    if(serializer != null) {
      return getSerializerIndex(serializer);
    } else {
      return -1;
    }
  }

  @Override
  public VariableSerializers removeSerializer(TypedValueSerializer<?> serializer) {
    serializerList.remove(serializer);
    serializerMap.remove(serializer.getName());
    return this;
  }

  /**
   * Returns a new instance that combines the serializers of this instance with the given ones. Neither this
   * instance nor the given one is modified.
   *
   * <p>A serializer of {@code other} replaces the serializer of this instance that has the same name and takes its
   * position in the list. All remaining serializers of {@code other} are added to the end of the list, in their
   * order.</p>
   */
  @Override
  public VariableSerializers join(VariableSerializers other) {
    DefaultVariableSerializers copy = new DefaultVariableSerializers();

    // "other" serializers override existing ones if their names match
    for (TypedValueSerializer<?> thisSerializer : serializerList) {
      TypedValueSerializer<?> serializer = other.getSerializerByName(thisSerializer.getName());

      if (serializer == null) {
        serializer = thisSerializer;
      }

      copy.addSerializer(serializer);
    }

    // add all "other" serializers that did not exist before to the end of the list
    for (TypedValueSerializer<?> otherSerializer : other.getSerializers()) {
      if (!copy.serializerMap.containsKey(otherSerializer.getName())) {
        copy.addSerializer(otherSerializer);
      }
    }


    return copy;
  }

  @Override
  public List<TypedValueSerializer<?>> getSerializers() {
    return new ArrayList<>(serializerList);
  }

}
