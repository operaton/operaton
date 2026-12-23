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

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.persistence.entity.Nameable;

/**
 * @author Tom Baeyens
 * @author Daniel Meyer
 */
public @NullMarked interface ValueFields extends Nameable {

  @Nullable String getTextValue();
  void setTextValue(@Nullable String textValue);

  @Nullable String getTextValue2();
  void setTextValue2(@Nullable String textValue2);

  @Nullable Long getLongValue();
  void setLongValue(@Nullable Long longValue);

  @Nullable Double getDoubleValue();
  void setDoubleValue(@Nullable Double doubleValue);

  byte @Nullable[] getByteArrayValue();
  void setByteArrayValue(byte @Nullable[] bytes);

}
