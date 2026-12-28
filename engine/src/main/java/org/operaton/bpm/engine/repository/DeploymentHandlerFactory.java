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

import org.operaton.bpm.engine.ProcessEngine;

/**
 * Factory for the {@link DeploymentHandler} that determines the deployment process of the process engine.
 *
 * <p>A custom factory is set with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setDeploymentHandlerFactory} before the
 * process engine is built. If none is set, the engine uses
 * {@link org.operaton.bpm.engine.impl.repository.DefaultDeploymentHandlerFactory}. One factory instance serves
 * all deployments of the process engine.</p>
 *
 * <p>The following factory creates a custom handler that keeps a reference to the process engine:</p>
 *
 * <pre>{@code
 * public class VersionedDeploymentHandlerFactory implements DeploymentHandlerFactory {
 *   public DeploymentHandler buildDeploymentHandler(ProcessEngine processEngine) {
 *     return new VersionedDeploymentHandler(processEngine);
 *   }
 * }
 * }</pre>
 */
public interface DeploymentHandlerFactory {

  /**
   * Creates the {@link DeploymentHandler} for one deployment.
   *
   * <p>Invoked at the start of every deployment, inside the deployment command. The returned handler is used
   * for that deployment only.</p>
   *
   * @param processEngine the process engine the deployment is deployed to
   * @return the handler to use, never {@code null}
   */
  DeploymentHandler buildDeploymentHandler(ProcessEngine processEngine);
}
