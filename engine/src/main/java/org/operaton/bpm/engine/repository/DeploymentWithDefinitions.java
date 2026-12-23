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
package org.operaton.bpm.engine.repository;

import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

/**
 * An extension of the deployment interface to expose the deployed definitions.
 *
 * @author Christopher Zell <christopher.zell@camunda.com>
 */
public @NullMarked interface DeploymentWithDefinitions extends Deployment {

  /**
   * Returns the process definitions, which are deployed with that deployment.
   *
   * @return the process definitions which are deployed
   */
  @Nullable List<ProcessDefinition> getDeployedProcessDefinitions();

  /**
   * Returns the case definitions, which are deployed with that deployment.
   *
   * @return the case definitions, which are deployed
   */
  @Nullable List<CaseDefinition> getDeployedCaseDefinitions();

  /**
   * Returns the decision definitions, which are deployed with that deployment
   *
   * @return the decision definitions, which are deployed
   */
  @Nullable List<DecisionDefinition> getDeployedDecisionDefinitions();

  /**
   * Returns the decision requirements definitions, which are deployed with that deployment
   *
   * @return the decision definitions, which are deployed
   */
  @Nullable List<DecisionRequirementsDefinition> getDeployedDecisionRequirementsDefinitions();
}
