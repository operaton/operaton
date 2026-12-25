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

import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.ProcessEngineException;
import org.operaton.bpm.engine.runtime.Incident;

/**
 * Execution used in {@link JavaDelegate}s and {@link ExecutionListener}s.
 *
 * <p>An execution is a path of execution within a process instance. The process instance itself is the root
 * execution; further executions are created below it for scopes such as embedded subprocesses and for
 * concurrent paths. The execution passed to delegation code is the one that currently executes the activity
 * or sequence flow, so its {@linkplain #getId() id} can differ from the
 * {@linkplain #getProcessInstanceId() process instance id}.</p>
 *
 * <p>The services obtained from {@link #getProcessEngineServices()} can be called from delegation code. Such a
 * call takes part in the command and transaction that currently execute the process instance: if the delegation
 * code fails, the effects of the call are rolled back as well.</p>
 *
 * @author Tom Baeyens
 */
public interface DelegateExecution extends BaseDelegateExecution, BpmnModelExecutionContext, ProcessEngineServicesAware {

  /** Reference to the overall process instance */
  String getProcessInstanceId();

  /**
   * The business key for the process instance this execution is associated
   * with.
   */
  String getProcessBusinessKey();

  /**
   * Configure a business key on the process instance this execution is associated
   * with. The change is also written to the history of the process instance if the history level records
   * process instance updates.
   *
   * @param businessKey the new business key, may be {@code null}
   */
  void setProcessBusinessKey(String businessKey);

  /**
   * The id of the process definition of the process instance this execution is
   * associated with.
   */
  String getProcessDefinitionId();

  /**
   * Gets the id of the parent of this execution. If {@code null}, the execution
   * represents a process-instance.
   */
  String getParentId();

  /**
   * Gets the id of the current activity. In a listener for the {@link ExecutionListener#EVENTNAME_TAKE take}
   * event this is still the source activity of the sequence flow.
   *
   * <p>The value is {@code null} for an execution that is not itself at an activity, for example the process
   * instance execution while a child execution executes the activity.</p>
   */
  String getCurrentActivityId();

  /**
   * Gets the name of the current activity, or {@code null} if the activity has no name or there is no
   * {@linkplain #getCurrentActivityId() current activity}.
   */
  String getCurrentActivityName();

  /**
   * return the Id of the activity instance currently executed by this execution.
   * The start and the end listeners of an activity see the same id.
   */
  String getActivityInstanceId();

  /**
   * return the Id of the parent activity instance currently executed by this
   * execution
   */
  String getParentActivityInstanceId();

  /**
   * return the Id of the current transition, that is of the sequence flow that is being taken. This is available
   * in listeners for the {@link ExecutionListener#EVENTNAME_TAKE take} event and is {@code null} in listeners for
   * the start and end events and in the behavior of an activity.
   */
  String getCurrentTransitionId();

  /**
   * Return the process instance execution for this execution. In case this
   * execution is the process instance execution the method returns itself.
   */
  DelegateExecution getProcessInstance();

  /**
   * In case this delegate execution is the process instance execution
   * and this process instance was started by a call activity, this method
   * returns the execution which executed the call activity in the super process instance.
   * For all other executions, including the child executions of a called process instance, the result is
   * {@code null}; use {@code getProcessInstance().getSuperExecution()} to reach the calling execution from them.
   *
   * @return the super execution or {@code null}.
   */
  @Nullable DelegateExecution getSuperExecution();

  /**
   * Returns whether this execution has been canceled. This is {@code true} in the end listeners of an activity
   * that is cancelled, for example by an interrupting boundary event or because the process instance is deleted,
   * and {@code false} in the end listeners of an activity that completes normally.
   */
  boolean isCanceled();

  /**
   * Return the id of the tenant this execution belongs to. Can be <code>null</code>
   * if the execution belongs to no single tenant.
   */
  String getTenantId();

  /**
   * Method to store variable in a specific scope identified by activity ID.
   *
   * <p>The variable is set as a local variable of the execution of that scope. The activity must be the
   * current activity of this execution or a scope that contains it, such as an enclosing subprocess.</p>
   *
   * @param variableName - name of the variable
   * @param value - value of the variable
   * @param activityId - activity ID which is associated with destination execution,
   *                   if not existing - exception will be thrown
   * @throws ProcessEngineException if scope with specified activity ID is not found
   */
  void setVariable (String variableName, Object value, String activityId);

  /**
   * Create an incident associated with this execution and its current activity.
   *
   * <p>The incident is created by the incident handler that is registered for the type, or by the default
   * incident handler if there is none, so any custom type can be used. Unlike
   * {@link org.operaton.bpm.engine.RuntimeService#createIncident(String, String, String)}, this method
   * validates neither its arguments nor the state of the execution.</p>
   *
   * @param incidentType the type of incident
   * @param configuration the payload of the incident, see {@link Incident#getConfiguration()}
   * @return a new incident
   */
  Incident createIncident(String incidentType, String configuration);

  /**
   * Create an incident associated with this execution
   *
   * @param incidentType the type of incident
   * @param configuration the payload of the incident, see {@link Incident#getConfiguration()}
   * @param message the incident message, see {@link Incident#getIncidentMessage()}
   * @return a new incident
   */
  Incident createIncident(String incidentType, String configuration, String message);

  /**
   * Resolve and remove an incident with given id.
   *
   * <p>Unlike {@link org.operaton.bpm.engine.RuntimeService#resolveIncident(String)}, this method does not
   * check that the incident exists or of which type it is, and the incident does not have to belong to this
   * execution.</p>
   *
   * @param incidentId the id of the incident to resolve
   */
  void resolveIncident(String incidentId);
}
