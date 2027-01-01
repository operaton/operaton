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

import org.jspecify.annotations.NullMarked;

/**
 * Listener interface implemented by user code which wants to be notified of the lifecycle events
 * of a user task.
 *
 * <p>
 * The following Task Events are supported:
 * </p>
 * <ul>
 * <li>{@link #EVENTNAME_CREATE}</li>
 * <li>{@link #EVENTNAME_ASSIGNMENT}</li>
 * <li>{@link #EVENTNAME_COMPLETE}</li>
 * <li>{@link #EVENTNAME_UPDATE}</li>
 * <li>{@link #EVENTNAME_DELETE}</li>
 * <li>{@link #EVENTNAME_TIMEOUT}</li>
 * </ul>
 *
 * <h2>Registration</h2>
 * <p>
 * A listener is declared on a user task in the BPMN 2.0 XML with an {@code operaton:taskListener}
 * extension element. The {@code event} attribute is mandatory. The implementation is named by one
 * of {@code class}, {@code expression}, {@code delegateExpression} or a nested
 * {@code operaton:script}. The object referenced by {@code class} or {@code delegateExpression}
 * must implement this interface; a {@link JavaDelegate} is not accepted. Instances are obtained and
 * {@code operaton:field} values are injected as described for {@link JavaDelegate}.
 * </p>
 *
 * <pre>{@code
 * <userTask id="approveInvoice">
 *   <extensionElements>
 *     <operaton:taskListener event="create" class="org.example.SetDueDateListener" />
 *   </extensionElements>
 * </userTask>
 * }</pre>
 *
 * <pre>{@code
 * public class SetDueDateListener implements TaskListener {
 *   public void notify(DelegateTask delegateTask) {
 *     delegateTask.setDescription("Please approve within three days");
 *   }
 * }
 * }</pre>
 *
 * <h2>Invocation</h2>
 * <p>
 * Task listeners are invoked for tasks that are created from a task definition in a deployed model.
 * They are not invoked for standalone tasks. They are also not invoked by operations that are
 * executed with the option to skip custom listeners, for example
 * {@link org.operaton.bpm.engine.RuntimeService#deleteProcessInstance(String, String, boolean)}.
 * </p>
 *
 * @author Tom Baeyens
 */
public @NullMarked interface TaskListener {

  /**
   * Fired when the task has been created and all properties that are defined in the model have
   * been set. If the task is created with an assignee, {@link #EVENTNAME_ASSIGNMENT} follows.
   */
  String EVENTNAME_CREATE = "create";

  /**
   * Fired when the assignee of the task has changed, after {@link #EVENTNAME_CREATE} or
   * {@link #EVENTNAME_UPDATE}.
   */
  String EVENTNAME_ASSIGNMENT = "assignment";

  /** Fired when the task is completed, before it is removed. */
  String EVENTNAME_COMPLETE = "complete";

  /**
   * Fired when a property of the task, its identity links, its task-local variables, its comments
   * or its attachments are changed through the API. Changes that a task listener makes itself do
   * not fire this event.
   */
  String EVENTNAME_UPDATE = "update";

  /**
   * Fired when the task is deleted or cancelled without being completed, for example because the
   * process instance is deleted. Not fired when the task is completed.
   */
  String EVENTNAME_DELETE = "delete";

  /**
   * Fired when the timer of the listener is due. A listener for this event requires an {@code id}
   * attribute and a nested {@code timerEventDefinition}.
   */
  String EVENTNAME_TIMEOUT = "timeout";

  /**
   * Invoked when the event occurs for which this listener is declared, in the thread and within
   * the command that causes the event.
   *
   * <p>
   * A {@link BpmnError} or another exception thrown by a listener of a task in a BPMN process is
   * handled as described for {@link JavaDelegate#execute(DelegateExecution)}. If it is caught by
   * an error event, the remaining listeners of the event are not invoked. An exception thrown for
   * the event {@link #EVENTNAME_DELETE} is never handled by an error event and fails the current
   * command.
   * </p>
   *
   * @param delegateTask the task the event occurs on; its
   *   {@link DelegateTask#getEventName() event name} is the name of the current event
   */
  void notify(DelegateTask delegateTask);

}
