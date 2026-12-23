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
package org.operaton.bpm.engine.impl.incident;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.runtime.Incident;

/**
 * The context of an {@link Incident}.
 */
public @NullMarked class IncidentContext {

  protected @Nullable String processDefinitionId;
  protected @Nullable String activityId;
  protected @Nullable String executionId;
  protected @Nullable String configuration;
  protected @Nullable String tenantId;
  protected @Nullable String jobDefinitionId;
  protected @Nullable String historyConfiguration;
  protected @Nullable String failedActivityId;

  public IncidentContext() {}

  public IncidentContext(Incident incident) {
    this.processDefinitionId = incident.getProcessDefinitionId();
    this.activityId = incident.getActivityId();
    this.executionId = incident.getExecutionId();
    this.configuration = incident.getConfiguration();
    this.tenantId = incident.getTenantId();
    this.jobDefinitionId = incident.getJobDefinitionId();
  }

  public @Nullable String getProcessDefinitionId() {
    return processDefinitionId;
  }

  public void setProcessDefinitionId(@Nullable String processDefinitionId) {
    this.processDefinitionId = processDefinitionId;
  }

  public @Nullable String getActivityId() {
    return activityId;
  }

  public void setActivityId(@Nullable String activityId) {
    this.activityId = activityId;
  }

  public @Nullable String getExecutionId() {
    return executionId;
  }

  public void setExecutionId(@Nullable String executionId) {
    this.executionId = executionId;
  }

  public @Nullable String getConfiguration() {
    return configuration;
  }

  public void setConfiguration(@Nullable String configuration) {
    this.configuration = configuration;
  }

  public @Nullable String getTenantId() {
    return tenantId;
  }

  public void setTenantId(@Nullable String tenantId) {
    this.tenantId = tenantId;
  }

  public @Nullable String getJobDefinitionId() {
    return jobDefinitionId;
  }

  public void setJobDefinitionId(@Nullable String jobDefinitionId) {
    this.jobDefinitionId = jobDefinitionId;
  }

  public @Nullable String getHistoryConfiguration() {
    return historyConfiguration;
  }

  public void setHistoryConfiguration(@Nullable String historicConfiguration) {
    this.historyConfiguration = historicConfiguration;
  }

  public @Nullable String getFailedActivityId() {
    return failedActivityId;
  }

  public void setFailedActivityId(@Nullable String failedActivityId) {
    this.failedActivityId = failedActivityId;
  }

}
