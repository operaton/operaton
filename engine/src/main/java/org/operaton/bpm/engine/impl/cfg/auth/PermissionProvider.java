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
package org.operaton.bpm.engine.impl.cfg.auth;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;
import org.operaton.bpm.engine.authorization.Permission;
import org.operaton.bpm.engine.authorization.Resource;

/**
 * A simple provider used to determine permissions and resources, including custom ones, by name and by
 * resource type.
 *
 * <p>It resolves {@link Permission}s and the names of {@link Resource}s. An authorization is stored with the
 * number of its resource type and a bit mask of permissions. This provider translates between these numbers
 * and the names and {@code Permission} objects they stand for. It is called outside of the authorization
 * check itself:</p>
 *
 * <ul>
 *   <li>by the REST API, to resolve the permission names of a request and to list the permissions of an
 *   authorization in a response</li>
 *   <li>by the user operation log, to write the permission names and the resource name of an authorization
 *   that is created, updated or deleted</li>
 * </ul>
 *
 * <p>{@link DefaultPermissionProvider} knows the built-in {@link org.operaton.bpm.engine.authorization.Resources
 * resources} and their permissions. To make custom permissions and resources known, extend it and set the
 * subclass with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setPermissionProvider
 * permissionProvider}. {@code Permission} explains how to define a custom permission. This is a supported
 * extension point even though it lives in an {@code impl} package.</p>
 *
 * <p>One instance serves all threads of an engine, so an implementation must be thread-safe. The REST API
 * calls it outside of a command. Exceptions are not caught and reach the caller.</p>
 *
 * @author Yana.Vasileva
 * @author Tobias Metzke
 *
 */
public @NullMarked interface PermissionProvider {

  /**
   * Gets the permission related to the name and resource type.
   *
   * <p>The default implementation throws a {@link org.operaton.bpm.engine.BadUserRequestException} if the
   * resource type has no permission with the given name.</p>
   *
   * @param name the name of the permission, as returned by {@link Permission#getName()}
   * @param resourceType the number of the resource type, as returned by {@link Resource#resourceType()}
   */
  Permission getPermissionForName(String name, int resourceType);

  /**
   * Gets all permissions possible for the resource type.
   *
   * <p>The result is used to decode the permission bit mask of an authorization, so it must contain every
   * permission that can be granted or revoked on the resource. For a resource type it does not know, the
   * default implementation returns the general
   * {@link org.operaton.bpm.engine.authorization.Permissions}.</p>
   *
   * @param resourceType the number of the resource type, as returned by {@link Resource#resourceType()}
   */
  Permission[] getPermissionsForResource(int resourceType);

  /**
   * Gets the name of the resource with the resource type.
   *
   * @param resourceType the number of the resource type, as returned by {@link Resource#resourceType()}
   * @return the name as returned by {@link Resource#resourceName()}, or {@code null} if the resource type
   *         is unknown
   */
  @Nullable String getNameForResource(int resourceType);
}
