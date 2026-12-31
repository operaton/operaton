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

import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.variable.value.TypedValue;

/**
 * Interface describing a container for all available {@link TypedValueSerializer}s of variables.
 *
 * @author dsyer
 * @author Frederik Heremans
 * @author Daniel Meyer
 */
public @NullMarked interface VariableSerializers {

  /**
   * Selects the {@link TypedValueSerializer} which should be used for persisting a VariableValue.
   *
   * @param value the value to persist
   * @param fallBackSerializerFactory a factory to build a fallback serializer in case no suiting serializer
   *   can be determined. If this factory is not able to build serializer either, an exception is thrown. May be {@code null}
   * @return the VariableValueserializer selected for persisting the value or 'null' in case no serializer can be found
   */
  @SuppressWarnings("rawtypes")
  TypedValueSerializer findSerializerForValue(TypedValue value, @Nullable VariableSerializerFactory fallBackSerializerFactory);

  /**
   * Same as calling {@link VariableSerializers#findSerializerForValue(TypedValue, VariableSerializerFactory)}
   * with no fallback serializer factory.
   */
  @SuppressWarnings("rawtypes")
  TypedValueSerializer findSerializerForValue(TypedValue value);

  /**
   *
   * @return the serializer for the given serializerName name.
   * Returns {@code null} if no type was found with the name.
   */
  @Nullable TypedValueSerializer<?> getSerializerByName(String serializerName);

  VariableSerializers addSerializer(TypedValueSerializer<?> serializer);

  /**
   * Add type at the given index. The index is used when finding a serializer for a VariableValue. When
   * different serializers can store a specific variable value, the one with the smallest
   * index will be used.
   */
  VariableSerializers addSerializer(TypedValueSerializer<?> serializer, int index);

  VariableSerializers removeSerializer(TypedValueSerializer<?> serializer);

  int getSerializerIndex(TypedValueSerializer<?> serializer);

  int getSerializerIndexByName(String serializerName);

  /**
   * Merges two {@link VariableSerializers} instances into one. Implementations may apply
   * different merging strategies.
   */
  VariableSerializers join(VariableSerializers other);

  /**
   * Returns the serializers as a list in the order of their indices.
   */
  List<TypedValueSerializer<?>> getSerializers();

}
