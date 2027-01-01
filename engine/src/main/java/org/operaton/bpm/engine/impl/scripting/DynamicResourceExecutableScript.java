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
package org.operaton.bpm.engine.impl.scripting;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;
import org.operaton.bpm.engine.delegate.Expression;
import org.operaton.bpm.engine.delegate.VariableScope;
import org.operaton.bpm.engine.impl.context.BpmnExecutionContext;
import org.operaton.bpm.engine.impl.context.Context;
import org.operaton.bpm.engine.impl.persistence.entity.DeploymentEntity;
import org.operaton.bpm.engine.impl.util.ResourceUtil;

import static java.util.Objects.requireNonNull;

/**
 * A script which resource path is dynamically determined during the execution.
 * Therefore it has to be executed in the context of an atomic operation.
 *
 * @author Sebastian Menski
 */
public @NullMarked class DynamicResourceExecutableScript extends DynamicExecutableScript {

  public DynamicResourceExecutableScript(String language, Expression scriptResourceExpression) {
    super(scriptResourceExpression, language);
  }

  @Override
  public String getScriptSource(@Nullable VariableScope variableScope) {
    String scriptPath = evaluateExpression(variableScope);
    return ResourceUtil.loadResourceContent(scriptPath, getDeployment());
  }

  protected @Nullable DeploymentEntity getDeployment() {
    BpmnExecutionContext executionContext = Context.getBpmnExecutionContext();
    requireNonNull(executionContext);
    return executionContext.getDeployment();
  }

}
