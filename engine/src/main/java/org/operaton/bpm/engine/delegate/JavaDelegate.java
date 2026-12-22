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
 * Custom Java logic that the process engine invokes when a BPMN 2.0 process
 * reaches a service task or a similar activity (for example, to call custom business logic).
 *
 * <h2>Registration</h2>
 * <p>
 * A delegate is referenced in the BPMN 2.0 XML either by {@code operaton:class}, which names
 * the implementing class, or by {@code operaton:delegateExpression}, an expression that resolves
 * to an instance. Both attributes are supported on service tasks, on send tasks, on business rule
 * tasks without {@code operaton:decisionRef}, and on the message event definition of message
 * end events and intermediate message throw events.
 * </p>
 *
 * <pre>{@code
 * <serviceTask id="chargeCreditCard" operaton:class="org.example.ChargeCreditCardDelegate" />
 * }</pre>
 *
 * <pre>{@code
 * public class ChargeCreditCardDelegate implements JavaDelegate {
 *   public void execute(DelegateExecution execution) {
 *     Object amount = execution.getVariable("amount");
 *     // call the business logic
 *     execution.setVariable("charged", true);
 *   }
 * }
 * }</pre>
 *
 * <p>
 * A delegate can also be registered as an execution listener, see {@link ExecutionListener}.
 * It cannot be used as a {@link TaskListener}.
 * </p>
 *
 * <h2>Instances and field injection</h2>
 * <p>
 * With {@code operaton:class} the engine requests an instance from the configured
 * {@link org.operaton.bpm.engine.ArtifactFactory} every time the activity is executed. The default
 * factory creates a new instance with the no-argument constructor of the class, so instance fields
 * are not shared between invocations. With {@code operaton:delegateExpression} the expression is
 * evaluated on every execution and the engine does not cache the result; the lifecycle of the
 * resolved object is determined by whatever resolves the expression.
 * </p>
 * <p>
 * The values of {@code operaton:field} elements are injected on every invocation, for both ways of
 * registration. A value is always passed as an {@link Expression}, either to a public setter or
 * directly to a field of that type.
 * </p>
 *
 * <h2>Control flow</h2>
 * <p>
 * This interface does not allow to influence the control flow. When {@link #execute(DelegateExecution)}
 * returns, the engine leaves the activity, following the
 * default BPMN 2.0 behavior of taking every outgoing sequence flow (which has a
 * condition that evaluates to true if there is a condition defined). If you are
 * in need of influencing the flow in your process, implement
 * {@link org.operaton.bpm.engine.impl.pvm.delegate.ActivityBehavior} instead.
 * </p>
 *
 * @author Joram Barrez
 */
public interface JavaDelegate {

  /**
   * Invoked when the process reaches the activity, in the thread and within the command
   * that drives the process instance. Changes made through the given execution become
   * effective with that command; if the command fails, they are discarded.
   *
   * <p>
   * The invocation is routed through the engine's
   * {@link org.operaton.bpm.engine.impl.interceptor.DelegateInterceptor}, which by default
   * switches to the context of the process application the process belongs to.
   * </p>
   *
   * @param execution the execution that is currently in the activity
   * @throws BpmnError to raise a BPMN error with the given error code. The error is handled by a
   *   matching error boundary event or error event sub-process. If there is none, the execution is
   *   ended, unless the engine configuration property
   *   {@code enableExceptionsAfterUnhandledBpmnError} is set, in which case the invocation fails
   *   with a {@link org.operaton.bpm.engine.ProcessEngineException}.
   * @throws Exception if the delegate fails. The exception is handled by an error boundary event or
   *   error event sub-process whose error code is the fully qualified class name of the exception
   *   or of one of its superclasses. If there is none, the exception is rethrown and the current
   *   command fails. A {@link org.operaton.bpm.engine.ProcessEngineException} without a cause is
   *   always rethrown.
   */
  void execute(DelegateExecution execution) throws Exception;

}
