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
package org.operaton.bpm.engine.impl.persistence.entity;

import java.util.*;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.delegate.Expression;
import org.operaton.bpm.engine.impl.ProcessEngineLogger;
import org.operaton.bpm.engine.impl.bpmn.parser.BpmnParse;
import org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.operaton.bpm.engine.impl.context.Context;
import org.operaton.bpm.engine.impl.db.DbEntity;
import org.operaton.bpm.engine.impl.db.EnginePersistenceLogger;
import org.operaton.bpm.engine.impl.db.HasDbRevision;
import org.operaton.bpm.engine.impl.form.FormDefinition;
import org.operaton.bpm.engine.impl.form.handler.StartFormHandler;
import org.operaton.bpm.engine.impl.interceptor.CommandContext;
import org.operaton.bpm.engine.impl.persistence.deploy.cache.DeploymentCache;
import org.operaton.bpm.engine.impl.pvm.process.ActivityImpl;
import org.operaton.bpm.engine.impl.pvm.process.ProcessDefinitionImpl;
import org.operaton.bpm.engine.impl.pvm.runtime.PvmExecutionImpl;
import org.operaton.bpm.engine.impl.repository.ResourceDefinitionEntity;
import org.operaton.bpm.engine.impl.task.TaskDefinition;
import org.operaton.bpm.engine.repository.ProcessDefinition;
import org.operaton.bpm.engine.task.IdentityLinkType;

/**
 * @author Tom Baeyens
 * @author Daniel Meyer
 */
@SuppressWarnings("unused")
public @NullMarked class ProcessDefinitionEntity extends ProcessDefinitionImpl implements ProcessDefinition, ResourceDefinitionEntity<ProcessDefinitionEntity>, DbEntity, HasDbRevision {
  protected static final EnginePersistenceLogger LOG = ProcessEngineLogger.PERSISTENCE_LOGGER;

  protected @Nullable String key;
  protected int revision = 1;
  protected int version;
  protected @Nullable String category;
  protected @Nullable String deploymentId;
  protected @Nullable String resourceName;
  protected @Nullable Integer historyLevel;
  protected transient @Nullable StartFormHandler startFormHandler;
  protected transient @Nullable FormDefinition startFormDefinition;
  protected @Nullable String diagramResourceName;
  protected boolean isGraphicalNotationDefined;
  protected transient @Nullable Map<String, TaskDefinition> taskDefinitions;
  protected boolean hasStartFormKey;
  protected int suspensionState = SuspensionState.ACTIVE.getStateCode();
  protected @Nullable String tenantId;
  protected @Nullable String versionTag;
  protected @Nullable Integer historyTimeToLive;
  protected boolean isIdentityLinksInitialized;
  protected transient List<IdentityLinkEntity> definitionIdentityLinkEntities = new ArrayList<>();
  protected transient @Nullable Set<Expression> candidateStarterUserIdExpressions = new HashSet<>();
  protected transient @Nullable Set<Expression> candidateStarterGroupIdExpressions = new HashSet<>();
  protected boolean isStartableInTasklist;

  // firstVersion is true, when version == 1 or when
  // this definition does not have any previous definitions
  protected boolean firstVersion;
  protected @Nullable String previousProcessDefinitionId;

  public ProcessDefinitionEntity() {
    super(null);
  }

  protected void ensureNotSuspended() {
    if (isSuspended()) {
      throw LOG.suspendedEntityException("Process Definition", id);
    }
  }

  @Override
  public ExecutionEntity createProcessInstance() {
    return (ExecutionEntity) super.createProcessInstance();
  }

  @Override
  public ExecutionEntity createProcessInstance(@Nullable String businessKey) {
    return (ExecutionEntity) super.createProcessInstance(businessKey);
  }

  @Override
  public ExecutionEntity createProcessInstance(@Nullable String businessKey, @Nullable String caseInstanceId) {
    return (ExecutionEntity) super.createProcessInstance(businessKey, caseInstanceId);
  }

  @Override
  public ExecutionEntity createProcessInstance(@Nullable String businessKey, @Nullable ActivityImpl initial) {
    return (ExecutionEntity) super.createProcessInstance(businessKey, initial);
  }

  @Override
  protected PvmExecutionImpl newProcessInstance() {
    ExecutionEntity newExecution = ExecutionEntity.createNewExecution();

    if(tenantId != null) {
      newExecution.setTenantId(tenantId);
    }

    return newExecution;
  }

  @Override
  public ExecutionEntity createProcessInstance(@Nullable String businessKey, @Nullable String caseInstanceId, @Nullable ActivityImpl initial) {
    ensureNotSuspended();

    ExecutionEntity processInstance = (ExecutionEntity) createProcessInstanceForInitial(initial);

    processInstance.setProcessDefinition(processDefinition);

    // Do not initialize variable map (let it happen lazily)

    // reset the process instance in order to have the db-generated process instance id available
    processInstance.setProcessInstance(processInstance);

    // initialize business key
    if (businessKey != null) {
      processInstance.setBusinessKey(businessKey);
    }

    // initialize case instance id
    if (caseInstanceId != null) {
      processInstance.setCaseInstanceId(caseInstanceId);
    }

    if(tenantId != null) {
      processInstance.setTenantId(tenantId);
    }

    return processInstance;
  }

  @SuppressWarnings("UnusedReturnValue")
  public IdentityLinkEntity addIdentityLink(String userId, String groupId) {
    IdentityLinkEntity identityLinkEntity = IdentityLinkEntity.newIdentityLink();
    getIdentityLinks().add(identityLinkEntity);
    identityLinkEntity.setProcessDef(this);
    identityLinkEntity.setUserId(userId);
    identityLinkEntity.setGroupId(groupId);
    identityLinkEntity.setType(IdentityLinkType.CANDIDATE);
    identityLinkEntity.setTenantId(getTenantId());
    identityLinkEntity.insert();
    return identityLinkEntity;
  }

  public void deleteIdentityLink(String userId, String groupId) {
    List<IdentityLinkEntity> identityLinks = Context
      .getCommandContext()
      .getIdentityLinkManager()
      .findIdentityLinkByProcessDefinitionUserAndGroup(id, userId, groupId);

    for (IdentityLinkEntity identityLink: identityLinks) {
      identityLink.delete();
    }
  }

  public List<IdentityLinkEntity> getIdentityLinks() {
    if (!isIdentityLinksInitialized) {
      definitionIdentityLinkEntities = Context
        .getCommandContext()
        .getIdentityLinkManager()
        .findIdentityLinksByProcessDefinitionId(id);
      isIdentityLinksInitialized = true;
    }

    return definitionIdentityLinkEntities;
  }

  @Override
  public String toString() {
    return "ProcessDefinitionEntity[%s]".formatted(id);
  }

  /**
   * Updates all modifiable fields from another process definition entity.
   */
  @Override
  public void updateModifiableFieldsFromEntity(ProcessDefinitionEntity updatingProcessDefinition) {
    if (Objects.equals(this.key, updatingProcessDefinition.key) && Objects.equals(this.deploymentId, updatingProcessDefinition.deploymentId)) {
      this.revision = updatingProcessDefinition.revision;
      this.suspensionState = updatingProcessDefinition.suspensionState;
      this.historyTimeToLive = updatingProcessDefinition.historyTimeToLive;
    }
    else {
      LOG.logUpdateUnrelatedProcessDefinitionEntity(this.key, updatingProcessDefinition.key, this.deploymentId, updatingProcessDefinition.deploymentId);
    }
  }

  // previous process definition //////////////////////////////////////////////

  @Override
  public @Nullable ProcessDefinitionEntity getPreviousDefinition() {
    ProcessDefinitionEntity previousProcessDefinition = null;

    String previousProcessDefId = getPreviousProcessDefinitionId();
    if (previousProcessDefId != null) {

      previousProcessDefinition = loadProcessDefinition(previousProcessDefId);

      if (previousProcessDefinition == null) {
        resetPreviousProcessDefinitionId();
        previousProcessDefId = getPreviousProcessDefinitionId();

        if (previousProcessDefId != null) {
          previousProcessDefinition = loadProcessDefinition(previousProcessDefId);
        }
      }
    }

    return previousProcessDefinition;
  }

  /**
   * Returns the cached version if exists; does not update the entity from the database in that case
   */
  protected @Nullable ProcessDefinitionEntity loadProcessDefinition(String processDefinitionId) {
    ProcessEngineConfigurationImpl configuration = Context.getProcessEngineConfiguration();
    DeploymentCache deploymentCache = configuration.getDeploymentCache();

    ProcessDefinitionEntity processDefinition = deploymentCache.findProcessDefinitionFromCache(processDefinitionId);

    if (processDefinition == null) {
      CommandContext commandContext = Context.getCommandContext();
      ProcessDefinitionManager processDefinitionManager = commandContext.getProcessDefinitionManager();
      processDefinition = processDefinitionManager.findLatestProcessDefinitionById(processDefinitionId);

      if (processDefinition != null) {
        processDefinition = deploymentCache.resolveProcessDefinition(processDefinition);
      }
    }

    return processDefinition;

  }

  public @Nullable String getPreviousProcessDefinitionId() {
    ensurePreviousProcessDefinitionIdInitialized();
    return previousProcessDefinitionId;
  }

  protected void resetPreviousProcessDefinitionId() {
    previousProcessDefinitionId = null;
    ensurePreviousProcessDefinitionIdInitialized();
  }

  protected void setPreviousProcessDefinitionId(@Nullable String previousProcessDefinitionId) {
    this.previousProcessDefinitionId = previousProcessDefinitionId;
  }

  protected void ensurePreviousProcessDefinitionIdInitialized() {
    if (previousProcessDefinitionId == null && !firstVersion) {
      previousProcessDefinitionId = Context
          .getCommandContext()
          .getProcessDefinitionManager()
          .findPreviousProcessDefinitionId(key, version, tenantId);

      if (previousProcessDefinitionId == null) {
        firstVersion = true;
      }
    }
  }

  // getters and setters //////////////////////////////////////////////////////

  @Override
  public Object getPersistentState() {
    Map<String, Object> persistentState = new HashMap<>();
    persistentState.put("suspensionState", this.suspensionState);
    persistentState.put("historyTimeToLive", this.historyTimeToLive);
    return persistentState;
  }

  @Override
  public @Nullable String getKey() {
    return key;
  }

  @Override
  public void setKey(String key) {
    this.key = key;
  }

  @Override
  public @Nullable String getDescription() {
    return (String) getProperty(BpmnParse.PROPERTYNAME_DOCUMENTATION);
  }

  @Override
  public @Nullable String getDeploymentId() {
    return deploymentId;
  }

  @Override
  public void setDeploymentId(@Nullable String deploymentId) {
    this.deploymentId = deploymentId;
  }

  @Override
  public int getVersion() {
    return version;
  }

  @Override
  public void setVersion(int version) {
    this.version = version;
    firstVersion = this.version == 1;
  }

  @Override
  public void setId(String id) {
    this.id = id;
  }

  @Override
  public @Nullable String getResourceName() {
    return resourceName;
  }

  @Override
  public void setResourceName(@Nullable String resourceName) {
    this.resourceName = resourceName;
  }

  public @Nullable Integer getHistoryLevel() {
    return historyLevel;
  }

  public void setHistoryLevel(@Nullable Integer historyLevel) {
    this.historyLevel = historyLevel;
  }

  public @Nullable StartFormHandler getStartFormHandler() {
    return startFormHandler;
  }

  public void setStartFormHandler(@Nullable StartFormHandler startFormHandler) {
    this.startFormHandler = startFormHandler;
  }

  public @Nullable FormDefinition getStartFormDefinition() {
    return startFormDefinition;
  }

  public void setStartFormDefinition(@Nullable FormDefinition startFormDefinition) {
    this.startFormDefinition = startFormDefinition;
  }

  public @Nullable Map<String, TaskDefinition> getTaskDefinitions() {
    return taskDefinitions;
  }

  public void setTaskDefinitions(@Nullable Map<String, TaskDefinition> taskDefinitions) {
    this.taskDefinitions = taskDefinitions;
  }

  @Override
  public @Nullable String getCategory() {
    return category;
  }

  @Override
  public void setCategory(@Nullable String category) {
    this.category = category;
  }

  @Override
  public @Nullable String getDiagramResourceName() {
    return diagramResourceName;
  }

  @Override
  public void setDiagramResourceName(@Nullable String diagramResourceName) {
    this.diagramResourceName = diagramResourceName;
  }

  @Override
  public boolean hasStartFormKey() {
    return hasStartFormKey;
  }

  public boolean getHasStartFormKey() {
    return hasStartFormKey;
  }

  public void setStartFormKey(boolean hasStartFormKey) {
    this.hasStartFormKey = hasStartFormKey;
  }

  public void setHasStartFormKey(boolean hasStartFormKey) {
    this.hasStartFormKey = hasStartFormKey;
  }

  public boolean isGraphicalNotationDefined() {
    return isGraphicalNotationDefined;
  }

  public void setGraphicalNotationDefined(boolean isGraphicalNotationDefined) {
    this.isGraphicalNotationDefined = isGraphicalNotationDefined;
  }

  @Override
  public int getRevision() {
    return revision;
  }

  @Override
  public void setRevision(int revision) {
    this.revision = revision;
  }

  @Override
  public int getRevisionNext() {
    return revision+1;
  }

  public int getSuspensionState() {
    return suspensionState;
  }

  public void setSuspensionState(int suspensionState) {
    this.suspensionState = suspensionState;
  }

  @Override
  public boolean isSuspended() {
    return suspensionState == SuspensionState.SUSPENDED.getStateCode();
  }

  public Set<Expression> getCandidateStarterUserIdExpressions() {
    return candidateStarterUserIdExpressions != null ? candidateStarterUserIdExpressions : Collections.emptySet();
  }

  public void addCandidateStarterUserIdExpression(Expression userId) {
    if (candidateStarterUserIdExpressions == null) {
      candidateStarterUserIdExpressions = new HashSet<>();
    }
    candidateStarterUserIdExpressions.add(userId);
  }

  public Set<Expression> getCandidateStarterGroupIdExpressions() {
    return candidateStarterGroupIdExpressions != null ? candidateStarterGroupIdExpressions : Collections.emptySet();
  }

  public void addCandidateStarterGroupIdExpression(Expression groupId) {
    if (candidateStarterGroupIdExpressions == null) {
      candidateStarterGroupIdExpressions = new HashSet<>();
    }
    candidateStarterGroupIdExpressions.add(groupId);
  }

  @Override
  public @Nullable String getTenantId() {
    return tenantId;
  }

  @Override
  public void setTenantId(@Nullable String tenantId) {
    this.tenantId = tenantId;
  }

  @Override
  public @Nullable String getVersionTag() {
    return versionTag;
  }

  public void setVersionTag(@Nullable String versionTag) {
    this.versionTag = versionTag;
  }

  @Override
  public @Nullable Integer getHistoryTimeToLive() {
    return historyTimeToLive;
  }

  @Override
  public void setHistoryTimeToLive(@Nullable Integer historyTimeToLive) {
    this.historyTimeToLive = historyTimeToLive;
  }

  @Override
  public boolean isStartableInTasklist() {
    return isStartableInTasklist;
  }

  public void setStartableInTasklist(boolean isStartableInTasklist) {
    this.isStartableInTasklist = isStartableInTasklist;
  }
}
