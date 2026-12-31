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
package org.operaton.bpm.engine.repository;

import java.util.Date;

import org.operaton.bpm.engine.AuthorizationException;
import org.operaton.bpm.engine.ProcessEngineException;
import org.operaton.bpm.engine.authorization.Permissions;
import org.operaton.bpm.engine.authorization.ProcessDefinitionPermissions;
import org.operaton.bpm.engine.authorization.ProcessInstancePermissions;
import org.operaton.bpm.engine.authorization.Resources;

/**
 * Fluent builder to update the suspension state of process definitions.
 */
public interface UpdateProcessDefinitionSuspensionStateBuilder {

  /**
   * Specify if the suspension states of the process instances of the provided
   * process definitions should also be updated. Default is {@code false}.
   *
   * @param includeProcessInstances
   *          if {@code true}, all related process instances will be
   *          activated / suspended too.
   */
  UpdateProcessDefinitionSuspensionStateBuilder includeProcessInstances(boolean includeProcessInstances);

  /**
   * Specify when the suspension state should be updated. Note that the <strong>job
   * executor</strong> needs to be active to use this.
   *
   * @param executionDate
   *          the date on which the process definition will be activated /
   *          suspended. If {@code null}, the process definition is
   *          activated / suspended immediately.
   */
  UpdateProcessDefinitionSuspensionStateBuilder executionDate(Date executionDate);

  /**
   * Activates the provided process definitions.
   *
   * @throws ProcessEngineException
   *           If no such processDefinition can be found.
   * @throws AuthorizationException
   *           <ul>
   *           <li>if the user has none of the following:
   *           <ul>
   *           <li>{@link ProcessDefinitionPermissions#SUSPEND} permission on {@link Resources#PROCESS_DEFINITION}</li>
   *           <li>{@link Permissions#UPDATE} permission on {@link Resources#PROCESS_DEFINITION}</li>
   *           </ul>
   *           </li>
   *           <li>if {@link #includeProcessInstances(boolean)} is set to {@code true} and the user has none of
   *           the following:
   *           <ul>
   *           <li>{@link ProcessInstancePermissions#SUSPEND} permission on {@link Resources#PROCESS_INSTANCE}</li>
   *           <li>{@link ProcessDefinitionPermissions#SUSPEND_INSTANCE} permission on {@link Resources#PROCESS_DEFINITION}</li>
   *           <li>{@link Permissions#UPDATE} permission on {@link Resources#PROCESS_INSTANCE}</li>
   *           <li>{@link Permissions#UPDATE_INSTANCE} permission on {@link Resources#PROCESS_DEFINITION}</li>
   *           </ul>
   *           </li>
   *           </ul>
   */
  void activate();

  /**
   * Suspends the provided process definitions. If a process definition is in
   * state suspended, it will not be possible to start new process instances
   * based on this process definition.
   *
   * @throws ProcessEngineException
   *           If no such processDefinition can be found.
   * @throws AuthorizationException
   *           <ul>
   *           <li>if the user has none of the following:
   *           <ul>
   *           <li>{@link ProcessDefinitionPermissions#SUSPEND} permission on {@link Resources#PROCESS_DEFINITION}</li>
   *           <li>{@link Permissions#UPDATE} permission on {@link Resources#PROCESS_DEFINITION}</li>
   *           </ul>
   *           </li>
   *           <li>if {@link #includeProcessInstances(boolean)} is set to {@code true} and the user has none of
   *           the following:
   *           <ul>
   *           <li>{@link ProcessInstancePermissions#SUSPEND} permission on {@link Resources#PROCESS_INSTANCE}</li>
   *           <li>{@link ProcessDefinitionPermissions#SUSPEND_INSTANCE} permission on {@link Resources#PROCESS_DEFINITION}</li>
   *           <li>{@link Permissions#UPDATE} permission on {@link Resources#PROCESS_INSTANCE}</li>
   *           <li>{@link Permissions#UPDATE_INSTANCE} permission on {@link Resources#PROCESS_DEFINITION}</li>
   *           </ul>
   *           </li>
   *           </ul>
   */
  void suspend();

}
