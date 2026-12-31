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

import java.io.InputStream;
import java.util.Date;
import java.util.List;
import java.util.zip.ZipInputStream;

import org.operaton.bpm.application.ProcessApplication;
import org.operaton.bpm.application.ProcessApplicationInterface;
import org.operaton.bpm.model.bpmn.BpmnModelInstance;

/**
 * Builder for a {@link ProcessApplication} deployment.
 *
 * <p>A process application deployment is different from a regular deployment.
 * Besides deploying a set of process definitions to the database,
 * this deployment has the additional side effect that the process application
 * is registered for the deployment. This means that the process engine will execute
 * all process definitions contained in the deployment in the context of the process
 * application (by calling the process application's
 * {@link ProcessApplicationInterface#execute(java.util.concurrent.Callable)} method).</p>
 *
 * <p>The builder is created with
 * {@link org.operaton.bpm.engine.RepositoryService#createDeployment(org.operaton.bpm.application.ProcessApplicationReference)}.
 * Unless another {@link #source(String) source} is set, the source of the deployment is
 * {@value ProcessApplicationDeployment#PROCESS_APPLICATION_DEPLOYMENT_SOURCE}.</p>
 *
 * @author Daniel Meyer
 *
 */
public interface ProcessApplicationDeploymentBuilder extends DeploymentBuilder {

  /**
   * If this method is called, additional registrations will be created for
   * previous versions of the deployment. Which deployments count as previous versions is defined by
   * {@link #resumePreviousVersionsBy(String)}.
   */
  ProcessApplicationDeploymentBuilder resumePreviousVersions();

  /**
   * This method defines on what additional registrations will be based.
   * The value will only be recognized if {@link #resumePreviousVersions()} is set.
   *
   * @param resumePreviousVersionsBy one of the constants from {@link ResumePreviousBy}; the default is
   *          {@link ResumePreviousBy#RESUME_BY_PROCESS_DEFINITION_KEY}
   * @see ResumePreviousBy
   * @see #resumePreviousVersions()
   */
  ProcessApplicationDeploymentBuilder resumePreviousVersionsBy(String resumePreviousVersionsBy);

  @Override
  ProcessApplicationDeployment deploy();

  // overridden methods //////////////////////////////

  @Override
  ProcessApplicationDeploymentBuilder addInputStream(String resourceName, InputStream inputStream);

  @Override
  ProcessApplicationDeploymentBuilder addClasspathResource(String resource);

  @Override
  ProcessApplicationDeploymentBuilder addString(String resourceName, String text);

  @Override
  ProcessApplicationDeploymentBuilder addModelInstance(String resourceName, BpmnModelInstance modelInstance);

  @Override
  ProcessApplicationDeploymentBuilder addZipInputStream(ZipInputStream zipInputStream);

  @Override
  ProcessApplicationDeploymentBuilder name(String name);

  @Override
  ProcessApplicationDeploymentBuilder nameFromDeployment(String deploymentId);

  @Override
  ProcessApplicationDeploymentBuilder source(String source);

  /**
   * @deprecated Use {@link #enableDuplicateFiltering(boolean)} instead.
   */
  @Deprecated(forRemoval = true, since = "1.0")
  @Override
  default ProcessApplicationDeploymentBuilder enableDuplicateFiltering() {
    return enableDuplicateFiltering(false);
  }

  @Override
  ProcessApplicationDeploymentBuilder enableDuplicateFiltering(boolean deployChangedOnly);

  @Override
  ProcessApplicationDeploymentBuilder activateProcessDefinitionsOn(Date date);

  @Override
  ProcessApplicationDeploymentBuilder addDeploymentResources(String deploymentId);

  @Override
  ProcessApplicationDeploymentBuilder addDeploymentResourceById(String deploymentId, String resourceId);

  @Override
  ProcessApplicationDeploymentBuilder addDeploymentResourcesById(String deploymentId, List<String> resourceIds);

  @Override
  ProcessApplicationDeploymentBuilder addDeploymentResourceByName(String deploymentId, String resourceName);

  @Override
  ProcessApplicationDeploymentBuilder addDeploymentResourcesByName(String deploymentId, List<String> resourceNames);

}
