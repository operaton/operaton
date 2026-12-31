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
package org.operaton.bpm.engine.impl.db;

import org.jspecify.annotations.NonNull;
import org.jspecify.annotations.NullUnmarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.authorization.Permission;
import org.operaton.bpm.engine.authorization.Resource;


/**
 * @author Roman Smirnov
 *
 */
public @NullUnmarked class PermissionCheck {

  /** the permission to check for */
  protected Permission permission;
  protected int perms;

  /** the type of the resource to check permissions for */
  protected Resource resource;
  protected int resourceType;

  /** the id of the resource to check permission for */
  protected @Nullable String resourceId;

  /** query parameter for resource Id. Is injected as RAW parameter into the query */
  protected @Nullable String resourceIdQueryParam;

  protected @Nullable Long authorizationNotFoundReturnValue;

  public Permission getPermission() {
    return permission;
  }

  public void setPermission(@Nullable Permission permission) {
    this.permission = permission;
    if (permission != null) {
      perms = permission.getValue();
    }
  }

  public int getPerms() {
    return perms;
  }

  public Resource getResource() {
    return resource;
  }

  public void setResource(@Nullable Resource resource) {
    this.resource = resource;

    if (resource != null) {
      resourceType = resource.resourceType();
    }
  }

  public int getResourceType() {
    return resourceType;
  }

  public @Nullable String getResourceId() {
    return resourceId;
  }

  public void setResourceId(@Nullable String resourceId) {
    this.resourceId = resourceId;
  }

  public @Nullable String getResourceIdQueryParam() {
    return resourceIdQueryParam;
  }

  public void setResourceIdQueryParam(@NonNull String resourceIdQueryParam) {
    this.resourceIdQueryParam = resourceIdQueryParam;
  }

  public @Nullable Long getAuthorizationNotFoundReturnValue() {
    return authorizationNotFoundReturnValue;
  }

  public void setAuthorizationNotFoundReturnValue(@Nullable Long authorizationNotFoundReturnValue) {
    this.authorizationNotFoundReturnValue = authorizationNotFoundReturnValue;
  }
}
