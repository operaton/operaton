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

import java.util.Map;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.MessageCorrelationBuilderImpl;

import static java.util.Collections.emptyMap;

public @NullMarked class CorrelationSet {

  protected final @Nullable String businessKey;
  protected final @Nullable Map<String, Object> correlationKeys;
  protected final @Nullable Map<String, Object> localCorrelationKeys;
  protected final @Nullable String processInstanceId;
  protected final @Nullable String processDefinitionId;
  protected final @Nullable String tenantId;
  protected final boolean isTenantIdSet;
  protected final boolean isExecutionsOnly;

  public CorrelationSet(MessageCorrelationBuilderImpl builder) {
    this.businessKey = builder.getBusinessKey();
    this.processInstanceId = builder.getProcessInstanceId();
    this.correlationKeys = builder.getCorrelationProcessInstanceVariables();
    this.localCorrelationKeys = builder.getCorrelationLocalVariables();
    this.processDefinitionId = builder.getProcessDefinitionId();
    this.tenantId = builder.getTenantId();
    this.isTenantIdSet = builder.isTenantIdSet();
    this.isExecutionsOnly = builder.isExecutionsOnly();
  }

  public @Nullable String getBusinessKey() {
    return businessKey;
  }

  public Map<String, Object> getCorrelationKeys() {
    return correlationKeys != null ? correlationKeys : emptyMap();
  }

  public Map<String, Object> getLocalCorrelationKeys() {
    return localCorrelationKeys != null ? localCorrelationKeys : emptyMap();
  }

  public @Nullable String getProcessInstanceId() {
    return processInstanceId;
  }

  public @Nullable String getProcessDefinitionId() {
    return processDefinitionId;
  }

  public @Nullable String getTenantId() {
    return tenantId;
  }

  public boolean isTenantIdSet() {
    return isTenantIdSet;
  }

  public boolean isExecutionsOnly() {
    return isExecutionsOnly;
  }

  @Override
  public String toString() {
    return "CorrelationSet [businessKey=" + businessKey + ", processInstanceId=" + processInstanceId + ", processDefinitionId=" + processDefinitionId
        + ", correlationKeys=" + correlationKeys + ", localCorrelationKeys=" + localCorrelationKeys + ", tenantId=" + tenantId +
        ", isTenantIdSet=" + isTenantIdSet + ", isExecutionsOnly=" + isExecutionsOnly + "]";
  }

}
