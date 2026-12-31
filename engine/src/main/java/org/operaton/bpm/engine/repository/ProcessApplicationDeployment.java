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

import org.operaton.bpm.application.ProcessApplicationRegistration;

/**
 * A deployment made by a process application, together with the registration of the process application for
 * it.
 *
 * <p>It is the result of {@link ProcessApplicationDeploymentBuilder#deploy()}; the builder is created with
 * {@link org.operaton.bpm.engine.RepositoryService#createDeployment(org.operaton.bpm.application.ProcessApplicationReference)}.
 * See {@link ProcessApplicationDeploymentBuilder} for how such a deployment differs from a regular one.</p>
 *
 * @author Daniel Meyer
 *
 */
public interface ProcessApplicationDeployment extends DeploymentWithDefinitions {

  /**
   * The {@link Deployment#getSource() source} of a process application deployment, unless another source is set
   * on the builder. Duplicate filtering also uses it as the source of a deployment for which none is set.
   */
  String PROCESS_APPLICATION_DEPLOYMENT_SOURCE = "process application";

  /**
   * Returns the registration of the process application that was created with this deployment. Besides this
   * deployment it covers the previous deployments that were resumed, see
   * {@link ProcessApplicationDeploymentBuilder#resumePreviousVersions()}.
   */
  ProcessApplicationRegistration getProcessApplicationRegistration();

}
