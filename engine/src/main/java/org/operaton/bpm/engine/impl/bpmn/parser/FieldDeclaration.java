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
package org.operaton.bpm.engine.impl.bpmn.parser;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;


/**
 * Represents a field declaration in object form:
 *
 * <p>
 * &lt;field name='someField&gt; &lt;string ...
 * </p>
 *
 * @author Joram Barrez
 * @author Frederik Heremans
 */
public @NullMarked class FieldDeclaration {

  protected @Nullable String name;
  protected @Nullable String type;
  protected @Nullable Object value;

  public FieldDeclaration(@Nullable String name, @Nullable String type, @Nullable Object value) {
    this.name = name;
    this.type = type;
    this.value = value;
  }

  public FieldDeclaration() {

  }

  public @Nullable String getName() {
    return name;
  }
  public void setName(@Nullable String name) {
    this.name = name;
  }
  public @Nullable String getType() {
    return type;
  }
  public void setType(@Nullable String type) {
    this.type = type;
  }
  public @Nullable Object getValue() {
    return value;
  }
  public void setValue(@Nullable Object value) {
    this.value = value;
  }

}
