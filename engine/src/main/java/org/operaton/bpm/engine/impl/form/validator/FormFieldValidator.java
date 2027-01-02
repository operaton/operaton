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

/**
 * Validator for the value that is submitted for a form field of a start event or user task.
 *
 * <p>Validators are attached to an {@code operaton:formField} with {@code operaton:constraint} elements. When a
 * start form or task form is submitted, the engine calls the validators of the form fields in the order of their
 * declaration, also for fields without a submitted value. The first validator that rejects the value makes the
 * submission fail with a {@link FormFieldValidatorException}.</p>
 *
 * <p>A custom validator is used in one of two ways:</p>
 * <ul>
 *   <li>Under its own constraint name. The name is mapped to the validator class with
 *   {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomFormFieldValidators(java.util.Map)}
 *   (property {@code customFormFieldValidators}). The built-in constraints {@code required}, {@code readonly},
 *   {@code min}, {@code max}, {@code minlength} and {@code maxlength} are registered the same way and can be
 *   replaced. The engine creates one instance per constraint with the no-argument constructor when it parses the
 *   process definition. That instance is used by all threads, so it must be thread-safe.</li>
 *   <li>With the built-in constraint name {@code validator}. Its {@code config} attribute holds either the fully
 *   qualified class name of the validator or an expression that resolves to a validator, for example a bean. A
 *   class is instantiated with its no-argument constructor for every validation.</li>
 * </ul>
 *
 * <p>The following form field uses a validator registered under the name {@code iban} and a validator referenced
 * by class name:</p>
 *
 * <pre>{@code
 * <operaton:formField id="account" label="Account" type="string">
 *   <operaton:validation>
 *     <operaton:constraint name="iban" config="DE" />
 *     <operaton:constraint name="validator" config="org.example.AccountValidator" />
 *   </operaton:validation>
 * </operaton:formField>
 * }</pre>
 *
 * <p>Validators run inside the command that submits the form. Text validators can extend
 * {@link AbstractTextValueValidator} and numeric validators {@link AbstractNumericValidator}.</p>
 *
 * <p>This interface is a supported extension point although it lives in an {@code impl} package.</p>
 *
 * @author Daniel Meyer
 *
 */
public interface FormFieldValidator {

  /**
   * Returns {@code true} if the submitted value is valid for the given form field.
   *
   * <p>Instead of returning {@code false}, an implementation may throw a {@link FormFieldValidationException} to
   * describe the problem in more detail. The engine reports both outcomes to the caller as a
   * {@link FormFieldValidatorException}. Any other exception makes the submission fail without this conversion.</p>
   *
   * @param submittedValue
   *          the value submitted to the form field, before it is converted to the type of the form field.
   *          {@code null} if no value was submitted for the field
   * @param validatorContext
   *          object providing access to additional information useful while
   *          validating the form
   * @return {@code true} if the value is valid, {@code false} otherwise.
   */
  boolean validate(Object submittedValue, FormFieldValidatorContext validatorContext);

}
