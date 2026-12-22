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
package org.operaton.bpm.engine.impl.history.producer;

import java.util.List;

import org.operaton.bpm.engine.batch.Batch;
import org.operaton.bpm.engine.delegate.DelegateExecution;
import org.operaton.bpm.engine.delegate.DelegateTask;
import org.operaton.bpm.engine.delegate.VariableScope;
import org.operaton.bpm.engine.externaltask.ExternalTask;
import org.operaton.bpm.engine.impl.history.event.HistoryEvent;
import org.operaton.bpm.engine.impl.migration.instance.MigratingActivityInstance;
import org.operaton.bpm.engine.impl.oplog.UserOperationLogContext;
import org.operaton.bpm.engine.impl.persistence.entity.ExecutionEntity;
import org.operaton.bpm.engine.impl.persistence.entity.VariableInstanceEntity;
import org.operaton.bpm.engine.runtime.Incident;
import org.operaton.bpm.engine.runtime.Job;
import org.operaton.bpm.engine.task.IdentityLink;

/**
 * The producer for history events. The history event producer is
 * responsible for extracting data from the runtime structures
 * (Executions, Tasks, ...) and adding the data to a {@link HistoryEvent}.
 *
 * <p>The events it returns are passed to the
 * {@link org.operaton.bpm.engine.impl.history.handler.HistoryEventHandler} of the engine. A custom producer is
 * set with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setHistoryEventProducer(HistoryEventProducer)}
 * before the engine is initialized; otherwise the engine uses a {@link CacheAwareHistoryEventProducer}. To add
 * data to the standard events or to change them, extend that class or {@link DefaultHistoryEventProducer}
 * instead of implementing this interface from scratch.</p>
 *
 * @author Daniel Meyer
 * @author Marcel Wieczorek
 * @author Ingo Richtsmeier
 *
 */
public interface HistoryEventProducer {

  // Process instances //////////////////////////////////////

  /**
   * Creates the history event fired when a process instances is <strong>created</strong>.
   *
   * @param execution the current execution.
   * @return the history event
   */
  HistoryEvent createProcessInstanceStartEvt(DelegateExecution execution);

  /**
   * Creates the history event fired when a process instance is <strong>updated</strong>.
   *
   * @param execution the process instance
   * @return the created history event
   */
  HistoryEvent createProcessInstanceUpdateEvt(DelegateExecution execution);

  /**
   * Creates the history event fired when a process instance is <strong>migrated</strong>.
   *
   * @param execution the process instance
   * @return the created history event
   */
  HistoryEvent createProcessInstanceMigrateEvt(DelegateExecution execution);

  /**
   * Creates the history event fired when a process instance is <strong>ended</strong>.
   *
   * @param execution the current execution.
   * @return the history event
   */
  HistoryEvent createProcessInstanceEndEvt(DelegateExecution execution);

  // Activity instances /////////////////////////////////////

  /**
   * Creates the history event fired when an activity instance is <strong>started</strong>.
   *
   * @param execution the current execution.
   * @return the history event
   */
  HistoryEvent createActivityInstanceStartEvt(DelegateExecution execution);

  /**
   * Creates the history event fired when an activity instance is <strong>updated</strong>.
   *
   * @param execution the current execution.
   * @return the history event
   */
  HistoryEvent createActivityInstanceUpdateEvt(DelegateExecution execution);

  /**
   * Creates the history event fired when an activity instance is <strong>updated</strong>.
   *
   * @param execution the current execution.
   * @param task the task association that is currently updated. (May be {@code null} in case there is not task associated.)
   * @return the history event
   */
  HistoryEvent createActivityInstanceUpdateEvt(DelegateExecution execution, DelegateTask task);

  /**
   * Creates the history event which is fired when an activity instance is migrated.
   *
   * @param actInstance the migrated activity instance which contains the new id's
   * @return the created history event
   */
  HistoryEvent createActivityInstanceMigrateEvt(MigratingActivityInstance actInstance);

  /**
   * Creates the history event fired when an activity instance is <strong>ended</strong>.
   *
   * @param execution the current execution.
   * @return the history event
   */
  HistoryEvent createActivityInstanceEndEvt(DelegateExecution execution);


  // Task Instances /////////////////////////////////////////

  /**
   * Creates the history event fired when a task instance is <strong>created</strong>.
   *
   * @param task the task
   * @return the history event
   */
  HistoryEvent createTaskInstanceCreateEvt(DelegateTask task);

  /**
   * Creates the history event fired when a task instance is <strong>updated</strong>.
   *
   * @param task the task
   * @return the history event
   */
  HistoryEvent createTaskInstanceUpdateEvt(DelegateTask task);

  /**
   * Creates the history event fired when a task instance is <strong>migrated</strong>.
   *
   * @param task the task
   * @return the history event
   */
  HistoryEvent createTaskInstanceMigrateEvt(DelegateTask task);

  /**
   * Creates the history event fired when a task instances is <strong>completed</strong>.
   *
   * @param task the task
   * @param deleteReason
   * @return the history event
   */
  HistoryEvent createTaskInstanceCompleteEvt(DelegateTask task, String deleteReason);

  // User Operation Logs ///////////////////////////////

  /**
   * Creates the history event fired whenever an operation has been performed by a user. This is
   * used for logging actions such as creating a new Task, completing a task, canceling a
   * a process instance, ...
   *
   * @param context the {@link UserOperationLogContext} providing the needed informations
   * @return a {@link List} of {@link HistoryEvent}s
   */
  List<HistoryEvent> createUserOperationLogEvents(UserOperationLogContext context);

  // HistoricVariableUpdateEventEntity //////////////////////

  /**
   * Creates the history event fired when a variable is <strong>created</strong>.
   *
   * @param variableInstance the runtime variable instance
   * @param sourceVariableScope the variable scope on which the variable was set
   * @return the history event
   */
  HistoryEvent createHistoricVariableCreateEvt(VariableInstanceEntity variableInstance, VariableScope sourceVariableScope);

  /**
   * Creates the history event fired when a variable is <strong>updated</strong>.
   *
   * @param variableInstance the runtime variable instance
   * @param sourceVariableScope the variable scope on which the variable was set
   * @return the history event
   */
  HistoryEvent createHistoricVariableUpdateEvt(VariableInstanceEntity variableInstance, VariableScope sourceVariableScope);

  /**
   * Creates the history event fired when a variable is <strong>migrated</strong>.
   *
   * @param variableInstance the runtime variable instance
   * @return the history event
   */
  HistoryEvent createHistoricVariableMigrateEvt(VariableInstanceEntity variableInstance);

  /**
   * Creates the history event fired when a variable is <strong>deleted</strong>.
   *
   * @param variableInstance the runtime variable instance
   * @param sourceVariableScope the variable scope on which the variable was removed
   * @return the history event
   */
  HistoryEvent createHistoricVariableDeleteEvt(VariableInstanceEntity variableInstance, VariableScope sourceVariableScope);

  // Form properties //////////////////////////////////////////

  /**
   * Creates the history event fired when a form property is <strong>updated</strong>.
   *
   * @param execution the execution the form was submitted for
   * @param propertyId the id of the form property
   * @param propertyValue the value of the form property
   * @param taskId the id of the task whose form was submitted, or {@code null} for a start form
   * @return the history event
   */
  HistoryEvent createFormPropertyUpdateEvt(ExecutionEntity execution, String propertyId, String propertyValue, String taskId);

  // Incidents //////////////////////////////////////////

  HistoryEvent createHistoricIncidentCreateEvt(Incident incident);

  HistoryEvent createHistoricIncidentResolveEvt(Incident incident);

  HistoryEvent createHistoricIncidentDeleteEvt(Incident incident);

  HistoryEvent createHistoricIncidentMigrateEvt(Incident incident);

  HistoryEvent createHistoricIncidentUpdateEvt(Incident incident);

  // Job Log ///////////////////////////////////////////

  /**
   * Creates the history event fired when a job has been <strong>created</strong>.
   *
   */
  HistoryEvent createHistoricJobLogCreateEvt(Job job);

  /**
   * Creates the history event fired when the execution of a job <strong>failed</strong>.
   *
   */
  HistoryEvent createHistoricJobLogFailedEvt(Job job, Throwable exception);

  /**
   * Creates the history event fired when the execution of a job was <strong>successful</strong>.
   *
   */
  HistoryEvent createHistoricJobLogSuccessfulEvt(Job job);

  /**
   * Creates the history event fired when the a job has been <strong>deleted</strong>.
   *
   */
  HistoryEvent createHistoricJobLogDeleteEvt(Job job);

  /**
   * Creates the history event fired when the a batch has been <strong>started</strong>.
   *
   */
  HistoryEvent createBatchStartEvent(Batch batch);


  /**
   * Creates the history event fired when the a batch has been <strong>completed</strong>.
   *
   */
  HistoryEvent createBatchEndEvent(Batch batch);

  /**
   * Creates the history event fired when a batch has been <strong>updated</strong>.
   *
   */
  HistoryEvent createBatchUpdateEvent(Batch batch);

  /**
   * Fired when an identity link is added
   * @param identitylink
   * @return
   */
  HistoryEvent createHistoricIdentityLinkAddEvent(IdentityLink identitylink);

  /**
   * Fired when an identity links is deleted
   * @param identityLink
   * @return
   */
  HistoryEvent createHistoricIdentityLinkDeleteEvent(IdentityLink identityLink);

  /**
   * Creates the history event when an external task has been <strong>created</strong>.
   *
   */
  HistoryEvent createHistoricExternalTaskLogCreatedEvt(ExternalTask task);

  /**
   * Creates the history event when the execution of an external task has <strong>failed</strong>.
   *
   */
  HistoryEvent createHistoricExternalTaskLogFailedEvt(ExternalTask task);

  /**
   * Creates the history event when the execution of an external task was <strong>successful</strong>.
   *
   */
  HistoryEvent createHistoricExternalTaskLogSuccessfulEvt(ExternalTask task);

  /**
   * Creates the history event when an external task has been <strong>deleted</strong>.
   *
   */
  HistoryEvent createHistoricExternalTaskLogDeletedEvt(ExternalTask task);

}
