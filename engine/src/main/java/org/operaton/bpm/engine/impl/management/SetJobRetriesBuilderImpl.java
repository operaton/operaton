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
import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.ProcessEngineLogger;
import org.operaton.bpm.engine.impl.cmd.CommandLogger;
import org.operaton.bpm.engine.impl.cmd.SetJobRetriesCmd;
import org.operaton.bpm.engine.impl.interceptor.CommandExecutor;
import org.operaton.bpm.engine.management.SetJobRetriesBuilder;

import static org.operaton.bpm.engine.impl.util.EnsureUtil.ensureNotEmpty;
import static org.operaton.bpm.engine.impl.util.EnsureUtil.ensureNotNull;

public @NullMarked class SetJobRetriesBuilderImpl implements SetJobRetriesBuilder {

  protected static final CommandLogger LOG = ProcessEngineLogger.CMD_LOGGER;

  protected final CommandExecutor commandExecutor;

  protected @Nullable String jobId;
  protected @Nullable List<String> jobIds;
  protected @Nullable String jobDefinitionId;
  protected Integer retries;
  protected @Nullable Date dueDate;

  protected boolean isDueDateSet;
  boolean byJobId;
  boolean byJobIds;
  boolean byJobDefinitionId;

  public SetJobRetriesBuilderImpl(CommandExecutor commandExecutor, int retries) {
    this.commandExecutor = commandExecutor;
    this.retries = retries;
  }

  @Override
  public SetJobRetriesBuilder jobId(@Nullable String jobId) {
    this.jobId = jobId;
    byJobId = true;
    return this;
  }

  @Override
  public SetJobRetriesBuilder jobIds(@Nullable List<String> jobIds) {
    this.jobIds = jobIds;
    byJobIds = true;
    return this;
  }

  @Override
  public SetJobRetriesBuilder jobDefinitionId(@Nullable String jobDefinitionId) {
    this.jobDefinitionId = jobDefinitionId;
    byJobDefinitionId = true;
    return this;
  }

  @Override
  public SetJobRetriesBuilder dueDate(@Nullable Date dueDate) {
    isDueDateSet = true;
    this.dueDate = dueDate;
    return this;
  }

  @Override
  public void execute() {
    validateParameters();

    if (byJobId || byJobDefinitionId) {
      commandExecutor.execute(new SetJobRetriesCmd(jobId, jobDefinitionId, retries, dueDate, isDueDateSet));
    } else if (byJobIds) {
      commandExecutor.execute(new SetJobRetriesCmd(jobIds, retries, dueDate, isDueDateSet));
    }

  }

  protected void validateParameters() {
    ensureNotNull("commandExecutor", commandExecutor);
    ensureNotNull("retries", retries);
    if (retries < 0) {
      throw LOG.exceptionJobRetriesMustNotBeNegative(retries);
    }

    if (!(byJobId ^ byJobIds ^ byJobDefinitionId)) {
      // more than one or no method specified
      throw LOG.exceptionSettingJobRetriesJobsNotSpecifiedCorrectly();
    }

    if(byJobId || byJobDefinitionId) {
      if ((jobId == null || jobId.isEmpty()) && (jobDefinitionId == null || jobDefinitionId.isEmpty())) {
        throw LOG.exceptionSettingJobRetriesJobsNotSpecifiedCorrectly();
      }
    } else if(byJobIds) {
      ensureNotEmpty("job ids", jobIds);
    }

  }
}
