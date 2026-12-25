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
package org.operaton.bpm.engine.impl.migration.instance;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.context.Context;
import org.operaton.bpm.engine.impl.history.HistoryLevel;
import org.operaton.bpm.engine.impl.history.event.HistoryEvent;
import org.operaton.bpm.engine.impl.history.event.HistoryEventProcessor;
import org.operaton.bpm.engine.impl.history.event.HistoryEventTypes;
import org.operaton.bpm.engine.impl.history.producer.HistoryEventProducer;
import org.operaton.bpm.engine.impl.persistence.entity.ExecutionEntity;
import org.operaton.bpm.engine.impl.persistence.entity.IncidentEntity;
import org.operaton.bpm.engine.impl.pvm.process.ScopeImpl;

public @NullMarked class MigratingIncident implements MigratingInstance {

  protected IncidentEntity incident;
  protected @Nullable ScopeImpl targetScope;
  protected @Nullable String targetJobDefinitionId;

  public MigratingIncident(IncidentEntity incident, @Nullable ScopeImpl targetScope) {
    this.incident = incident;
    this.targetScope = targetScope;
  }

  public void setTargetJobDefinitionId(@Nullable String targetJobDefinitionId) {
    this.targetJobDefinitionId = targetJobDefinitionId;
  }

  @Override
  public boolean isDetached() {
    return incident.getExecutionId() == null;
  }

  @Override
  public void detachState() {
    incident.setExecution(null);
  }

  @Override
  public void attachState(MigratingScopeInstance newOwningInstance) {
    attachTo(newOwningInstance.resolveRepresentativeExecution());
  }

  @Override
  public void attachState(MigratingTransitionInstance targetTransitionInstance) {
    attachTo(targetTransitionInstance.resolveRepresentativeExecution());
  }

  @Override
  public void migrateState() {
    incident.setActivityId(targetScope.getId());
    incident.setProcessDefinitionId(targetScope.getProcessDefinition().getId());
    incident.setJobDefinitionId(targetJobDefinitionId);

    migrateHistory();
  }

  protected void migrateHistory() {
    HistoryLevel historyLevel = Context.getProcessEngineConfiguration().getHistoryLevel();

    if (historyLevel.isHistoryEventProduced(HistoryEventTypes.INCIDENT_MIGRATE, this)) {
      HistoryEventProcessor.processHistoryEvents(new HistoryEventProcessor.HistoryEventCreator() {
        @Override
        public HistoryEvent createHistoryEvent(HistoryEventProducer producer) {
          return producer.createHistoricIncidentMigrateEvt(incident);
        }
      });
    }
  }

  @Override
  public void migrateDependentEntities() {
    // nothing to do
  }

  protected void attachTo(@Nullable ExecutionEntity execution) {
    incident.setExecution(execution);
  }
}
