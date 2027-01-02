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

import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.variable.impl.value.UntypedValueImpl;
import org.operaton.bpm.engine.variable.type.ValueType;
import org.operaton.bpm.engine.variable.value.SerializableValue;
import org.operaton.bpm.engine.variable.value.TypedValue;

/**
 * Strategy that persists the typed values of one value type in the fields of a variable.
 *
 * <p>The engine does not store a variable value itself. It delegates to a serializer, which writes the
 * {@link TypedValue} to the {@link ValueFields} of the variable and restores it from there. A serializer handles the
 * values of one {@link ValueType}. Several serializers can exist for the same type, for example one for each
 * serialization data format of object values.</p>
 *
 * <p>This is a supported extension point although it is located in an {@code impl} package.</p>
 *
 * <h2>When it is invoked</h2>
 *
 * <p>When a variable is set, the engine selects a serializer with
 * {@link VariableSerializers#findSerializerForValue(TypedValue, VariableSerializerFactory)}. The registered
 * serializers are asked in the order of their registration by calling {@link #canHandle(TypedValue)}.
 * {@link DefaultVariableSerializers} describes the selection in detail. If the value was set without a type, the
 * engine calls {@link #convertToTypedValue(UntypedValueImpl)} of the selected serializer. It then calls
 * {@link #writeValue(TypedValue, ValueFields)} and stores the {@link #getName() name} of the serializer with the
 * variable.</p>
 *
 * <p>When a variable is read, the engine looks up the serializer by the stored name with
 * {@link VariableSerializers#getSerializerByName(String)} and calls
 * {@link #readValue(ValueFields, boolean, boolean)}. The value is read when it is first requested, not when the
 * variable is loaded from the database, and is then cached in the loaded variable.</p>
 *
 * <p>The same serializers persist historic variables, historic variable updates and the inputs and outputs of
 * historic decision instances. A query that filters by a variable value also calls {@code writeValue} to obtain the
 * field values it compares with.</p>
 *
 * <h2>Registration</h2>
 *
 * <ul>
 *   <li>Add the serializer to the
 *   {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPreVariableSerializers
 *   customPreVariableSerializers} or the
 *   {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPostVariableSerializers
 *   customPostVariableSerializers} of the process engine configuration before the engine is built, for example in
 *   {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#preInit}. The engine registers the pre serializers
 *   in front of the built-in serializers and the post serializers behind them.</li>
 *   <li>Add the serializer to the {@link VariableSerializers} returned by
 *   {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#getVariableSerializers()} in
 *   {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#postInit}. There the position can be chosen with
 *   {@link VariableSerializers#addSerializer(TypedValueSerializer, int)}. The Spin process engine plugin registers
 *   the serializers of its data formats this way, in front of the built-in Java object serializer.</li>
 *   <li>Add the serializer to the serializers of a process application with
 *   {@link org.operaton.bpm.application.AbstractProcessApplication#setVariableSerializers}. The engine
 *   {@link VariableSerializers#join(VariableSerializers) joins} them with its own serializers while it executes in
 *   the context of that process application.</li>
 *   <li>Provide the serializer on demand with a {@link VariableSerializerFactory}.</li>
 * </ul>
 *
 * <p>The following serializer persists objects of an application class {@code Money} as text:</p>
 *
 * <pre>{@code
 * public class MoneySerializer extends AbstractObjectValueSerializer {
 *
 *   public MoneySerializer() { super("application/x-money"); }
 *
 *   public String getName() { return "money"; }
 *
 *   protected boolean canSerializeValue(Object value) { return value instanceof Money; }
 *
 *   protected String getTypeNameForDeserialized(Object deserializedObject) { return Money.class.getName(); }
 *
 *   protected boolean isSerializationTextBased() { return true; }
 *
 *   protected byte[] serializeToByteArray(Object deserializedObject) {
 *     return deserializedObject.toString().getBytes(StandardCharsets.UTF_8);
 *   }
 *
 *   protected Object deserializeFromByteArray(byte[] object, String objectTypeName) {
 *     return Money.parse(new String(object, StandardCharsets.UTF_8));
 *   }
 * }
 *
 * processEngineConfiguration.setCustomPreVariableSerializers(List.of(new MoneySerializer()));
 * }</pre>
 *
 * <p>If {@code Money} also implements {@link java.io.Serializable Serializable}, the built-in Java object serializer
 * can handle
 * the value as well. In that case the default serialization format of the engine decides, see
 * {@link DefaultVariableSerializers}.</p>
 *
 * <h2>Contract for implementations</h2>
 *
 * <ul>
 *   <li>One instance serves all variables and all threads of the engine. An implementation must be thread-safe and
 *   should be stateless.</li>
 *   <li>{@link #getName()} must be unique among the serializers of an engine and must stay the same as long as
 *   variables written by this serializer exist, because it is persisted.</li>
 *   <li>{@code readValue} must restore the value from the same fields that {@code writeValue} has set. Which
 *   fields a serializer uses is its own decision, see {@link ValueFields}.</li>
 *   <li>An exception thrown by {@code writeValue} or {@code readValue} propagates to the code that accesses the
 *   variable. For a failed {@code readValue} the engine also keeps the exception message and returns it from
 *   {@link org.operaton.bpm.engine.runtime.VariableInstance#getErrorMessage()}. Variable instance queries do not
 *   fail in this case. They log the exception and return the variable without a value.</li>
 *   <li>Extend {@link PrimitiveValueSerializer} for values that are stored in a single field and have no serialized
 *   representation, and {@link AbstractObjectValueSerializer} for objects that are stored in a serialization data
 *   format. Extend {@link AbstractTypedValueSerializer} in all other cases. It implements the check of the value
 *   type in {@code canHandle}.</li>
 * </ul>
 *
 * @author Daniel Meyer
 *
 */
public interface TypedValueSerializer<T extends TypedValue> {

  /**
   * Returns the name that identifies this serializer. The name is used when persisting the {@link ValueFields}
   * populated by this serializer.
   *
   * <p>The engine stores the name with every variable this serializer has written, and uses it to find the
   * serializer when the variable is read. A query that filters by a variable value matches the stored name as
   * well. The name must therefore be unique among the serializers of an engine and must not change while such
   * variables exist. If no serializer can be found for a stored name, reading the value fails with a
   * {@link org.operaton.bpm.engine.ProcessEngineException ProcessEngineException}.</p>
   */
  String getName();

  /**
   * Returns the type of the values this serializer reads and writes.
   *
   * <p>For a value that carries a type, the engine only considers serializers whose type equals the type of the
   * value. The name of the type is also reported as the type name of the variables this serializer has
   * written.</p>
   */
  ValueType getType();

  /**
   * Writes the given value to the given fields.
   *
   * <p>Invoked after this serializer was selected for the value. When a variable is updated, the engine resets the
   * text, long and double fields before it calls this method.</p>
   *
   * <p>This method can be invoked more than once for the same value, and with fields that do not belong to a
   * variable. For a {@link #isMutableValue(TypedValue) mutable} value the engine writes the value again to
   * temporary fields when the command ends, to find out whether the value has changed.</p>
   *
   * @param value the value to persist, never an untyped value. It can wrap {@code null}
   * @param valueFields the fields to which the value is written
   */
  void writeValue(T value, ValueFields valueFields);

  /**
   * Restores a value from the given fields, which were populated by {@link #writeValue(TypedValue, ValueFields)}
   * of this serializer.
   *
   * @param valueFields the fields to read the value from
   * @param deserializeValue indicates whether a {@link SerializableValue} should be deserialized. If {@code false},
   *   the implementation returns the value in its serialized representation only and does not create the object.
   *   A variable can then be read where the classes of the object are not available. Serializers of values
   *   without a serialized representation ignore the flag.
   * @param isTransient whether the returned value is marked as transient
   *
   * @return the value read from the fields
   */
  T readValue(ValueFields valueFields, boolean deserializeValue, boolean isTransient);

  /**
   * Decides whether this serializer is able to write the given value. Used for selecting the serializer of a
   * value and for auto-detecting the value type of a variable.
   *
   * <p>If the value carries a type, this method is only invoked when that type equals {@link #getType()}. An
   * implementation can still return {@code false}, because it may not be able to handle all values of the type.
   * If the value was set without a type, the implementation decides based on the Java object. A serializer that
   * returns {@code true} for such a value thereby determines the type of the variable.</p>
   *
   * @param value the value to write. {@link TypedValue#getType()} is {@code null} for a value that was set
   *   without a type, and {@link TypedValue#getValue()} can be {@code null}
   * @return {@code true} if this serializer is able to handle the provided value
   */
  boolean canHandle(TypedValue value);

  /**
   * Returns a typed value for the provided untyped value. This is used on cases where the user sets an untyped
   * value which is then detected to be handled by this serializer (by invocation of
   * {@link #canHandle(TypedValue)}).
   *
   * @param untypedValue the untyped value, for which {@code canHandle} has returned {@code true}
   * @return the corresponding typed value, which keeps the transient flag of the untyped value
   */
  T convertToTypedValue(UntypedValueImpl untypedValue);

  /**
   * Returns the name of the serialization data format this serializer uses.
   *
   * <p>If more than one serializer can handle a value, the engine prefers the one whose data format equals the
   * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#getDefaultSerializationFormat()
   * default serialization format} of the engine.</p>
   *
   * @return the dataformat used by the serializer or {@code null} if this is not an object serializer
   */
  @Nullable String getSerializationDataformat();

  /**
   * Returns whether the given value can change without the variable being set again, as a deserialized object
   * can.
   *
   * <p>For such a value the engine serializes the value again when the command ends, compares the resulting byte
   * array with the stored one and updates the variable if they differ. This requires that
   * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#isImplicitVariableUpdateDetectionEnabled()
   * implicit variable update detection} is enabled. Only the byte array field takes part in the comparison.</p>
   *
   * @return whether values serialized by this serializer can be mutable and
   * should be re-serialized if changed
   */
  boolean isMutableValue(T typedValue);

}
