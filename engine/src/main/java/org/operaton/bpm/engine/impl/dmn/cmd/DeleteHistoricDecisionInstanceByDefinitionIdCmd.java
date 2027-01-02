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
package org.operaton.bpm.engine.impl.dmn.cmd;

import java.util.ArrayList;
import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.history.UserOperationLogEntry;
import org.operaton.bpm.engine.impl.HistoricDecisionInstanceQueryImpl;
import org.operaton.bpm.engine.impl.cfg.CommandChecker;
import org.operaton.bpm.engine.impl.dmn.entity.repository.DecisionDefinitionEntity;
import org.operaton.bpm.engine.impl.interceptor.Command;
import org.operaton.bpm.engine.impl.interceptor.CommandContext;
import org.operaton.bpm.engine.impl.persistence.entity.PropertyChange;

import static org.operaton.bpm.engine.impl.util.EnsureUtil.ensureNotNull;
import static java.util.Objects.requireNonNull;

/**
 * Deletes historic decision instances with the given id of the decision definition.
 *
 * @author Philipp Ossler
 *
 */
public @NullMarked class DeleteHistoricDecisionInstanceByDefinitionIdCmd implements Command<Object> {

  protected final String decisionDefinitionId;

  public DeleteHistoricDecisionInstanceByDefinitionIdCmd(String decisionDefinitionId) {
    this.decisionDefinitionId = decisionDefinitionId;
  }

  @Override
  public @Nullable Object execute(CommandContext commandContext) {
    ensureNotNull("decisionDefinitionId", decisionDefinitionId);

    DecisionDefinitionEntity decisionDefinition = commandContext
        .getDecisionDefinitionManager()
        .findDecisionDefinitionById(decisionDefinitionId);
    ensureNotNull("No decision definition found with id: %s".formatted(decisionDefinitionId), "decisionDefinition", decisionDefinition);
    requireNonNull(decisionDefinition);

    for(CommandChecker checker : commandContext.getProcessEngineConfiguration().getCommandCheckers()) {
      checker.checkDeleteHistoricDecisionInstance(decisionDefinition.getKey());
    }

    long numInstances = getDecisionInstanceCount(commandContext);
    writeUserOperationLog(commandContext, numInstances);

    commandContext
      .getHistoricDecisionInstanceManager()
      .deleteHistoricDecisionInstancesByDecisionDefinitionId(decisionDefinitionId);

    return null;
  }

  protected void writeUserOperationLog(CommandContext commandContext, long numInstances) {
    List<PropertyChange> propertyChanges = new ArrayList<>();
    propertyChanges.add(new PropertyChange("nrOfInstances", null, numInstances));
    propertyChanges.add(new PropertyChange("async", null, false));

    commandContext.getOperationLogManager()
      .logDecisionInstanceOperation(UserOperationLogEntry.OPERATION_TYPE_DELETE_HISTORY,
          null,
          propertyChanges);
  }

  protected long getDecisionInstanceCount(CommandContext commandContext) {
    HistoricDecisionInstanceQueryImpl historicDecisionInstanceQuery = new HistoricDecisionInstanceQueryImpl();
    historicDecisionInstanceQuery.decisionDefinitionId(decisionDefinitionId);

    return commandContext.getHistoricDecisionInstanceManager()
      .findHistoricDecisionInstanceCountByQueryCriteria(historicDecisionInstanceQuery);
  }
}
