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

/**
 * @author Thorben Lindhauer
 *
 */
public @NullMarked class ValueFieldsImpl implements ValueFields {

  protected @Nullable String text;
  protected @Nullable String text2;
  protected @Nullable Long longValue;
  protected @Nullable Double doubleValue;
  protected byte @Nullable[] byteArrayValue;

  @Override
  public @Nullable String getName() {
    return null;
  }

  @Override
  public @Nullable String getTextValue() {
    return text;
  }

  @Override
  public void setTextValue(@Nullable String textValue) {
    this.text = textValue;
  }

  @Override
  public @Nullable String getTextValue2() {
    return text2;
  }

  @Override
  public void setTextValue2(@Nullable String textValue2) {
    this.text2 = textValue2;
  }

  @Override
  public @Nullable Long getLongValue() {
    return longValue;
  }

  @Override
  public void setLongValue(@Nullable Long longValue) {
    this.longValue = longValue;
  }

  @Override
  public @Nullable Double getDoubleValue() {
    return doubleValue;
  }

  @Override
  public void setDoubleValue(@Nullable Double doubleValue) {
    this.doubleValue = doubleValue;
  }

  @Override
  public byte @Nullable[] getByteArrayValue() {
    return byteArrayValue;
  }

  @Override
  public void setByteArrayValue(byte @Nullable[] bytes) {
    this.byteArrayValue = bytes;
  }

}
