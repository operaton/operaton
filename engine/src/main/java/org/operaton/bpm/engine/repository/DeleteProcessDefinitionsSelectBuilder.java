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
 * Fluent builder to delete process definitions by a process definition key or process definition ids.
 *
 * <p>The builder is created with {@link org.operaton.bpm.engine.RepositoryService#deleteProcessDefinitions()}.
 * The following deletes all versions of a process definition that belong to no tenant, together with their
 * process instances and history:</p>
 *
 * <pre>{@code
 * repositoryService.deleteProcessDefinitions()
 *   .byKey("invoice")
 *   .withoutTenantId()
 *   .cascade()
 *   .delete();
 * }</pre>
 *
 * @author Tassilo Weidner
 */
public interface DeleteProcessDefinitionsSelectBuilder {

  /**
   * Selects process definitions with given process definition ids.
   *
   * @param processDefinitionId at least one process definition id
   */
  DeleteProcessDefinitionsBuilder byIds(String... processDefinitionId);

  /**
   * Selects process definitions with a given key.
   *
   */
  DeleteProcessDefinitionsTenantBuilder byKey(String processDefinitionKey);

}
