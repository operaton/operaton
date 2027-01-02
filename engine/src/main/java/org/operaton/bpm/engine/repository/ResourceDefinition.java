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

import org.operaton.bpm.engine.RepositoryService;

/**
 * Definition of a resource which was deployed: the properties that {@link ProcessDefinition},
 * {@link CaseDefinition}, {@link DecisionDefinition}, {@link DecisionRequirementsDefinition} and
 * {@link OperatonFormDefinition} have in common.
 *
 * <p>The engine creates a definition when it deploys a resource that contains a corresponding model element.
 * Definitions are versioned by key and tenant: the first definition with a given key gets version 1, and
 * each later deployment of a definition with the same key for the same tenant creates a new definition with
 * the next version.</p>
 */
public interface ResourceDefinition {

  /** unique identifier */
  String getId();

  /**
   * category name which is derived from the {@code targetNamespace} attribute in the {@code definitions}
   * element of a BPMN or CMMN resource, or from its {@code namespace} attribute in a DMN resource
   */
  String getCategory();

  /** label used for display purposes */
  String getName();

  /** unique name for all versions of this definition, which is the id of the element in the deployed model */
  String getKey();

  /** version of this definition, starting at 1 */
  int getVersion();

  /** name of {@link RepositoryService#getResourceAsStream(String, String) the resource} of this definition */
  String getResourceName();

  /** The deployment in which this definition is contained. */
  String getDeploymentId();

  /**
   * The name of the diagram image resource for this definition, or {@code null} if its deployment contains
   * no matching image.
   */
  String getDiagramResourceName();

  /**
   * The id of the tenant this definition belongs to. Can be {@code null}
   * if the definition belongs to no single tenant.
   */
  String getTenantId();

  /**
   * History time to live in days. Is taken into account in history cleanup. Can be {@code null} if no history
   * time to live is defined for this definition.
   */
  Integer getHistoryTimeToLive();

}
