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
package org.operaton.bpm.engine.impl.identity;

import java.util.ArrayList;
import java.util.List;

import org.jspecify.annotations.Nullable;


/**
 * Allows to expose the id of the currently authenticated user,
 * his groups and his tenants to the process engine.
 *
 * <p>
 * The current authentication is managed using a Thread Local. The value can
 * be set using {@link #setCurrentAuthentication(String, List)},
 * retrieved using {@link #getCurrentAuthentication()} and cleared
 * using {@link #clearCurrentAuthentication()}.
 * </p>
 *
 * <p>
 * Users typically do not use this class directly but rather use
 * the corresponding Service API methods:
 * </p>
 * <ul>
 * <li></li>
 * </ul>
 *
 * @author Tom Baeyens
 * @author Daniel Meyer
 */
public class Authentication {

  protected @Nullable String authenticatedUserId;
  protected @Nullable List<String> authenticatedGroupIds;
  protected @Nullable List<String> authenticatedTenantIds;

  public Authentication() {
  }

  public Authentication(@Nullable String authenticatedUserId, @Nullable List<String> groupIds) {
    this(authenticatedUserId, groupIds, null);
  }

  public Authentication(@Nullable String authenticatedUserId, @Nullable List<String> authenticatedGroupIds, @Nullable List<String> authenticatedTenantIds) {
    this.authenticatedUserId = authenticatedUserId;

    if (authenticatedGroupIds != null) {
      this.authenticatedGroupIds = new ArrayList<>(authenticatedGroupIds);
    }

    if (authenticatedTenantIds != null) {
      this.authenticatedTenantIds = new ArrayList<>(authenticatedTenantIds);
    }
  }

  public @Nullable List<String> getGroupIds() {
    return authenticatedGroupIds;
  }

  public @Nullable String getUserId() {
    return authenticatedUserId;
  }

  public @Nullable List<String> getTenantIds() {
    return authenticatedTenantIds;
  }

}
