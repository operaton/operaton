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
package org.operaton.bpm.engine.impl.dmn.entity.repository;

import java.io.Serial;
import java.io.Serializable;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.dmn.engine.impl.DmnDecisionRequirementsGraphImpl;
import org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.operaton.bpm.engine.impl.context.Context;
import org.operaton.bpm.engine.impl.db.DbEntity;
import org.operaton.bpm.engine.impl.db.HasDbRevision;
import org.operaton.bpm.engine.impl.interceptor.CommandContext;
import org.operaton.bpm.engine.impl.persistence.deploy.cache.DeploymentCache;
import org.operaton.bpm.engine.impl.repository.ResourceDefinitionEntity;
import org.operaton.bpm.engine.repository.DecisionRequirementsDefinition;

public @NullMarked class DecisionRequirementsDefinitionEntity extends DmnDecisionRequirementsGraphImpl implements DecisionRequirementsDefinition, ResourceDefinitionEntity<DecisionRequirementsDefinitionEntity>, DbEntity, HasDbRevision, Serializable {

  @Serial private static final long serialVersionUID = 1L;

  protected @Nullable String id;
  protected int revision = 1;
  protected @Nullable String category;
  protected int version;
  protected @Nullable String deploymentId;
  protected @Nullable String resourceName;
  protected @Nullable String diagramResourceName;
  protected @Nullable String tenantId;

  // firstVersion is true, when version == 1 or when
  // this definition does not have any previous definitions
  protected boolean firstVersion;
  protected @Nullable String previousDecisionRequirementsDefinitionId;

  @Override
  public @Nullable String getId() {
    return id;
  }

  @Override
  public @Nullable String getCategory() {
    return category;
  }

  @Override
  public @Nullable String getName() {
    return name;
  }

  @Override
  public @Nullable String getKey() {
    return key;
  }

  @Override
  public int getVersion() {
    return version;
  }

  @Override
  public @Nullable String getResourceName() {
    return resourceName;
  }

  @Override
  public @Nullable String getDeploymentId() {
    return deploymentId;
  }

  @Override
  public @Nullable String getDiagramResourceName() {
    return diagramResourceName;
  }

  @Override
  public @Nullable String getTenantId() {
    return tenantId;
  }

  @Override
  public @Nullable Integer getHistoryTimeToLive() {
    return null;
  }

  @Override
  public void setRevision(int revision) {
    this.revision = revision;
  }

  @Override
  public int getRevision() {
    return revision;
  }

  @Override
  public int getRevisionNext() {
    return revision + 1;
  }

  @Override
  public Object getPersistentState() {
    return DecisionRequirementsDefinitionEntity.class;
  }

  @Override
  public void setId(String id) {
    this.id = id;
  }

  @Override
  public void setCategory(@Nullable String category) {
    this.category = category;
  }

  @Override
  public void setName(@Nullable String name) {
    this.name = name;
  }

  @Override
  public void setKey(@Nullable String key) {
    this.key = key;
  }

  @Override
  public void setVersion(int version) {
    this.version = version;
  }

  @Override
  public void setResourceName(@Nullable String resourceName) {
    this.resourceName = resourceName;
  }

  @Override
  public void setDeploymentId(@Nullable String deploymentId) {
    this.deploymentId = deploymentId;
  }

  @Override
  public void setDiagramResourceName(@Nullable String diagramResourceName) {
    this.diagramResourceName = diagramResourceName;
  }

  @Override
  public void setTenantId(@Nullable String tenantId) {
    this.tenantId = tenantId;
  }

  @Override
  public @Nullable ResourceDefinitionEntity getPreviousDefinition() {
    DecisionRequirementsDefinitionEntity previousDecisionDefinition = null;

    String previousDecisionDefinitionId = getPreviousDecisionRequirementsDefinitionId();
    if (previousDecisionDefinitionId != null) {

      previousDecisionDefinition = loadDecisionRequirementsDefinition(previousDecisionDefinitionId);

      if (previousDecisionDefinition == null) {
        resetPreviousDecisionRequirementsDefinitionId();
        previousDecisionDefinitionId = getPreviousDecisionRequirementsDefinitionId();

        if (previousDecisionDefinitionId != null) {
          previousDecisionDefinition = loadDecisionRequirementsDefinition(previousDecisionDefinitionId);
        }
      }
    }

    return previousDecisionDefinition;
  }

  @Override
  public void updateModifiableFieldsFromEntity(DecisionRequirementsDefinitionEntity updatingDefinition) {
    // nothing to do
  }

  /**
   * Returns the cached version if exists; does not update the entity from the database in that case
   */
  protected @Nullable DecisionRequirementsDefinitionEntity loadDecisionRequirementsDefinition(String decisionRequirementsDefinitionId) {
    ProcessEngineConfigurationImpl configuration = Context.getProcessEngineConfiguration();
    DeploymentCache deploymentCache = configuration.getDeploymentCache();

    DecisionRequirementsDefinitionEntity decisionRequirementsDefinition = deploymentCache.findDecisionRequirementsDefinitionFromCache(decisionRequirementsDefinitionId);

    if (decisionRequirementsDefinition == null) {
      CommandContext commandContext = Context.getCommandContext();
      DecisionRequirementsDefinitionManager manager = commandContext.getDecisionRequirementsDefinitionManager();
      decisionRequirementsDefinition = manager.findDecisionRequirementsDefinitionById(decisionRequirementsDefinitionId);

      if (decisionRequirementsDefinition != null) {
        decisionRequirementsDefinition = deploymentCache.resolveDecisionRequirementsDefinition(decisionRequirementsDefinition);
      }
    }

    return decisionRequirementsDefinition;
  }

  public @Nullable String getPreviousDecisionRequirementsDefinitionId() {
    ensurePreviousDecisionRequirementsDefinitionIdInitialized();
    return previousDecisionRequirementsDefinitionId;
  }

  public void setPreviousDecisionDefinitionId(@Nullable String previousDecisionDefinitionId) {
    this.previousDecisionRequirementsDefinitionId = previousDecisionDefinitionId;
  }

  protected void resetPreviousDecisionRequirementsDefinitionId() {
    previousDecisionRequirementsDefinitionId = null;
    ensurePreviousDecisionRequirementsDefinitionIdInitialized();
  }

  protected void ensurePreviousDecisionRequirementsDefinitionIdInitialized() {
    if (previousDecisionRequirementsDefinitionId == null && !firstVersion) {
      previousDecisionRequirementsDefinitionId = Context
          .getCommandContext()
          .getDecisionRequirementsDefinitionManager()
          .findPreviousDecisionRequirementsDefinitionId(key, version, tenantId);

      if (previousDecisionRequirementsDefinitionId == null) {
        firstVersion = true;
      }
    }
  }

  @Override
  public void setHistoryTimeToLive(@Nullable Integer historyTimeToLive) {
    throw new UnsupportedOperationException();
  }

  @Override
  public String toString() {
    return "DecisionRequirementsDefinitionEntity [id=%s, revision=%d, name=%s, category=%s, key=%s, version=%d, deploymentId=%s, tenantId=%s]"
        .formatted(id, revision, name, category, key, version, deploymentId, tenantId);
  }

}
