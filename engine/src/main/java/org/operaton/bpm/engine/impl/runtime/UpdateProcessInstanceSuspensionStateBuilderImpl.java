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
package org.operaton.bpm.engine.impl.runtime;

import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.history.HistoricProcessInstanceQuery;
import org.operaton.bpm.engine.impl.ProcessEngineLogger;
import org.operaton.bpm.engine.impl.UpdateProcessInstancesSuspensionStateBuilderImpl;
import org.operaton.bpm.engine.impl.cmd.ActivateProcessInstanceCmd;
import org.operaton.bpm.engine.impl.cmd.CommandLogger;
import org.operaton.bpm.engine.impl.cmd.SuspendProcessInstanceCmd;
import org.operaton.bpm.engine.impl.interceptor.CommandExecutor;
import org.operaton.bpm.engine.runtime.ProcessInstanceQuery;
import org.operaton.bpm.engine.runtime.UpdateProcessInstanceSuspensionStateBuilder;
import org.operaton.bpm.engine.runtime.UpdateProcessInstanceSuspensionStateSelectBuilder;
import org.operaton.bpm.engine.runtime.UpdateProcessInstanceSuspensionStateTenantBuilder;
import org.operaton.bpm.engine.runtime.UpdateProcessInstancesSuspensionStateBuilder;

import static org.operaton.bpm.engine.impl.util.EnsureUtil.ensureNotNull;
import static org.operaton.bpm.engine.impl.util.EnsureUtil.ensureOnlyOneNotNull;
import static java.util.Objects.requireNonNull;

public @NullMarked class UpdateProcessInstanceSuspensionStateBuilderImpl implements UpdateProcessInstanceSuspensionStateBuilder,
    UpdateProcessInstanceSuspensionStateSelectBuilder, UpdateProcessInstanceSuspensionStateTenantBuilder {

  private static final CommandLogger LOG = ProcessEngineLogger.CMD_LOGGER;

  protected final @Nullable CommandExecutor commandExecutor;

  protected @Nullable String processInstanceId;

  protected @Nullable String processDefinitionKey;
  protected @Nullable String processDefinitionId;

  protected @Nullable String processDefinitionTenantId;
  protected boolean isProcessDefinitionTenantIdSet;

  public UpdateProcessInstanceSuspensionStateBuilderImpl(@Nullable CommandExecutor commandExecutor) {
    this.commandExecutor = commandExecutor;
  }

  /**
   * Creates a builder without CommandExecutor which can not be used to update
   * the suspension state via {@link #activate()} or {@link #suspend()}. Can be
   * used in combination with your own command.
   */
  public UpdateProcessInstanceSuspensionStateBuilderImpl() {
    this(null);
  }

  private CommandExecutor getCommandExecutor() {
    return requireNonNull(commandExecutor);
  }

  @Override
  public UpdateProcessInstancesSuspensionStateBuilder byProcessInstanceIds(List<String> processInstanceIds){
    return new UpdateProcessInstancesSuspensionStateBuilderImpl(getCommandExecutor()).byProcessInstanceIds(processInstanceIds);
  }

  @Override
  public UpdateProcessInstancesSuspensionStateBuilder byProcessInstanceIds(String... processInstanceIds) {
    return new UpdateProcessInstancesSuspensionStateBuilderImpl(getCommandExecutor()).byProcessInstanceIds(processInstanceIds);
  }

  @Override
  public UpdateProcessInstancesSuspensionStateBuilder byProcessInstanceQuery(ProcessInstanceQuery processInstanceQuery) {
    return new UpdateProcessInstancesSuspensionStateBuilderImpl(getCommandExecutor()).byProcessInstanceQuery(processInstanceQuery);
  }

  @Override
  public UpdateProcessInstancesSuspensionStateBuilder byHistoricProcessInstanceQuery(HistoricProcessInstanceQuery historicProcessInstanceQuery) {
    return new UpdateProcessInstancesSuspensionStateBuilderImpl(getCommandExecutor()).byHistoricProcessInstanceQuery(historicProcessInstanceQuery);
  }


  @Override
  public UpdateProcessInstanceSuspensionStateBuilderImpl byProcessInstanceId(String processInstanceId) {
    ensureNotNull("processInstanceId", processInstanceId);
    this.processInstanceId = processInstanceId;
    return this;
  }

  @Override
  public UpdateProcessInstanceSuspensionStateBuilderImpl byProcessDefinitionId(String processDefinitionId) {
    ensureNotNull("processDefinitionId", processDefinitionId);
    this.processDefinitionId = processDefinitionId;
    return this;
  }

  @Override
  public UpdateProcessInstanceSuspensionStateBuilderImpl byProcessDefinitionKey(String processDefinitionKey) {
    ensureNotNull("processDefinitionKey", processDefinitionKey);
    this.processDefinitionKey = processDefinitionKey;
    return this;
  }

  @Override
  public UpdateProcessInstanceSuspensionStateBuilderImpl processDefinitionWithoutTenantId() {
    this.processDefinitionTenantId = null;
    this.isProcessDefinitionTenantIdSet = true;
    return this;
  }

  @Override
  public UpdateProcessInstanceSuspensionStateBuilderImpl processDefinitionTenantId(String tenantId) {
    ensureNotNull("tenantId", tenantId);

    this.processDefinitionTenantId = tenantId;
    this.isProcessDefinitionTenantIdSet = true;
    return this;
  }

  @Override
  public void activate() {
    validateParameters();

    ActivateProcessInstanceCmd command = new ActivateProcessInstanceCmd(this);
    getCommandExecutor().execute(command);
  }

  @Override
  public void suspend() {
    validateParameters();

    SuspendProcessInstanceCmd command = new SuspendProcessInstanceCmd(this);
    getCommandExecutor().execute(command);
  }

  protected void validateParameters() {
    ensureOnlyOneNotNull("Need to specify either a process instance id, a process definition id or a process definition key.", processInstanceId, processDefinitionId, processDefinitionKey);

    if (isProcessDefinitionTenantIdSet && (processInstanceId != null || processDefinitionId != null)) {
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

  public @Nullable String getProcessInstanceId() {
    return processInstanceId;
  }

}
