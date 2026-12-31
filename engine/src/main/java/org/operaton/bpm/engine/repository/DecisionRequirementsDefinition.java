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
 * Container of {@link DecisionDefinition}s which belong to the same decision
 * requirements graph, that is, to the same DMN resource.
 *
 * <p>A decision requirements definition is only created for a DMN resource that contains more than one
 * decision. Decision requirements definitions are found with a {@link DecisionRequirementsDefinitionQuery} or
 * returned by
 * {@link org.operaton.bpm.engine.RepositoryService#getDecisionRequirementsDefinition(String)}.</p>
 */
public interface DecisionRequirementsDefinition extends ResourceDefinition {

}
