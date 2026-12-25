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
import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.form.FormData;
import org.operaton.bpm.engine.form.FormField;
import org.operaton.bpm.engine.form.FormProperty;
import org.operaton.bpm.engine.form.OperatonFormRef;

/**
 * @author Tom Baeyens
 * @author Daniel Meyer
 */
public abstract @NullMarked class FormDataImpl implements FormData {

  protected @Nullable String formKey;
  protected @Nullable OperatonFormRef operatonFormRef;
  protected @Nullable String deploymentId;
  protected List<FormProperty> formProperties = new ArrayList<>();

  protected List<FormField> formFields = new ArrayList<>();

  // getters and setters //////////////////////////////////////////////////////

  @Override
  public @Nullable String getFormKey() {
    return formKey;
  }

  public void setFormKey(@Nullable String formKey) {
    this.formKey = formKey;
  }

  @Override
  public @Nullable OperatonFormRef getOperatonFormRef() {
    return operatonFormRef;
  }

  public void setOperatonFormRef(@Nullable OperatonFormRef operatonFormRef) {
    this.operatonFormRef = operatonFormRef;
  }

  @Override
  public @Nullable String getDeploymentId() {
    return deploymentId;
  }

  public void setDeploymentId(@Nullable String deploymentId) {
    this.deploymentId = deploymentId;
  }

  @Override
  public List<FormProperty> getFormProperties() {
    return formProperties;
  }

  public void setFormProperties(List<FormProperty> formProperties) {
    this.formProperties = formProperties;
  }

  @Override
  public List<FormField> getFormFields() {
    return formFields;
  }

  public void setFormFields(List<FormField> formFields) {
    this.formFields = formFields;
  }
}
