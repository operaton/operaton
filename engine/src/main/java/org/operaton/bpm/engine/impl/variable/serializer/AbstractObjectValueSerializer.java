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

import org.operaton.bpm.engine.ProcessEngineException;
import org.operaton.bpm.engine.variable.Variables;
import org.operaton.bpm.engine.variable.impl.value.ObjectValueImpl;
import org.operaton.bpm.engine.variable.impl.value.UntypedValueImpl;
import org.operaton.bpm.engine.variable.type.ValueType;
import org.operaton.bpm.engine.variable.value.ObjectValue;

/**
 * Abstract implementation of a {@link TypedValueSerializer} for {@link ObjectValue ObjectValues}.
 *
 * <p>This is the base class for a serializer that persists Java objects in a serialization data format. The data
 * format is passed to the constructor. A subclass implements the conversion between an object and its bytes and
 * the methods {@link #getName()}, {@link #canSerializeValue(Object)} and
 * {@link #getTypeNameForDeserialized(Object)}. The built-in serializer for Java serialization is a subclass.</p>
 *
 * <p>The serialized object is stored in the byte array of the {@link ValueFields} and the type name of the object
 * in the second text field. Writing a value that is only available in serialized form fails with a
 * {@link ProcessEngineException} if the serialized form is not {@code null} and the value has no object type
 * name.</p>
 *
 * <p>A deserialized value is treated as {@link #isMutableValue(ObjectValue) mutable}. The engine therefore
 * serializes it again when the command ends, to detect changes of the object.</p>
 *
 * <p>See {@link TypedValueSerializer} for an example, the contract of a serializer and its registration.</p>
 *
 * @author Daniel Meyer
 *
 */
public abstract class AbstractObjectValueSerializer extends AbstractSerializableValueSerializer<ObjectValue> {

  protected AbstractObjectValueSerializer(String serializationDataFormat) {
    super(ValueType.OBJECT, serializationDataFormat);
  }

  @Override
  public ObjectValue convertToTypedValue(UntypedValueImpl untypedValue) {
    // untyped values are always deserialized
    return Variables.objectValue(untypedValue.getValue(), untypedValue.isTransient()).create();
  }

  @Override
  protected void writeToValueFields(ObjectValue value, ValueFields valueFields, byte[] serializedValue) {
    String objectTypeName = getObjectTypeName(value, valueFields);
    valueFields.setByteArrayValue(serializedValue);
    valueFields.setTextValue2(objectTypeName);
  }

  protected String getObjectTypeName(ObjectValue value, ValueFields valueFields) {
    String objectTypeName = value.getObjectTypeName();

    if (objectTypeName == null && !value.isDeserialized() && value.getValueSerialized() != null) {
      throw new ProcessEngineException("Cannot write serialized value for variable '%s': no 'objectTypeName' provided for non-null value.".formatted(valueFields.getName()));
    }

    // update type name if the object is deserialized
    if (value.isDeserialized() && value.getValue() != null) {
      objectTypeName = getTypeNameForDeserialized(value.getValue());
    }

    return objectTypeName;
  }

  @Override
  protected void updateTypedValue(ObjectValue value, String serializedStringValue) {
    String objectTypeName = getObjectTypeName(value, null);
    ObjectValueImpl objectValue =(ObjectValueImpl) value;
    objectValue.setObjectTypeName(objectTypeName);
    objectValue.setSerializedValue(serializedStringValue);
    objectValue.setSerializationDataFormat(serializationDataFormat);
  }

  @Override
  protected ObjectValue createDeserializedValue(Object deserializedObject, String serializedStringValue,
      ValueFields valueFields, boolean asTransientValue) {
    String objectTypeName = readObjectNameFromFields(valueFields);
    ObjectValueImpl objectValue = new ObjectValueImpl(deserializedObject, serializedStringValue, serializationDataFormat, objectTypeName, true);
    objectValue.setTransient(asTransientValue);
    return objectValue;
  }


  @Override
  protected ObjectValue createSerializedValue(String serializedStringValue, ValueFields valueFields,
      boolean asTransientValue) {
    String objectTypeName = readObjectNameFromFields(valueFields);
    ObjectValueImpl objectValue = new ObjectValueImpl(null, serializedStringValue, serializationDataFormat, objectTypeName, false);
    objectValue.setTransient(asTransientValue);
    return objectValue;
  }

  protected String readObjectNameFromFields(ValueFields valueFields) {
    return valueFields.getTextValue2();
  }

  @Override
  public boolean isMutableValue(ObjectValue typedValue) {
    return typedValue.isDeserialized();
  }

  // methods to be implemented by subclasses ////////////

  /**
   * Returns the type name for the deserialized object.
   *
   * <p>The name is stored with the variable, is available as {@link ObjectValue#getObjectTypeName()} and is
   * passed to {@link #deserializeFromByteArray(byte[], String)} when the object is read.</p>
   *
   * @param deserializedObject the object that is written. Guaranteed not to be {@code null}
   * @return the type name for the object.
   */
  protected abstract String getTypeNameForDeserialized(Object deserializedObject);

  /**
   * Implementations must return a byte[] representation of the provided object.
   * The object is guaranteed not to be {@code null}.
   *
   * @param deserializedObject the object to serialize
   * @return the byte array value of the object
   * @throws Exception in case the object cannot be serialized
   */
  @Override
  protected abstract byte[] serializeToByteArray(Object deserializedObject) throws Exception;

  @Override
  protected Object deserializeFromByteArray(byte[] object, ValueFields valueFields) throws Exception {
    String objectTypeName = readObjectNameFromFields(valueFields);
    return deserializeFromByteArray(object, objectTypeName);
  }

  /**
   * Deserialize the object from a byte array.
   *
   * @param object the serialized object
   * @param objectTypeName the type name of the object to deserialize, as returned by
   *   {@link #getTypeNameForDeserialized(Object)} or provided with a value in serialized form
   * @return the deserialized object
   * @throws Exception in case the object cannot be deserialized
   */
  protected abstract Object deserializeFromByteArray(byte[] object, String objectTypeName) throws Exception;

  /**
   * Return true if the serialization is text based. Return false otherwise
   *
   */
  @Override
  protected abstract boolean isSerializationTextBased();

}
