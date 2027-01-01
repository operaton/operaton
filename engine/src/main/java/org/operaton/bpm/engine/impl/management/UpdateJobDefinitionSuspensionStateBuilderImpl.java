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
package org.operaton.bpm.engine.impl.management;

import java.util.Date;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.ProcessEngineLogger;
import org.operaton.bpm.engine.impl.cmd.ActivateJobDefinitionCmd;
import org.operaton.bpm.engine.impl.cmd.CommandLogger;
import org.operaton.bpm.engine.impl.cmd.SuspendJobDefinitionCmd;
import org.operaton.bpm.engine.impl.interceptor.CommandExecutor;
import org.operaton.bpm.engine.management.UpdateJobDefinitionSuspensionStateBuilder;
import org.operaton.bpm.engine.management.UpdateJobDefinitionSuspensionStateSelectBuilder;
import org.operaton.bpm.engine.management.UpdateJobDefinitionSuspensionStateTenantBuilder;

import static org.operaton.bpm.engine.impl.util.EnsureUtil.ensureNotNull;
import static org.operaton.bpm.engine.impl.util.EnsureUtil.ensureOnlyOneNotNull;
import static java.util.Objects.requireNonNull;

public @NullMarked class UpdateJobDefinitionSuspensionStateBuilderImpl
  implements UpdateJobDefinitionSuspensionStateBuilder, UpdateJobDefinitionSuspensionStateSelectBuilder, UpdateJobDefinitionSuspensionStateTenantBuilder {

  private static final CommandLogger LOG = ProcessEngineLogger.CMD_LOGGER;

  protected final @Nullable CommandExecutor commandExecutor;

  protected @Nullable String jobDefinitionId;

  protected @Nullable String processDefinitionKey;
  protected @Nullable String processDefinitionId;

  protected @Nullable String processDefinitionTenantId;
  protected boolean isProcessDefinitionTenantIdSet;

  protected boolean includeJobs;
  protected @Nullable Date executionDate;

  public UpdateJobDefinitionSuspensionStateBuilderImpl(@Nullable CommandExecutor commandExecutor) {
    this.commandExecutor = commandExecutor;
  }

  /**
   * Creates a builder without CommandExecutor which can not be used to update
   * the suspension state via {@link #activate()} or {@link #suspend()}. Can only be
   * used in combination with your own command.
   */
  public UpdateJobDefinitionSuspensionStateBuilderImpl() {
    this(null);
  }

  @Override
  public UpdateJobDefinitionSuspensionStateBuilderImpl byJobDefinitionId(String jobDefinitionId) {
    ensureNotNull("jobDefinitionId", jobDefinitionId);
    this.jobDefinitionId = jobDefinitionId;
    return this;
  }

  @Override
  public UpdateJobDefinitionSuspensionStateBuilderImpl byProcessDefinitionId(String processDefinitionId) {
    ensureNotNull("processDefinitionId", processDefinitionId);
    this.processDefinitionId = processDefinitionId;
    return this;
  }

  @Override
  public UpdateJobDefinitionSuspensionStateBuilderImpl byProcessDefinitionKey(String processDefinitionKey) {
    ensureNotNull("processDefinitionKey", processDefinitionKey);
    this.processDefinitionKey = processDefinitionKey;
    return this;
  }

  @Override
  public UpdateJobDefinitionSuspensionStateBuilderImpl processDefinitionWithoutTenantId() {
    this.processDefinitionTenantId = null;
    this.isProcessDefinitionTenantIdSet = true;
    return this;
  }

  @Override
  public UpdateJobDefinitionSuspensionStateBuilderImpl processDefinitionTenantId(String tenantId) {
    ensureNotNull("tenantId", tenantId);

    this.processDefinitionTenantId = tenantId;
    this.isProcessDefinitionTenantIdSet = true;
    return this;
  }

  @Override
  public UpdateJobDefinitionSuspensionStateBuilderImpl includeJobs(boolean includeJobs) {
    this.includeJobs = includeJobs;
    return this;
  }

  @Override
  public UpdateJobDefinitionSuspensionStateBuilderImpl executionDate(@Nullable Date executionDate) {
    this.executionDate = executionDate;
    return this;
  }


  @Override
  public void activate() {
    validateParameters();

    ActivateJobDefinitionCmd command = new ActivateJobDefinitionCmd(this);
    requireNonNull(commandExecutor).execute(command);
  }

  @Override
  public void suspend() {
    validateParameters();

    SuspendJobDefinitionCmd command = new SuspendJobDefinitionCmd(this);
    requireNonNull(commandExecutor).execute(command);
  }

  protected void validateParameters() {
    ensureOnlyOneNotNull("Need to specify either a job definition id, a process definition id or a process definition key.",
        jobDefinitionId, processDefinitionId, processDefinitionKey);

    if (isProcessDefinitionTenantIdSet && (jobDefinitionId != null || processDefinitionId != null)) {
      throw LOG.exceptionUpdateSuspensionStateForTenantOnlyByProcessDefinitionKey();
    }

    ensureNotNull("commandExecutor", commandExecutor);
  }

  public @Nullable String getProcessDefinitionKey() {
    return processDefinitionKey;
  }

  public @Nullable String getProcessDefinitionId() {
    return processDefinitionId;
  }

  public @Nullable String getProcessDefinitionTenantId() {
    return processDefinitionTenantId;
  }

  public boolean isProcessDefinitionTenantIdSet() {
    return isProcessDefinitionTenantIdSet;
  }

  public @Nullable String getJobDefinitionId() {
    return jobDefinitionId;
  }

  public boolean isIncludeJobs() {
    return includeJobs;
  }

  public @Nullable Date getExecutionDate() {
    return executionDate;
  }

}
