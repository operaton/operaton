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

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import java.util.Date;

/**
 * Represents a deployment that is already present in the process repository.
 *
 * <p>
 * A deployment is a container for resources such as process definitions, images, forms, etc.
 * </p>
 *
 * <p>
 * When a deployment is 'deployed' through the {@link org.operaton.bpm.engine.RepositoryService},
 * the engine will recognize certain of such resource types and act upon
 * them (e.g. process definitions will be parsed to an executable Java artifact).
 * </p>
 *
 * <p>
 * To create a deployment, use the {@link org.operaton.bpm.engine.repository.DeploymentBuilder DeploymentBuilder}.
 * A deployment on itself is a <strong>read-only</strong> object and its content cannot be
 * changed after deployment (hence the builder that needs to be used).
 * </p>
 *
 * @author Tom Baeyens
 * @author Joram Barrez
 */
public @NullMarked interface Deployment {

  String getId();

  String getName();

  Date getDeploymentTime();

  /**
   * Returns the source of this deployment as set with {@link DeploymentBuilder#source(String)}. The source of a
   * process application deployment is
   * {@value ProcessApplicationDeployment#PROCESS_APPLICATION_DEPLOYMENT_SOURCE} by default.
   */
  String getSource();

  /**
   * Returns the id of the tenant this deployment belongs to. Can be {@code null}
   * if the deployment belongs to no single tenant.
   */
  @Nullable String getTenantId();

}
