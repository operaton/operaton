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
 * Callback interface to be notified of execution events like starting a process instance,
 * ending an activity instance or taking a transition.
 *
 * <h2>Events</h2>
 * <ul>
 *   <li>{@link #EVENTNAME_START} and {@link #EVENTNAME_END} can be listened to on the process,
 *   on sub-processes and transactions, and on tasks, call activities, gateways and events.</li>
 *   <li>{@link #EVENTNAME_TAKE} is the only event of a sequence flow.</li>
 * </ul>
 *
 * <h2>Registration</h2>
 * <p>
 * A listener is declared in the BPMN 2.0 XML with an {@code operaton:executionListener} extension
 * element, which names the implementation by one of {@code class}, {@code expression},
 * {@code delegateExpression} or a nested {@code operaton:script}. The {@code event} attribute is
 * mandatory, except on a sequence flow, where it is ignored.
 * </p>
 *
 * <pre>{@code
 * <userTask id="approveInvoice">
 *   <extensionElements>
 *     <operaton:executionListener event="start" class="org.example.InvoiceArrivedListener" />
 *   </extensionElements>
 * </userTask>
 * }</pre>
 *
 * <pre>{@code
 * public class InvoiceArrivedListener implements ExecutionListener {
 *   public void notify(DelegateExecution execution) {
 *     execution.setVariable("arrivedAt", new Date());
 *   }
 * }
 * }</pre>
 *
 * <p>
 * The object referenced by {@code class} or {@code delegateExpression} may implement
 * {@link JavaDelegate} instead of this interface. Instances are obtained and
 * {@code operaton:field} values are injected as described for {@link JavaDelegate}.
 * </p>
 *
 * <h2>Invocation</h2>
 * <p>
 * Listeners that are declared for the same event of an element are invoked in the order of their
 * declaration. When a listener fails, the remaining listeners are not invoked.
 * Listeners are not invoked by operations that are executed with the option to skip custom
 * listeners, for example
 * {@link org.operaton.bpm.engine.RuntimeService#deleteProcessInstance(String, String, boolean)}.
 * </p>
 *
 * @author Tom Baeyens
 * @author Joram Barrez
 */
public interface ExecutionListener extends DelegateListener<DelegateExecution> {

  /**
   * Fired when a process instance is started or an activity instance is started, before the
   * behavior of the activity is executed.
   */
  String EVENTNAME_START = "start";

  /** Fired when a process instance or an activity instance ends, including when it is cancelled. */
  String EVENTNAME_END = "end";

  /** Fired when a sequence flow is taken, before the target activity is started. */
  String EVENTNAME_TAKE = "take";

  /**
   * Invoked when the event occurs for which this listener is declared, in the thread and within
   * the command that drives the process instance.
   *
   * @param execution the execution the event occurs on; its
   *   {@link DelegateExecution#getEventName() event name} is the name of the current event
   * @throws BpmnError to raise a BPMN error, which is handled as described for
   *   {@link JavaDelegate#execute(DelegateExecution)}. This applies to listeners on activities and
   *   sequence flows in regular process execution. In a listener that is declared on the process,
   *   or that is invoked while a process instance is modified or an activity is cancelled, the
   *   error is not handled as a BPMN error and fails the current command.
   * @throws Exception if the listener fails; handled as described for
   *   {@link JavaDelegate#execute(DelegateExecution)} under the same conditions as a
   *   {@link BpmnError}
   */
  @Override
  void notify(DelegateExecution execution) throws Exception;
}
