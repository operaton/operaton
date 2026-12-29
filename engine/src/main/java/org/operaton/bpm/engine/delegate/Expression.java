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
package org.operaton.bpm.engine.delegate;

/**
 * A value that is defined in a process model and resolved at runtime, either a fixed value or an
 * expression in the expression language.
 *
 * <p>
 * Delegates receive expressions through field injection: every {@code operaton:field} of a
 * {@link JavaDelegate}, {@link ExecutionListener} or {@link TaskListener} is injected as an
 * {@code Expression}. A field declared with {@code stringValue} or a nested {@code operaton:string}
 * yields a fixed value, a field declared with {@code expression} or a nested
 * {@code operaton:expression} yields an expression that is evaluated when
 * {@link #getValue(VariableScope)} is called.
 * </p>
 *
 * <pre>{@code
 * <serviceTask id="sendReminder" operaton:class="org.example.SendReminderDelegate">
 *   <extensionElements>
 *     <operaton:field name="recipient" expression="${customer.email}" />
 *   </extensionElements>
 * </serviceTask>
 * }</pre>
 *
 * <pre>{@code
 * public class SendReminderDelegate implements JavaDelegate {
 *   private Expression recipient;
 *
 *   public void execute(DelegateExecution execution) {
 *     String address = (String) recipient.getValue(execution);
 *   }
 * }
 * }</pre>
 *
 * @author Frederik Heremans
 */
public interface Expression {

  // public API for field injection

  /**
   * Returns the value of this expression. A fixed value is returned as is; an expression is
   * evaluated against the given scope.
   *
   * @param variableScope the scope whose variables the expression can refer to
   * @throws org.operaton.bpm.engine.ProcessEngineException
   *   if the expression cannot be evaluated, for example because it refers to an unknown property
   *   or method
   */
  Object getValue(VariableScope variableScope);

  /**
   * Assigns the given value to the target this expression refers to.
   *
   * @param variableScope the scope whose variables the expression can refer to
   * @throws org.operaton.bpm.engine.ProcessEngineException
   *   if this is a fixed value, or if the assignment fails
   */
  void setValue(Object value, VariableScope variableScope);

  /** Returns the text of this expression as defined in the model. */
  String getExpressionText();

  /**
   * Returns {@code true} if this expression is plain text without anything to evaluate.
   * A fixed value is always literal text.
   */
  boolean isLiteralText();

}
