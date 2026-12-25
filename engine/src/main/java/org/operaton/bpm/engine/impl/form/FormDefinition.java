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

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.delegate.Expression;

public @NullMarked class FormDefinition {

  protected @Nullable Expression formKey;
  // operaton form definition
  protected @Nullable Expression operatonFormDefinitionKey;
  protected @Nullable String operatonFormDefinitionBinding;
  protected @Nullable Expression operatonFormDefinitionVersion;

  public @Nullable Expression getFormKey() {
    return formKey;
  }
  public void setFormKey(@Nullable Expression formKey) {
    this.formKey = formKey;
  }
  public @Nullable Expression getOperatonFormDefinitionKey() {
    return operatonFormDefinitionKey;
  }
  public void setOperatonFormDefinitionKey(@Nullable Expression operatonFormDefinitionKey) {
    this.operatonFormDefinitionKey = operatonFormDefinitionKey;
  }
  public @Nullable String getOperatonFormDefinitionBinding() {
    return operatonFormDefinitionBinding;
  }
  public void setOperatonFormDefinitionBinding(@Nullable String operatonFormDefinitionBinding) {
    this.operatonFormDefinitionBinding = operatonFormDefinitionBinding;
  }
  public @Nullable Expression getOperatonFormDefinitionVersion() {
    return operatonFormDefinitionVersion;
  }
  public void setOperatonFormDefinitionVersion(@Nullable Expression operatonFormDefinitionVersion) {
    this.operatonFormDefinitionVersion = operatonFormDefinitionVersion;
  }
}
