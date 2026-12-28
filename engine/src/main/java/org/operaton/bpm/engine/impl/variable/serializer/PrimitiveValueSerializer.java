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

import org.operaton.bpm.engine.variable.type.PrimitiveValueType;
import org.operaton.bpm.engine.variable.value.PrimitiveValue;
import org.operaton.bpm.engine.variable.value.TypedValue;

/**
 * Base class for serializers of primitive values, which have no serialized representation and no serialization
 * data format.
 *
 * <p>A subclass implements {@link #writeValue(TypedValue, ValueFields)}, {@link #readValue(ValueFields, boolean)}
 * and {@link #convertToTypedValue(org.operaton.bpm.engine.variable.impl.value.UntypedValueImpl)}. This class
 * accepts a value if it wraps {@code null} or an instance of the
 * {@link PrimitiveValueType#getJavaType() Java type} of the value type. The built-in serializers for strings,
 * numbers, booleans, dates and byte arrays are subclasses.</p>
 *
 * <p>The selection of a serializer for a value ends at the first serializer of a primitive value type that can
 * handle the value, see {@link DefaultVariableSerializers}. A serializer that is registered in front of the
 * built-in serializer of the same type therefore writes all new values of that type. It must override
 * {@link #getName()} in this case.</p>
 *
 * @author Daniel Meyer
 *
 */
public abstract class PrimitiveValueSerializer<T extends PrimitiveValue<?>> extends AbstractTypedValueSerializer<T> {

  protected PrimitiveValueSerializer(PrimitiveValueType variableType) {
    super(variableType);
  }

  /**
   * Returns the name of the value type. This assumes that there is only a single serializer for a primitive
   * value type. If multiple serializers exist for the same type, they must override this method and return
   * distinct values. Otherwise the serializer that is registered last under the name reads all variables of the
   * type.
   */
  @Override
  public String getName() {
    // default implementation returns the name of the type. This is OK since we assume that
    // there is only a single serializer for a primitive variable type.
    // If multiple serializers exist for the same type, they must override
    // this method and return distinct values.
    return valueType.getName();
  }

  /**
   * Delegates to {@link #readValue(ValueFields, boolean)}. The {@code deserializeObjectValue} flag is ignored,
   * because primitive values are always deserialized.
   */
  @Override
  public T readValue(ValueFields valueFields, boolean deserializeObjectValue, boolean asTransientValue) {
    // primitive values are always deserialized
    return readValue(valueFields, asTransientValue);
  }

  /**
   * Restores a value from the given fields.
   *
   * @param valueFields the fields to read the value from
   * @param asTransientValue whether the returned value is marked as transient
   */
  public abstract T readValue(ValueFields valueFields, boolean asTransientValue);

  @Override
  public PrimitiveValueType getType() {
    return (PrimitiveValueType) super.getType();
  }

  @Override
  protected boolean canWriteValue(TypedValue typedValue) {
    Object value = typedValue.getValue();
    Class<?> javaType = getType().getJavaType();

    return value == null || javaType.isAssignableFrom(value.getClass());
  }

}
