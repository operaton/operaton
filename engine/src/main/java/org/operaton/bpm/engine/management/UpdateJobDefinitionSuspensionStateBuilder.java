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
package org.operaton.bpm.engine.management;

import java.util.Date;

import org.operaton.bpm.engine.AuthorizationException;
import org.operaton.bpm.engine.authorization.Permissions;
import org.operaton.bpm.engine.authorization.Resources;

/**
 * Fluent builder to update the suspension state of job definitions.
 */
public interface UpdateJobDefinitionSuspensionStateBuilder {

  /**
   * Specify if the suspension states of the jobs of the provided job
   * definitions should also be updated. Default is {@code false}.
   *
   * @param includeJobs
   *          if {@code true}, all related jobs will be activated /
   *          suspended too.
   */
  UpdateJobDefinitionSuspensionStateBuilder includeJobs(boolean includeJobs);

  /**
   * Specify when the suspension state should be updated. Note that the job
   * executor needs to be active to use this.
   *
   * @param executionDate
   *          the date on which the job definition will be activated /
   *          suspended. If {@code null}, the job definition is activated /
   *          suspended immediately.
   */
  UpdateJobDefinitionSuspensionStateBuilder executionDate(Date executionDate);

  /**
   * Activates the provided job definitions.
   *
   * @throws AuthorizationException
   *           <ul>
   *           <li>if the current user has no {@link Permissions#UPDATE}
   *           permission on {@link Resources#PROCESS_DEFINITION}</li>
   *           <li>if {@link #includeJobs(boolean)} is set to {@code true}
   *           and the user has neither {@link Permissions#UPDATE_INSTANCE UPDATE_INSTANCE}
   *           permission on {@link Resources#PROCESS_DEFINITION PROCESS_DEFINITION} nor
   *           {@link Permissions#UPDATE} permission on any
   *           {@link Resources#PROCESS_INSTANCE}</li>
   *           </ul>
   */
  void activate();

  /**
   * Suspends the provided job definitions. If a job definition is in state
   * suspended, it will be ignored by the job executor.
   *
   * @throws AuthorizationException
   *           <ul>
   *           <li>if the current user has no {@link Permissions#UPDATE}
   *           permission on {@link Resources#PROCESS_DEFINITION}</li>
   *           <li>if {@link #includeJobs(boolean)} is set to {@code true}
   *           and the user has neither {@link Permissions#UPDATE_INSTANCE UPDATE_INSTANCE}
   *           permission on {@link Resources#PROCESS_DEFINITION PROCESS_DEFINITION} nor
   *           {@link Permissions#UPDATE} permission on any
   *           {@link Resources#PROCESS_INSTANCE}</li>
   *           </ul>
   */
  void suspend();

}
