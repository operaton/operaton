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
package org.operaton.bpm.engine.impl.persistence.deploy;

import org.jspecify.annotations.NullMarked;
import org.operaton.bpm.engine.impl.persistence.entity.DeploymentEntity;





/**
 * Processor for the resources of a deployment, invoked when the deployment is created and when it is loaded
 * into the deployment cache.
 *
 * <p>The engine's own deployers parse the BPMN, CMMN, DMN and form resources of a deployment and create the
 * corresponding definitions. A custom deployer can handle further resource types or act on a deployment as a
 * whole.</p>
 *
 * <h2>Invocation</h2>
 *
 * <p>Every deployer is invoked for every deployment, whatever resources it contains. An implementation selects
 * the resources it handles from {@link DeploymentEntity#getResources()}. There are two occasions:</p>
 * <ul>
 * <li>A new deployment is created. {@link DeploymentEntity#isNew()} returns {@code true}, and the deployment and
 * its resources are already part of the current transaction. The deployment contains the resources that are
 * deployed.</li>
 * <li>A definition of an existing deployment is not in the deployment cache and has to be loaded, for example
 * after an engine restart. {@code isNew()} returns {@code false}, and the deployment contains only the resource
 * of that definition and its diagram resource, if there is one.</li>
 * </ul>
 *
 * <p>The deployers are invoked in this order: the deployers of the {@code customPreDeployers} property, the
 * engine's own deployers, then the deployers of the {@code customPostDeployers} property.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>Custom deployers are registered with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPreDeployers(java.util.List)} or
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPostDeployers(java.util.List)}
 * before the process engine is built.</p>
 *
 * <h2>Contract for implementations</h2>
 *
 * <ul>
 * <li>One deployer instance is used for all deployments of the process engine and can be invoked by several
 * threads at the same time. Implementations must be thread-safe and must not keep deployment-specific
 * state.</li>
 * <li>{@link #deploy(DeploymentEntity)} is invoked inside a command, with authorization checks disabled.</li>
 * <li>An exception thrown by {@code deploy} is not handled by the engine. The command that creates the
 * deployment, or that needed the definition, fails.</li>
 * </ul>
 *
 * <p>This interface is a supported extension point although it lives in an {@code impl} package.</p>
 *
 * @author Tom Baeyens
 */
public @NullMarked interface Deployer {

  void deploy(DeploymentEntity deployment);
}
