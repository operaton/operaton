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
package org.operaton.bpm.engine.impl.migration.validation.instruction;

import org.jspecify.annotations.NullMarked;

import org.operaton.bpm.engine.impl.migration.MigrationInstructionImpl;
import org.operaton.bpm.engine.impl.pvm.process.ActivityImpl;
import org.operaton.bpm.engine.migration.MigrationInstruction;

import static java.util.Objects.requireNonNull;

public @NullMarked class ValidatingMigrationInstructionImpl implements ValidatingMigrationInstruction {

  protected ActivityImpl sourceActivity;
  protected ActivityImpl targetActivity;
  protected boolean updateEventTrigger;

  public ValidatingMigrationInstructionImpl(ActivityImpl sourceActivity, ActivityImpl targetActivity, boolean updateEventTrigger) {
    this.sourceActivity = sourceActivity;
    this.targetActivity = targetActivity;
    this.updateEventTrigger = updateEventTrigger;
  }

  @Override
  public ActivityImpl getSourceActivity() {
    return sourceActivity;
  }

  @Override
  public ActivityImpl getTargetActivity() {
    return requireNonNull(targetActivity);
  }

  @Override
  public boolean isUpdateEventTrigger() {
    return updateEventTrigger;
  }

  @Override
  public MigrationInstruction toMigrationInstruction() {
    return new MigrationInstructionImpl(requireNonNull(sourceActivity.getId()), requireNonNull(targetActivity.getId()), updateEventTrigger);
  }

  @Override
  public String toString() {
    return "ValidatingMigrationInstructionImpl{sourceActivity=%s, targetActivity=%s}".formatted(sourceActivity, targetActivity);
  }

}
