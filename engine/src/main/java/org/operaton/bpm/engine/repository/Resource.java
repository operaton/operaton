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
 * A resource of a {@link Deployment}: a named file such as a BPMN, CMMN or DMN model, a form or a diagram image,
 * together with its content.
 *
 * <p>Resources are added to a deployment with the {@code add} methods of the {@link DeploymentBuilder}. The
 * resources of an existing deployment are returned by
 * {@link org.operaton.bpm.engine.RepositoryService#getDeploymentResources(String)}, including their content.
 * To read the content of a single resource as a stream, use
 * {@link org.operaton.bpm.engine.RepositoryService#getResourceAsStream(String, String)} with the resource name or
 * {@link org.operaton.bpm.engine.RepositoryService#getResourceAsStreamById(String, String)} with the resource
 * id.</p>
 *
 * <p>The engine also passes resources to a {@link DeploymentHandler}, directly and as part of a
 * {@link CandidateDeployment}. A resource that is provided for deployment and is not stored yet has neither an id
 * nor a deployment id.</p>
 *
 * @author kristin.polenz@camunda.com
 */
public interface Resource {


  /**
   * Returns the id of this resource, which is assigned when the resource is stored with its deployment.
   *
   * @return the id, or {@code null} if this resource is not stored yet
   */
  String getId();

  /**
   * Returns the name under which this resource was added to its deployment. The name is unique within the
   * deployment, and its suffix determines whether the engine treats the resource as a definition, see
   * {@link DeploymentBuilder}.
   */
  String getName();

  /**
   * Returns the id of the deployment this resource belongs to.
   *
   * @return the deployment id, or {@code null} if this resource is not stored yet
   */
  String getDeploymentId();

  /** Returns the content of this resource. */
  byte[] getBytes();

}
