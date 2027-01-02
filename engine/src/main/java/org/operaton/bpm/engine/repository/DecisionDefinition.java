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

/**
 * Definition of a decision, created from a {@code decision} element of a deployed DMN resource.
 *
 * <p>Decision definitions are found with a {@link DecisionDefinitionQuery} or returned by
 * {@link org.operaton.bpm.engine.RepositoryService#getDecisionDefinition(String)}. If the DMN resource contains
 * more than one decision, its decision definitions are grouped by a {@link DecisionRequirementsDefinition}.</p>
 */
public interface DecisionDefinition extends ResourceDefinition {

  /**
   * Returns the id of the related decision requirements definition.
   *
   * @return the id, or {@code null} if this is the only decision of its DMN resource, in which case no decision
   *         requirements definition exists
   */
  String getDecisionRequirementsDefinitionId();

  /**
   * Returns the key of the related decision requirements definition.
   *
   * @return the key, or {@code null} if this is the only decision of its DMN resource, in which case no decision
   *         requirements definition exists
   */
  String getDecisionRequirementsDefinitionKey();

  /**
   * Returns the version tag of this decision definition, a user-defined label that is set in the DMN model.
   *
   * @return the version tag, or {@code null} if the decision has none
   */
  String getVersionTag();

}
