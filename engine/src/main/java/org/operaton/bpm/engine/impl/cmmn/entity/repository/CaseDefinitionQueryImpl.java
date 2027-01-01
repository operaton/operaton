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
package org.operaton.bpm.engine.impl.cmmn.entity.repository;

import java.io.Serial;
import java.util.Collections;
import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.exception.NotValidException;
import org.operaton.bpm.engine.impl.AbstractQuery;
import org.operaton.bpm.engine.impl.Page;
import org.operaton.bpm.engine.impl.interceptor.CommandContext;
import org.operaton.bpm.engine.impl.interceptor.CommandExecutor;
import org.operaton.bpm.engine.impl.util.CompareUtil;
import org.operaton.bpm.engine.repository.CaseDefinition;
import org.operaton.bpm.engine.repository.CaseDefinitionQuery;

import static org.operaton.bpm.engine.impl.util.EnsureUtil.ensureNotNull;
import static org.operaton.bpm.engine.impl.util.EnsureUtil.ensurePositive;

/**
 * @author Roman Smirnov
 *
 */
public @NullMarked class CaseDefinitionQueryImpl extends AbstractQuery<CaseDefinitionQuery, CaseDefinition> implements CaseDefinitionQuery {

  @Serial private static final long serialVersionUID = 1L;

  protected @Nullable String id;
  protected String @Nullable[] ids;
  protected @Nullable String category;
  protected @Nullable String categoryLike;
  protected @Nullable String name;
  protected @Nullable String nameLike;
  protected @Nullable String deploymentId;
  protected @Nullable String key;
  protected @Nullable String keyLike;
  protected @Nullable String resourceName;
  protected @Nullable String resourceNameLike;
  protected @Nullable Integer version;
  protected boolean latest;

  protected boolean isTenantIdSet;
  protected String @Nullable[] tenantIds;
  protected boolean includeDefinitionsWithoutTenantId;

  public CaseDefinitionQueryImpl() {
  }

  public CaseDefinitionQueryImpl(CommandExecutor commandExecutor) {
    super(commandExecutor);
  }

  // Query parameter //////////////////////////////////////////////////////////////

  @Override
  public CaseDefinitionQuery caseDefinitionId(@Nullable String caseDefinitionId) {
    ensureNotNull(NotValidException.class, "caseDefinitionId", caseDefinitionId);
    this.id = caseDefinitionId;
    return this;
  }

  @Override
  public CaseDefinitionQuery caseDefinitionIdIn(String @Nullable... ids) {
    this.ids = ids;
    return this;
  }

  @Override
  public CaseDefinitionQuery caseDefinitionCategory(@Nullable String caseDefinitionCategory) {
    ensureNotNull(NotValidException.class, "category", caseDefinitionCategory);
    this.category = caseDefinitionCategory;
    return this;
  }

  @Override
  public CaseDefinitionQuery caseDefinitionCategoryLike(@Nullable String caseDefinitionCategoryLike) {
    ensureNotNull(NotValidException.class, "categoryLike", caseDefinitionCategoryLike);
    this.categoryLike = caseDefinitionCategoryLike;
    return this;
  }

  @Override
  public CaseDefinitionQuery caseDefinitionName(@Nullable String caseDefinitionName) {
    ensureNotNull(NotValidException.class, "name", caseDefinitionName);
    this.name = caseDefinitionName;
    return this;
  }

  @Override
  public CaseDefinitionQuery caseDefinitionNameLike(@Nullable String caseDefinitionNameLike) {
    ensureNotNull(NotValidException.class, "nameLike", caseDefinitionNameLike);
    this.nameLike = caseDefinitionNameLike;
    return this;
  }

  @Override
  public CaseDefinitionQuery caseDefinitionKey(@Nullable String caseDefinitionKey) {
    ensureNotNull(NotValidException.class, "key", caseDefinitionKey);
    this.key = caseDefinitionKey;
    return this;
  }

  @Override
  public CaseDefinitionQuery caseDefinitionKeyLike(@Nullable String caseDefinitionKeyLike) {
    ensureNotNull(NotValidException.class, "keyLike", caseDefinitionKeyLike);
    this.keyLike = caseDefinitionKeyLike;
    return this;
  }

  @Override
  public CaseDefinitionQuery deploymentId(@Nullable String deploymentId) {
    ensureNotNull(NotValidException.class, "deploymentId", deploymentId);
    this.deploymentId = deploymentId;
    return this;
  }

  @Override
  public CaseDefinitionQuery caseDefinitionVersion(@Nullable Integer caseDefinitionVersion) {
    ensureNotNull(NotValidException.class, "version", caseDefinitionVersion);
    ensurePositive(NotValidException.class, "version", caseDefinitionVersion.longValue());
    this.version = caseDefinitionVersion;
    return this;
  }

  @Override
  public CaseDefinitionQuery latestVersion() {
    this.latest = true;
    return this;
  }

  @Override
  public CaseDefinitionQuery caseDefinitionResourceName(@Nullable String resourceName) {
    ensureNotNull(NotValidException.class, "resourceName", resourceName);
    this.resourceName = resourceName;
    return this;
  }

  @Override
  public CaseDefinitionQuery caseDefinitionResourceNameLike(@Nullable String resourceNameLike) {
    ensureNotNull(NotValidException.class, "resourceNameLike", resourceNameLike);
    this.resourceNameLike = resourceNameLike;
    return this;
  }

  @Override
  public CaseDefinitionQuery tenantIdIn(String @Nullable... tenantIds) {
    ensureNotNull("tenantIds", (Object[]) tenantIds);
    this.tenantIds = tenantIds;
    isTenantIdSet = true;
    return this;
  }

  @Override
  public CaseDefinitionQuery withoutTenantId() {
    isTenantIdSet = true;
    this.tenantIds = null;
    return this;
  }

  @Override
  public CaseDefinitionQuery includeCaseDefinitionsWithoutTenantId() {
    this.includeDefinitionsWithoutTenantId  = true;
    return this;
  }

  @Override
  public CaseDefinitionQuery orderByCaseDefinitionCategory() {
    orderBy(CaseDefinitionQueryProperty.CASE_DEFINITION_CATEGORY);
    return this;
  }

  @Override
  public CaseDefinitionQuery orderByCaseDefinitionKey() {
    orderBy(CaseDefinitionQueryProperty.CASE_DEFINITION_KEY);
    return this;
  }

  @Override
  public CaseDefinitionQuery orderByCaseDefinitionId() {
    orderBy(CaseDefinitionQueryProperty.CASE_DEFINITION_ID);
    return this;
  }

  @Override
  public CaseDefinitionQuery orderByCaseDefinitionVersion() {
    orderBy(CaseDefinitionQueryProperty.CASE_DEFINITION_VERSION);
    return this;
  }

  @Override
  public CaseDefinitionQuery orderByCaseDefinitionName() {
    orderBy(CaseDefinitionQueryProperty.CASE_DEFINITION_NAME);
    return this;
  }

  @Override
  public CaseDefinitionQuery orderByDeploymentId() {
    orderBy(CaseDefinitionQueryProperty.DEPLOYMENT_ID);
    return this;
  }

  @Override
  public CaseDefinitionQuery orderByTenantId() {
    return orderBy(CaseDefinitionQueryProperty.TENANT_ID);
  }

  @Override
  protected boolean hasExcludingConditions() {
    return super.hasExcludingConditions() || CompareUtil.elementIsNotContainedInArray(id, ids);
  }

  //results ////////////////////////////////////////////

  @Override
  public long executeCount(CommandContext commandContext) {
    if (isCmmnEnabled(commandContext)) {
      checkQueryOk();
      return commandContext
              .getCaseDefinitionManager()
              .findCaseDefinitionCountByQueryCriteria(this);
    }
    return 0;
  }

  @Override
  public List<CaseDefinition> executeList(CommandContext commandContext, @Nullable Page page) {
    if (isCmmnEnabled(commandContext)) {
      checkQueryOk();
      return commandContext
              .getCaseDefinitionManager()
              .findCaseDefinitionsByQueryCriteria(this, page);
    }
    return Collections.emptyList();
  }

  @Override
  public void checkQueryOk() {
    super.checkQueryOk();

    // latest() makes only sense when used with key() or keyLike()
    if (latest && ( (id != null) || (name != null) || (nameLike != null) || (version != null) || (deploymentId != null) ) ){
      throw new NotValidException("Calling latest() can only be used in combination with key(String) and keyLike(String)");
    }
  }

  private boolean isCmmnEnabled(CommandContext commandContext) {
    return commandContext
            .getProcessEngineConfiguration()
            .isCmmnEnabled();
  }
  // getters ////////////////////////////////////////////

  public @Nullable String getId() {
    return id;
  }

  public String @Nullable[] getIds() {
    return ids;
  }

  public @Nullable String getCategory() {
    return category;
  }

  public @Nullable String getCategoryLike() {
    return categoryLike;
  }

  public @Nullable String getName() {
    return name;
  }

  public @Nullable String getNameLike() {
    return nameLike;
  }

  public @Nullable String getDeploymentId() {
    return deploymentId;
  }

  public @Nullable String getKey() {
    return key;
  }

  public @Nullable String getKeyLike() {
    return keyLike;
  }

  public @Nullable String getResourceName() {
    return resourceName;
  }

  public @Nullable String getResourceNameLike() {
    return resourceNameLike;
  }

  public @Nullable Integer getVersion() {
    return version;
  }

  public boolean isLatest() {
    return latest;
  }

}
