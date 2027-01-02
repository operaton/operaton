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

import org.operaton.bpm.engine.variable.value.TypedValue;

/**
 * Factory for fallback serializers, which the engine requests when none of the registered serializers fits.
 *
 * <p>The engine consults the factory as a last resort in two situations:</p>
 *
 * <ul>
 *   <li>A variable is written and no serializer in the {@link VariableSerializers} of the engine can handle the
 *   value.</li>
 *   <li>A variable is read and no serializer is registered under the serializer name that was stored with the
 *   variable.</li>
 * </ul>
 *
 * <p>A serializer returned by the factory is used for that variable only. It is not added to the
 * {@link VariableSerializers}, so the factory is invoked again for the next variable. Its
 * {@link TypedValueSerializer#getName() name} is stored with the variable like that of a registered serializer.
 * The factory must therefore be able to provide a serializer for every name under which one of its serializers
 * has written a variable.</p>
 *
 * <p>A process engine has at most one factory. It is set with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setFallbackSerializerFactory}. The Spin
 * process engine plugin sets its own factory when the engine is initialized and thereby replaces a factory that was
 * configured before. The instance is shared by all threads of the engine and must be thread-safe.</p>
 *
 * <p>This is a supported extension point although it is located in an {@code impl} package.</p>
 *
 * @author Thorben Lindhauer
 *
 */
public interface VariableSerializerFactory {

  /**
   * Provides the serializer for reading a variable whose stored serializer name is not registered.
   *
   * @param serializerName the serializer name that was stored with the variable
   * @return the serializer, or {@code null} if this factory knows no serializer with that name. The engine then
   *   throws a {@link org.operaton.bpm.engine.ProcessEngineException ProcessEngineException}.
   */
  TypedValueSerializer<?> getSerializer(String serializerName);

  /**
   * Provides the serializer for writing a value that no registered serializer can handle.
   *
   * @param value the value to persist. It can be a value that was set without a type
   * @return the serializer, or {@code null} if this factory has no serializer for the value. The engine then
   *   throws a {@link org.operaton.bpm.engine.ProcessEngineException ProcessEngineException}.
   */
  TypedValueSerializer<?> getSerializer(TypedValue value);
}
