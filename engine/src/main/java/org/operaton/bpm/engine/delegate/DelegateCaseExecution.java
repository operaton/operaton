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
 * The case execution a {@link CaseExecutionListener} is notified about. A case execution is either the case
 * instance itself or the execution of a plan item, such as a stage, task or milestone, within it.
 *
 * <p>The {@code is…} methods report the current state of the case execution. Exactly the named state is checked:
 * {@link #isTerminated()} and {@link #isSuspended()} return {@code false} while the case execution is still
 * terminating or suspending.</p>
 *
 * @author Roman Smirnov
 *
 */
public interface DelegateCaseExecution extends BaseDelegateExecution, ProcessEngineServicesAware, CmmnModelExecutionContext {

  @Override
  String getId();

  /** Returns the id of the case instance this case execution belongs to. */
  String getCaseInstanceId();

  /**
   * Returns the name of the event the current {@link CaseExecutionListener} is notified about. This is one of
   * the constants of that interface; a listener that is declared without an {@code event} attribute is
   * additionally notified about the internal event {@code parentComplete}. Outside of a listener invocation
   * the value is {@code null}.
   */
  @Override
  String getEventName();

  /** Returns the business key of the case instance this case execution belongs to. */
  String getCaseBusinessKey();

  String getCaseDefinitionId();

  /** Returns the id of the parent case execution, or {@code null} if this case execution is the case instance. */
  String getParentId();

  /**
   * Returns the id of the plan item this case execution executes. For the case instance it is the id of the
   * case plan model.
   */
  String getActivityId();

  String getActivityName();

  String getTenantId();

  boolean isAvailable();

  boolean isEnabled();

  boolean isDisabled();

  boolean isActive();

  boolean isSuspended();

  boolean isTerminated();

  boolean isCompleted();

  boolean isFailed();

  boolean isClosed();

}
