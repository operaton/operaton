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

import org.operaton.bpm.engine.variable.value.TypedValue;

/**
 * Interface describing a container for all available {@link TypedValueSerializer}s of variables.
 *
 * <p>The container is an ordered list. The order matters when a variable is written, because the serializers are
 * asked one after the other whether they can handle the value. When a variable is read, the serializer is looked
 * up by the name that was stored with the variable.</p>
 *
 * <p>The serializers of a process engine are available from
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#getVariableSerializers()} once the
 * configuration is initialized, for example in
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#postInit}. By default this is a
 * {@link DefaultVariableSerializers} instance that contains, in this order, the
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPreVariableSerializers
 * customPreVariableSerializers}, the built-in serializers and the
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPostVariableSerializers
 * customPostVariableSerializers}. An instance that is set with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setVariableTypes} before the engine is
 * built replaces all of them. The engine then registers neither the built-in nor the custom serializers.</p>
 *
 * <p>A process application can contribute its own serializers with
 * {@link org.operaton.bpm.application.AbstractProcessApplication#setVariableSerializers}. While the engine executes
 * in the context of that process application, it works with the result of
 * {@link #join(VariableSerializers) joining} the serializers of the engine with those of the process
 * application.</p>
 *
 * <p>This is a supported extension point although it is located in an {@code impl} package.</p>
 *
 * @author dsyer
 * @author Frederik Heremans
 * @author Daniel Meyer
 */
public interface VariableSerializers {

  /**
   * Selects the {@link TypedValueSerializer} which should be used for persisting a variable value.
   *
   * <p>{@link DefaultVariableSerializers} describes how the engine selects among the registered serializers.</p>
   *
   * @param value the value to persist. It can be a value that was set without a type
   * @param fallBackSerializerFactory a factory to build a fallback serializer in case no suiting serializer
   *   can be determined. If this factory is not able to build serializer either, an exception is thrown.
   *   May be {@code null}
   * @return the serializer selected for persisting the value
   * @throws org.operaton.bpm.engine.ProcessEngineException
   *   if no serializer can be found, or if the type of the value is abstract
   */
  @SuppressWarnings("rawtypes")
  TypedValueSerializer findSerializerForValue(TypedValue value, VariableSerializerFactory fallBackSerializerFactory);

  /**
   * Same as calling {@link VariableSerializers#findSerializerForValue(TypedValue, VariableSerializerFactory)}
   * with no fallback serializer factory.
   */
  @SuppressWarnings("rawtypes")
  TypedValueSerializer findSerializerForValue(TypedValue value);

  /**
   * Returns the serializer that is registered under the given name. This is how the engine finds the serializer
   * of a persisted variable.
   *
   * @return the serializer for the given serializerName name.
   * Returns {@code null} if no type was found with the name.
   */
  TypedValueSerializer<?> getSerializerByName(String serializerName);

  /**
   * Adds the serializer behind all serializers that are already registered.
   *
   * @return this instance
   */
  VariableSerializers addSerializer(TypedValueSerializer<?> serializer);

  /**
   * Adds the serializer at the given index and moves the serializers from that index on by one position. The
   * index is used when finding a serializer for a variable value. When different serializers can store a specific
   * variable value, the one with the smallest index will be used, unless one of them is preferred because of its
   * serialization data format. See {@link DefaultVariableSerializers} for the details.
   *
   * @param index the position in the list, from 0 to the number of registered serializers
   * @return this instance
   */
  VariableSerializers addSerializer(TypedValueSerializer<?> serializer, int index);

  /**
   * Removes the given serializer from the list and removes the entry for its name from the lookup by name.
   *
   * @return this instance
   */
  VariableSerializers removeSerializer(TypedValueSerializer<?> serializer);

  /**
   * Returns the position of the given serializer in the list, for use with
   * {@link #addSerializer(TypedValueSerializer, int)}.
   *
   * @return the index, or -1 if the serializer is not registered
   */
  int getSerializerIndex(TypedValueSerializer<?> serializer);

  /**
   * Returns the position of the serializer with the given name in the list, for use with
   * {@link #addSerializer(TypedValueSerializer, int)}.
   *
   * @return the index, or -1 if no serializer is registered under the name
   */
  int getSerializerIndexByName(String serializerName);

  /**
   * Merges two {@link VariableSerializers} instances into one. Implementations may apply
   * different merging strategies.
   *
   * <p>The engine calls this method on its own serializers and passes the serializers of the current process
   * application.</p>
   */
  VariableSerializers join(VariableSerializers other);

  /**
   * Returns the serializers as a list in the order of their indices.
   */
  List<TypedValueSerializer<?>> getSerializers();

}
