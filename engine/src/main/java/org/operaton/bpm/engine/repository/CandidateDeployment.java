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

import java.util.Map;


/**
 * The deployment that was requested with a {@link DeploymentBuilder}, before the engine decides which of its
 * resources are deployed.
 *
 * <p>The engine passes a candidate deployment to a {@link DeploymentHandler}, which uses it to find existing
 * deployments: in {@link DeploymentHandler#determineDuplicateDeployment(CandidateDeployment)} and
 * {@link DeploymentHandler#determineDeploymentsToResumeByDeploymentName(CandidateDeployment)}. It always holds
 * all resources that were provided for deployment, also those that duplicate filtering excludes from the new
 * deployment.</p>
 */
public interface  CandidateDeployment {

  /**
   * Returns the name that was set for the deployment.
   *
   * @return the deployment name, or {@code null} if none was set
   */
  String getName();

  /**
   * Returns all resources that were provided for deployment.
   *
   * @return the resources by their {@link Resource#getName() resource name}
   */
  Map<String, Resource> getResources();
}
