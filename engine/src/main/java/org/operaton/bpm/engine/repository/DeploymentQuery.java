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

import java.util.Date;

import org.operaton.bpm.engine.RepositoryService;
import org.operaton.bpm.engine.query.Query;

/**
 * Allows programmatic querying of {@link Deployment}s.
 *
 * <p>A query is created with {@link RepositoryService#createDeploymentQuery()}. All criteria that are set are
 * combined with a logical AND, and the query is executed by one of the terminating methods {@code list},
 * {@code listPage}, {@code singleResult} or {@code count}. The following selects the deployments of the last
 * day whose name starts with {@code invoice}, newest first:</p>
 *
 * <pre>{@code
 * Date yesterday = new Date(System.currentTimeMillis() - 24 * 60 * 60 * 1000);
 * List<Deployment> deployments = repositoryService.createDeploymentQuery()
 *   .deploymentNameLike("invoice%")
 *   .deploymentAfter(yesterday)
 *   .orderByDeploymentTime().desc()
 *   .list();
 * }</pre>
 *
 * <p>If authorization is enabled, the result only contains deployments for which the authenticated user has
 * {@link org.operaton.bpm.engine.authorization.Permissions#READ READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#DEPLOYMENT DEPLOYMENT}. If tenant checks apply to the
 * authenticated user, it only contains deployments that belong to one of the tenants of that user or to no
 * tenant.</p>
 *
 * <p>
 * Note that it is impossible to retrieve the deployment resources through the
 * results of this operation, since that would cause a huge transfer of
 * (possibly) unneeded bytes over the wire.
 * </p>
 *
 * <p>
 * To retrieve the actual bytes of a deployment resource use the operations on the
 * {@link RepositoryService#getDeploymentResourceNames(String)}
 * and {@link RepositoryService#getResourceAsStream(String, String)}
 * </p>
 *
 * @author Tom Baeyens
 * @author Joram Barrez
 * @author Ingo Richtsmeier
 */
public interface DeploymentQuery extends Query<DeploymentQuery, Deployment>{

  /** Only select deployments with the given deployment id. */
  DeploymentQuery deploymentId(String deploymentId);

  /** Only select deployments with the given name. */
  DeploymentQuery deploymentName(String name);

  /**
   * Only select deployments with a name like the given string.
   * The syntax of the pattern is the same as for SQL {@code LIKE}, e.g. {@code %invoice%}.
   */
  DeploymentQuery deploymentNameLike(String nameLike);

  /**
   * If the given {@code source} is {@code null},
   * then deployments are returned where source is equal to {@code null}.
   * Otherwise only deployments with the given source are
   * selected.
   */
  DeploymentQuery deploymentSource(String source);

  /** Only select deployments deployed before the given date (exclusive). */
  DeploymentQuery deploymentBefore(Date before);

  /** Only select deployments deployed after the given date (exclusive). */
  DeploymentQuery deploymentAfter(Date after);

  /** Only select deployments with one of the given tenant ids. */
  DeploymentQuery tenantIdIn(String... tenantIds);

  /**
   * Only select deployments which have no tenant id. This criterion and {@link #tenantIdIn(String...)}
   * replace each other: the one that is called last applies.
   */
  DeploymentQuery withoutTenantId();

  /**
   * Select deployments which have no tenant id in addition to those of the tenants given with
   * {@link #tenantIdIn(String...)}. Has no effect without {@code tenantIdIn}.
   */
  DeploymentQuery includeDeploymentsWithoutTenantId();

  //sorting ////////////////////////////////////////////////////////

  /** Order by deployment id (needs to be followed by {@link #asc()} or {@link #desc()}). */
  DeploymentQuery orderByDeploymentId();

  /** Order by deployment name (needs to be followed by {@link #asc()} or {@link #desc()}). */
  DeploymentQuery orderByDeploymentName();

  /** Order by deployment time (needs to be followed by {@link #asc()} or {@link #desc()}).
   * @deprecated Use {@link #orderByDeploymentTime()} instead.
   */
  @Deprecated(forRemoval = true, since = "1.0")
  default DeploymentQuery orderByDeploymenTime() {
    return orderByDeploymentTime();
  }

  /** Order by deployment time (needs to be followed by {@link #asc()} or {@link #desc()}). */
  DeploymentQuery orderByDeploymentTime();

  /** Order by tenant id (needs to be followed by {@link #asc()} or {@link #desc()}).
   * Note that the ordering of deployments without tenant id is database-specific. */
  DeploymentQuery orderByTenantId();

}
