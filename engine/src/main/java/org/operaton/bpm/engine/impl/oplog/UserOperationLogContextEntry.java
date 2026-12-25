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
package org.operaton.bpm.engine.impl.oplog;

import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.persistence.entity.PropertyChange;

/**
 * One op log context entry represents an operation on a set of entities of the same type (see entityType field).
 * It consist multiple {@link PropertyChange}s that end up as multiple history events.
 *
 * @author Thorben Lindhauer
 */
public @NullMarked class UserOperationLogContextEntry {

  protected @Nullable String deploymentId;
  protected @Nullable String processDefinitionId;
  protected @Nullable String processDefinitionKey;
  protected @Nullable String processInstanceId;
  protected @Nullable String executionId;
  protected @Nullable String caseDefinitionId;
  protected @Nullable String caseInstanceId;
  protected @Nullable String caseExecutionId;
  protected @Nullable String taskId;
  protected @Nullable String operationType;
  protected @Nullable String entityType;
  protected @Nullable List<PropertyChange> propertyChanges;
  protected @Nullable String jobDefinitionId;
  protected @Nullable String jobId;
  protected @Nullable String batchId;
  protected @Nullable String category;
  protected @Nullable String rootProcessInstanceId;
  protected @Nullable String externalTaskId;
  protected @Nullable String annotation;
  protected @Nullable String tenantId;

  public UserOperationLogContextEntry(@Nullable String operationType, @Nullable String entityType) {
    this.operationType = operationType;
    this.entityType = entityType;
  }

  public @Nullable String getDeploymentId() {
    return deploymentId;
  }

  public void setDeploymentId(@Nullable String deploymentId) {
    this.deploymentId = deploymentId;
  }

  public @Nullable String getProcessDefinitionId() {
    return processDefinitionId;
  }

  public void setProcessDefinitionId(@Nullable String processDefinitionId) {
    this.processDefinitionId = processDefinitionId;
  }

  public @Nullable String getProcessInstanceId() {
    return processInstanceId;
  }

  public void setProcessInstanceId(@Nullable String processInstanceId) {
    this.processInstanceId = processInstanceId;
  }

  public @Nullable String getExecutionId() {
    return executionId;
  }

  public void setExecutionId(@Nullable String executionId) {
    this.executionId = executionId;
  }

  public @Nullable String getCaseDefinitionId() {
    return caseDefinitionId;
  }

  public void setCaseDefinitionId(@Nullable String caseDefinitionId) {
    this.caseDefinitionId = caseDefinitionId;
  }

  public @Nullable String getCaseInstanceId() {
    return caseInstanceId;
  }

  public void setCaseInstanceId(@Nullable String caseInstanceId) {
    this.caseInstanceId = caseInstanceId;
  }

  public @Nullable String getCaseExecutionId() {
    return caseExecutionId;
  }

  public void setCaseExecutionId(@Nullable String caseExecutionId) {
    this.caseExecutionId = caseExecutionId;
  }

  public @Nullable String getTaskId() {
    return taskId;
  }

  public void setTaskId(@Nullable String taskId) {
    this.taskId = taskId;
  }

  public @Nullable String getOperationType() {
    return operationType;
  }

  public void setOperationType(@Nullable String operationType) {
    this.operationType = operationType;
  }

  public @Nullable String getEntityType() {
    return entityType;
  }

  public void setEntityType(@Nullable String entityType) {
    this.entityType = entityType;
  }

  public @Nullable List<PropertyChange> getPropertyChanges() {
    return propertyChanges;
  }

  public void setPropertyChanges(@Nullable List<PropertyChange> propertyChanges) {
    this.propertyChanges = propertyChanges;
  }

  public @Nullable String getProcessDefinitionKey() {
    return processDefinitionKey;
  }

  public void setProcessDefinitionKey(@Nullable String processDefinitionKey) {
    this.processDefinitionKey = processDefinitionKey;
  }

  public @Nullable String getJobDefinitionId() {
    return jobDefinitionId;
  }

  public void setJobDefinitionId(@Nullable String jobDefinitionId) {
    this.jobDefinitionId = jobDefinitionId;
  }

  public @Nullable String getJobId() {
    return jobId;
  }

  public void setJobId(@Nullable String jobId) {
    this.jobId = jobId;
  }

  public @Nullable String getBatchId() {
    return batchId;
  }

  public void setBatchId(@Nullable String batchId) {
    this.batchId = batchId;
  }

  public @Nullable String getCategory() {
    return category;
  }

  public void setCategory(@Nullable String category) {
    this.category = category;
  }

  public @Nullable String getRootProcessInstanceId() {
    return rootProcessInstanceId;
  }

  public void setRootProcessInstanceId(@Nullable String rootProcessInstanceId) {
    this.rootProcessInstanceId = rootProcessInstanceId;
  }

  public @Nullable String getExternalTaskId() {
    return externalTaskId;
  }

  public void setExternalTaskId(@Nullable String externalTaskId) {
    this.externalTaskId = externalTaskId;
  }

  public @Nullable String getAnnotation() {
    return annotation;
  }

  public void setAnnotation(@Nullable String annotation) {
    this.annotation = annotation;
  }

  public @Nullable String getTenantId() {
    return tenantId;
  }

  public void setTenantId(@Nullable String tenantId) {
    this.tenantId = tenantId;
  }
}
