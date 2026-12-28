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
package org.operaton.bpm.engine.impl.form.validator;

import java.util.Map;

import org.operaton.bpm.engine.delegate.DelegateExecution;
import org.operaton.bpm.engine.delegate.VariableScope;
import org.operaton.bpm.engine.impl.form.handler.FormFieldHandler;

/**
 * Object passed in to a {@code FormFieldValidator} providing access to validation properties.
 *
 * <p>The engine creates a new context for every invocation of a {@link FormFieldValidator}.</p>
 *
 * @author Daniel Meyer
 *
 */
public interface FormFieldValidatorContext {

  /**
   * Returns the handler of the form field that is validated. It provides the id, the type and the default value
   * expression of the field.
   */
  FormFieldHandler getFormFieldHandler();

  /**
   * @return the execution the form is submitted for. For a task form this is the execution of the task.
   * {@code null} if the variable scope is neither an execution nor a task, or if the task has no execution
   * @deprecated Use {@link #getVariableScope()} instead.
   */
  @Deprecated(forRemoval = true, since = "1.0")
  DelegateExecution getExecution();

  /**
   * @return the variable scope in which the value is submitted. This is the new process instance for a start form
   * and the task for a task form
   */
  VariableScope getVariableScope();

  /**
   * @return the configuration of this validator, which is the value of the {@code config} attribute of the
   * {@code operaton:constraint} element. {@code null} if the attribute is not set
   */
  String getConfiguration();

  /**
   * @return all values submitted in the form, by variable name. The map also contains the values that do not
   * belong to a form field
   */
  Map<String, Object> getSubmittedValues();

}
