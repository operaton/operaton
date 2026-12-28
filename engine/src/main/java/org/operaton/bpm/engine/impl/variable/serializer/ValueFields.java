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

import org.operaton.bpm.engine.impl.persistence.entity.Nameable;

/**
 * The fields in which a {@link TypedValueSerializer} persists a variable value.
 *
 * <p>The interface is implemented by the entities that hold a value: runtime variables, historic variables,
 * historic variable updates and the inputs and outputs of historic decision instances. A serializer does not
 * implement it. It receives an instance in {@link TypedValueSerializer#writeValue writeValue} and
 * {@link TypedValueSerializer#readValue readValue}.</p>
 *
 * <p>A serializer is free to choose the fields it uses, as long as it reads the value from the fields it has
 * written. All fields can be {@code null}. The fields are:</p>
 *
 * <ul>
 *   <li>Two text fields. They are stored in database columns of limited length, so they are not suited for text of
 *   arbitrary size. The built-in serializers store strings in the first text field. Object serializers store the
 *   type name of the object in the second one.</li>
 *   <li>A long field. The built-in serializers store boolean, short, integer, long and date values in it.</li>
 *   <li>A double field.</li>
 *   <li>A byte array, which is stored as a separate byte array entity that the variable references. The built-in
 *   serializers store bytes, the content of files and serialized objects in it.</li>
 * </ul>
 *
 * <p>A query that filters by a variable value lets the serializer write the given value to an instance of this
 * interface, and compares the text, long and double fields with the stored ones. That instance ignores the byte
 * array. A value is therefore only found by such a query if it is represented in the text, long or double
 * fields.</p>
 *
 * <p>{@link #getName()} returns the name of the variable the fields belong to, for example for use in error
 * messages. It is {@code null} for the temporary fields the engine uses to detect changes of a mutable value.</p>
 *
 * @author Tom Baeyens
 * @author Daniel Meyer
 */
public interface ValueFields extends Nameable {

  String getTextValue();
  void setTextValue(String textValue);

  String getTextValue2();
  void setTextValue2(String textValue2);

  Long getLongValue();
  void setLongValue(Long longValue);

  Double getDoubleValue();
  void setDoubleValue(Double doubleValue);

  byte[] getByteArrayValue();
  void setByteArrayValue(byte[] bytes);

}
