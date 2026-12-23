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
package org.operaton.bpm.engine.impl.form;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.form.FormField;
import org.operaton.bpm.engine.form.FormFieldValidationConstraint;
import org.operaton.bpm.engine.form.FormType;
import org.operaton.bpm.engine.variable.value.TypedValue;

import static java.util.Objects.requireNonNull;

/**
 *
 * @author Daniel Meyer
 *
 */
public @NullMarked class FormFieldImpl implements FormField {

  protected boolean businessKey;
  protected @Nullable String id;
  protected @Nullable String label;
  protected @Nullable FormType type;
  protected @Nullable Object defaultValue;
  protected @Nullable TypedValue value;
  protected List<FormFieldValidationConstraint> validationConstraints = new ArrayList<>();
  protected Map<@Nullable String, @Nullable String> properties = new HashMap<>();

  // getters / setters ///////////////////////////////////////////

  @Override
  public @Nullable String getId() {
    return id;
  }

  public void setId(@Nullable String id) {
    this.id = id;
  }

  @Override
  public @Nullable String getLabel() {
    return label;
  }

  public void setLabel(@Nullable String label) {
    this.label = label;
  }

  @Override
  public @Nullable FormType getType() {
    return type;
  }

  @Override
  public String getTypeName() {
    return requireNonNull(type).getName();
  }

  public void setType(@Nullable FormType type) {
    this.type = type;
  }

  @Override
  public @Nullable Object getDefaultValue() {
    return defaultValue;
  }

  @Override
  public @Nullable TypedValue getValue() {
    return value;
  }

  public void setDefaultValue(@Nullable Object defaultValue) {
    this.defaultValue = defaultValue;
  }

  public void setValue(@Nullable TypedValue value) {
    this.value = value;
  }

  @Override
  public Map<@Nullable String, @Nullable String> getProperties() {
    return properties;
  }

  public void setProperties(Map<@Nullable String, @Nullable String> properties) {
    this.properties = properties;
  }

  @Override
  public List<FormFieldValidationConstraint> getValidationConstraints() {
    return validationConstraints;
  }

  public void setValidationConstraints(List<FormFieldValidationConstraint> validationConstraints) {
    this.validationConstraints = validationConstraints;
  }

  @Override
  public boolean isBusinessKey() {
    return businessKey;
  }

  public void setBusinessKey(boolean businessKey) {
    this.businessKey = businessKey;
  }
}
