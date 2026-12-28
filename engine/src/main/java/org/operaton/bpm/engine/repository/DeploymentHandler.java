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

import java.util.Set;

/**
 * Strategy that decides which resources of a deployment are new and which existing deployments belong to it.
 *
 * <p>Implement this interface when there is a need to define a custom behavior for determining what resources
 * should be added to a new deployment. The engine consults the handler while it executes
 * {@link DeploymentBuilder#deploy()}, in these stages:</p>
 * <ol>
 * <li>If duplicate filtering is enabled with {@link DeploymentBuilder#enableDuplicateFiltering(boolean)},
 * {@link #shouldDeployResource(Resource, Resource)} decides for each resource whether it differs from the one
 * that is already deployed.</li>
 * <li>If no resource is left to deploy, {@link #determineDuplicateDeployment(CandidateDeployment)} names the
 * existing deployment that is used in place of a new one.</li>
 * <li>For a process application deployment that resumes previous versions,
 * {@link #determineDeploymentsToResumeByProcessDefinitionKey(String[])} or
 * {@link #determineDeploymentsToResumeByDeploymentName(CandidateDeployment)} names the existing deployments
 * that are registered with the process application as well.</li>
 * </ol>
 *
 * <p>A custom implementation is coupled with an implementation of the {@link DeploymentHandlerFactory}
 * interface, which is wired to the process engine through the
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setDeploymentHandlerFactory(DeploymentHandlerFactory)}
 * method. The engine asks the factory for a handler at the start of every deployment and passes the process
 * engine to it. A handler that needs the process engine takes it as a constructor parameter from its factory.</p>
 *
 * <p>All methods are invoked inside the deployment command, with authorization checks disabled. If the
 * deployment lock is enabled, which is the default, the command holds the exclusive deployment lock at that
 * time. An exception thrown by a method makes the deployment fail.</p>
 *
 * <p>See {@link org.operaton.bpm.engine.impl.repository.DefaultDeploymentHandler} for the default
 * behavior of the deployment process.</p>
 */
public interface DeploymentHandler {

  /**
   * Determines whether a resource provided for deployment differs from the resource that is already deployed.
   *
   * <p>This method is called in the first stage of the deployment process, and only if duplicate filtering is
   * enabled for the deployment. It determines if there is a difference between a {@link Resource} that is
   * included in the set of resources provided for deployment, and the most recently deployed resource of the
   * same name in a previous deployment of the same deployment name. The method is called for every
   * (new, existing) resource pair. If a resource of the same name doesn't exist in such a deployment, the new
   * resource is deployed by default and this method is not called.</p>
   *
   * <p>An implementation should define the comparison criteria for the two provided
   * resources. For the default comparison criteria, see
   * {@link org.operaton.bpm.engine.impl.repository.DefaultDeploymentHandler#shouldDeployResource(Resource, Resource)}.</p>
   *
   * <p>The result determines if {@code newResource} is included in the list of resources to be deployed
   * ({@code true}), or not ({@code false}). If the deployment does not restrict itself to changed resources
   * (see {@link DeploymentBuilder#enableDuplicateFiltering(boolean)}), the first {@code true} causes all
   * provided resources to be deployed, and the method is not called for the remaining pairs.</p>
   *
   * @param newResource a resource that is part of the new deployment
   * @param existingResource the most recently deployed resource that has the same resource name
   * @return {@code true} if the new resource satisfies the comparison criteria and should be deployed,
   * {@code false} if not
   */
  boolean shouldDeployResource(Resource newResource, Resource existingResource);

  /**
   * Determines the existing deployment that is a duplicate of the deployment that was requested.
   *
   * <p>This method is called in the second stage of the deployment process, when the previously
   * called {@link #shouldDeployResource(Resource, Resource)} method determines that none of the
   * provided resources for deployment satisfy the comparison criteria, that is, there are no new
   * resources to deploy. This method then determines a {@link Deployment} already present in the
   * process engine database that is a duplicate of the new deployment.</p>
   *
   * <p>An implementation should determine what defines a duplicate deployment.</p>
   *
   * <p>The returned deployment id is used to retrieve the corresponding deployment from the process engine
   * database. This deployment is then registered with the job executor and the process application (if a
   * process application deployment is performed). Furthermore, any process definitions that this deployment
   * contains are scheduled for activation, if a process definition activation date was set.</p>
   *
   * @param candidateDeployment a wrapper for the set of resources provided for deployment and the
   *                            name under which they should have been deployed. At this stage,
   *                            it should be assumed that all of the resources of this set didn't
   *                            satisfy the comparison criteria and will not be deployed.
   * @return the id of the existing deployment determined to be a duplicate of the data
   * provided by the {@code candidateDeployment}
   */
  String determineDuplicateDeployment(CandidateDeployment candidateDeployment);

  /**
   * Determines the existing deployments to resume for the given process definition keys.
   *
   * <p>This method is called in the last stage of the deployment process, if a process application
   * deployment is performed. An additional condition is that the
   * {@link ProcessApplicationDeploymentBuilder#resumePreviousVersions()} flag of the process
   * application deployment builder is set, and
   * {@link ProcessApplicationDeploymentBuilder#resumePreviousVersionsBy(String)} is set to the
   * default, {@link ResumePreviousBy#RESUME_BY_PROCESS_DEFINITION_KEY} value.</p>
   *
   * <p>The implementation of this method determines a {@link Set} of deployment ids of deployments
   * already present in the process engine database. These deployments are then registered
   * with the process application, so that any Java classes that the process application provides
   * can be utilized by the process definitions of the deployments.</p>
   *
   * @param processDefinitionKeys are the process definition keys of a subset of process resources
   *                              provided for deployment. The subset includes process definition
   *                              keys from:
   *                              <ul>
   *                              <li>Processes from resources that will not be deployed to the
   *                                  process engine database due to the outcome of the
   *                                  {@link #shouldDeployResource(Resource, Resource)} method.</li>
   *                              <li>Processes from resources that will be deployed to the process
   *                                  engine database, that update an existing process definition,
   *                                  that is, there is a process definition with the same key present
   *                                  in the process engine database.</li>
   *                              </ul>
   *                              It should be noted that, if {@link #shouldDeployResource(Resource, Resource)}
   *                              determines that all of the provided resources should be deployed
   *                              to the database, and there are no process definitions with the
   *                              same key already present in the database (that is, the process
   *                              resources are completely new), this method will not be called.
   *
   * @return a {@link Set} of deployment ids of deployments already present in the process engine
   * database, that should be resumed (registered with the
   * {@link org.operaton.bpm.engine.impl.jobexecutor.JobExecutor} and registered with the newly
   * deployed process application)
   */
  Set<String> determineDeploymentsToResumeByProcessDefinitionKey(String[] processDefinitionKeys);

  /**
   * Determines the existing deployments to resume that have the name of the requested deployment.
   *
   * <p>This method is called in the last stage of the deployment process, if a process application
   * deployment is performed. An additional condition is that the
   * {@link ProcessApplicationDeploymentBuilder#resumePreviousVersions()} flag of the process
   * application deployment builder is set, and
   * {@link ProcessApplicationDeploymentBuilder#resumePreviousVersionsBy(String)} is set to the
   * {@link ResumePreviousBy#RESUME_BY_DEPLOYMENT_NAME} value.</p>
   *
   * <p>The implementation of this method should determine a set of deployment ids of deployments
   * with the same name, that are already present in the process engine database.</p>
   *
   * @param candidateDeployment a wrapper for the set of resources that were provided for
   *                            deployment and the name that should be used for this deployment.
   *                            This information can be used to find any deployments of the same
   *                            name already present in the process engine database. The set of
   *                            resources can then be used, if needed, to filter out the resulting
   *                            deployments according to given criteria.
   * @return a {@link Set} of deployment ids of deployments already present in the process engine
   * database, that should be resumed (registered with the
   * {@link org.operaton.bpm.engine.impl.jobexecutor.JobExecutor} and registered with the newly
   * deployed process application)
   */
  Set<String> determineDeploymentsToResumeByDeploymentName(CandidateDeployment candidateDeployment);
}
