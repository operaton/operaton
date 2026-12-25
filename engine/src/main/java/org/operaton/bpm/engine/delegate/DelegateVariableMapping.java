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

import org.operaton.bpm.engine.variable.VariableMap;

/**
 * Maps variables between a call activity and the process instance it calls, in code instead of, or in addition
 * to, {@code operaton:in} and {@code operaton:out} mappings.
 *
 * <p>The implementation is declared on a call activity that calls a process, either by class name or by an
 * expression that resolves to an instance. It is not supported for call activities that call a case.</p>
 *
 * <pre>{@code
 * <callActivity id="callCheckout" calledElement="checkout"
 *     operaton:variableMappingClass="org.example.CheckoutVariableMapping" />
 *
 * <callActivity id="callCheckout" calledElement="checkout"
 *     operaton:variableMappingDelegateExpression="${checkoutVariableMapping}" />
 * }</pre>
 *
 * <p>The class is instantiated, or the expression evaluated, separately for the input and for the output
 * mapping, so an instance created from a class name cannot carry state from one to the other.
 * {@code operaton:field} injection is not available.</p>
 *
 * <p>Any exception thrown by a mapping method, including a {@link BpmnError}, is wrapped in a
 * {@link org.operaton.bpm.engine.ProcessEngineException} and fails the current command. A {@code BpmnError}
 * is therefore not caught by an error boundary event of the call activity.</p>
 *
 * @author Christopher Zell <christopher.zell@camunda.com>
 */
public interface DelegateVariableMapping {

  /**
   * Maps the input variables into the given variables map.
   * The variables map will be used by the sub process.
   *
   * <p>Invoked before the called process instance is started. The map already contains the result of the
   * {@code operaton:in} mappings of the call activity and is empty if there are none.</p>
   *
   * @param superExecution the execution object of the super (outer) process
   * @param subVariables the variables map of the sub (inner) process
   */
  void mapInputVariables(DelegateExecution superExecution, VariableMap subVariables);

  /**
   * Maps the output variables into the outer process. This means the variables of
   * the sub process, which can be accessed via the subInstance, will be
   * set as variables into the super process, for example via ${superExecution.setVariables}.
   *
   * <p>Invoked after the {@code operaton:out} mappings of the call activity have been applied, when the called
   * process instance ends and when a BPMN error or an escalation propagates from it to the calling process
   * instance. It is not invoked when the called process instance is cancelled or deleted.</p>
   *
   * @param superExecution the execution object of the super (outer) process, which gets the output variables
   * @param subInstance the instance of the sub process, which contains the variables
   */
  void mapOutputVariables(DelegateExecution superExecution, VariableScope subInstance);

}
