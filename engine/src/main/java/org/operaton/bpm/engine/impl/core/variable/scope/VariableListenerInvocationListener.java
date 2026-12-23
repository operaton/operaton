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
package org.operaton.bpm.engine.impl.core.variable.scope;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.ProcessEngineException;
import org.operaton.bpm.engine.delegate.VariableListener;
import org.operaton.bpm.engine.impl.core.variable.event.VariableEvent;
import org.operaton.bpm.engine.impl.persistence.entity.ExecutionEntity;
import org.operaton.bpm.engine.impl.persistence.entity.TaskEntity;
import org.operaton.bpm.engine.impl.persistence.entity.VariableInstanceEntity;

/**
 * @author Thorben Lindhauer
 * @author Christopher Zell
 * @author Ryan Johnston
 *
 */
public @NullMarked class VariableListenerInvocationListener implements VariableInstanceLifecycleListener<VariableInstanceEntity> {

  protected final AbstractVariableScope targetScope;

  public VariableListenerInvocationListener(AbstractVariableScope targetScope) {
    this.targetScope = targetScope;
  }

  @Override
  public void onCreate(VariableInstanceEntity variable, @Nullable AbstractVariableScope sourceScope) {
    handleEvent(new VariableEvent(variable, VariableListener.CREATE, sourceScope));
  }

  @Override
  public void onUpdate(VariableInstanceEntity variable, @Nullable AbstractVariableScope sourceScope) {
    handleEvent(new VariableEvent(variable, VariableListener.UPDATE, sourceScope));
  }

  @Override
  public void onDelete(VariableInstanceEntity variable, @Nullable AbstractVariableScope sourceScope) {
    handleEvent(new VariableEvent(variable, VariableListener.DELETE, sourceScope));
  }

  protected void handleEvent(VariableEvent event) {
    AbstractVariableScope sourceScope = event.getSourceScope();

    if (sourceScope instanceof ExecutionEntity executionEntity) {
      addEventToScopeExecution(executionEntity, event);
    } else if (sourceScope instanceof TaskEntity task) {
      ExecutionEntity execution = task.getExecution();
      if (execution != null) {
        addEventToScopeExecution(execution, event);
      }
    } else if(sourceScope != null && sourceScope.getParentVariableScope() instanceof ExecutionEntity executionEntity) {
      addEventToScopeExecution(executionEntity, event);
    }
    else {
      throw new ProcessEngineException("BPMN execution scope expected");
    }
  }

  @SuppressWarnings("UnnecessaryLocalVariable")
  protected void addEventToScopeExecution(ExecutionEntity sourceScope, VariableEvent event) {
    // ignore events of variables that are not set in an execution
    ExecutionEntity sourceExecution = sourceScope;
    ExecutionEntity scopeExecution = sourceExecution.isScope() ? sourceExecution : sourceExecution.getParent();
    if (scopeExecution != null) {
      scopeExecution.delayEvent((ExecutionEntity) targetScope, event);
    }
  }
}
