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
package org.operaton.bpm.engine.impl.cmmn.handler;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.cmmn.model.CmmnActivity;
import org.operaton.bpm.engine.impl.cmmn.model.CmmnCaseDefinition;
import org.operaton.bpm.engine.impl.core.handler.HandlerContext;
import org.operaton.bpm.engine.impl.el.ExpressionManager;
import org.operaton.bpm.engine.repository.Deployment;
import org.operaton.bpm.model.cmmn.CmmnModelInstance;

/**
 * <p>This context contains necessary information (like caseDefinition)
 * to be accessed by a {@link CmmnHandlerContext}.</p>
 *
 * @author Roman Smirnov
 *
 */
public @NullMarked class CmmnHandlerContext implements HandlerContext {

  protected @Nullable ExpressionManager expressionManager;
  protected @Nullable CmmnCaseDefinition caseDefinition;
  protected @Nullable CmmnModelInstance model;
  protected @Nullable CmmnActivity parent;
  protected @Nullable Deployment deployment;

  public @Nullable CmmnModelInstance getModel() {
    return model;
  }

  public void setModel(@Nullable CmmnModelInstance model) {
    this.model = model;
  }

  public @Nullable CmmnCaseDefinition getCaseDefinition() {
    return caseDefinition;
  }

  public void setCaseDefinition(@Nullable CmmnCaseDefinition caseDefinition) {
    this.caseDefinition = caseDefinition;
  }

  @Override
  public @Nullable CmmnActivity getParent() {
    return parent;
  }

  public void setParent(@Nullable CmmnActivity parent) {
    this.parent = parent;
  }

  public @Nullable Deployment getDeployment() {
    return deployment;
  }

  public void setDeployment(@Nullable Deployment deployment) {
    this.deployment = deployment;
  }

  public @Nullable ExpressionManager getExpressionManager() {
    return expressionManager;
  }

  public void setExpressionManager(@Nullable ExpressionManager expressionManager) {
    this.expressionManager = expressionManager;
  }

}
