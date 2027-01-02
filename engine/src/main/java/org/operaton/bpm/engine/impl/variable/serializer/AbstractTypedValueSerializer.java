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

import java.util.Set;

import org.operaton.bpm.engine.variable.type.ValueType;

import org.jspecify.annotations.Nullable;
import org.operaton.bpm.engine.variable.value.TypedValue;

/**
 * Base class for serializers, which implements the check of the value type that every serializer needs.
 *
 * <p>A subclass passes its {@link ValueType} to the constructor and decides in {@link #canWriteValue(TypedValue)}
 * which values of that type it handles. By default the serializer has no serialization data format and treats its
 * values as immutable.</p>
 *
 * <p>Extend {@link PrimitiveValueSerializer} instead for a value that is stored in a single field, and
 * {@link AbstractObjectValueSerializer} for an object that is stored in a serialization data format. See
 * {@link TypedValueSerializer} for the contract of a serializer and its registration.</p>
 *
 * @author Daniel Meyer
 */
public abstract class AbstractTypedValueSerializer<T extends TypedValue> implements TypedValueSerializer<T> {

  /**
   * Names of the value types whose values are binary content. Queries for variables do not load the values of
   * these types if fetching of binary values is disabled for the query.
   */
  public static final Set<String> BINARY_VALUE_TYPES = Set.of(ValueType.BYTES.getName(),ValueType.FILE.getName());

  protected ValueType valueType;

  protected AbstractTypedValueSerializer(ValueType type) {
    valueType = type;
  }

  @Override
  public ValueType getType() {
    return valueType;
  }

  @Override
  public @Nullable String getSerializationDataformat() {
    // default implementation returns null
    return null;
  }

  /**
   * Returns {@code false} if the given value carries a type that is not compatible with the type of this
   * serializer. That is the case if the class of the value's type is neither the class of this serializer's type
   * nor a subclass of it. For all other values, including values that were set without a type, the result of
   * {@link #canWriteValue(TypedValue)} is returned.
   */
  @Override
  public boolean canHandle(TypedValue value) {
    if(value.getType() != null && !valueType.getClass().isAssignableFrom(value.getType().getClass())) {
      return false;
    }
    else {
      return canWriteValue(value);
    }
  }

  /**
   * Decides whether this serializer is able to write the given value. Invoked by {@link #canHandle(TypedValue)}
   * after the type of the value was checked.
   *
   * @param value the value to write. {@link TypedValue#getType()} is {@code null} for a value that was set
   *   without a type, and {@link TypedValue#getValue()} can be {@code null}
   */
  protected abstract boolean canWriteValue(TypedValue value);

  @Override
  public boolean isMutableValue(T typedValue) {
    // default
    return false;
  }

}
