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

import org.operaton.bpm.engine.identity.Group;
import org.operaton.bpm.engine.identity.Tenant;
import org.operaton.bpm.engine.identity.User;
import org.operaton.bpm.engine.impl.interceptor.Session;

/**
 * Session through which the engine creates, changes and deletes users, groups, tenants and memberships.
 *
 * <p>The engine delegates the modifying methods of the {@link org.operaton.bpm.engine.IdentityService} to
 * this type. It complements {@link ReadOnlyIdentityProvider} for identity service implementations which offer
 * read / write access to the user database. This is a supported extension point even though it lives in an
 * {@code impl} package.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>There is no separate registration. A provider is writable if the class that the identity provider
 * session factory reports as its session type implements this interface. See
 * {@link ReadOnlyIdentityProvider} for how the factory is set. The same factory always serves
 * {@code ReadOnlyIdentityProvider} too, so the provider class must implement both interfaces. To adapt the
 * built-in user management, extend
 * {@link org.operaton.bpm.engine.impl.identity.db.DbIdentityServiceProvider}.</p>
 *
 * <p>If the session type does not implement this interface, the identity service is read-only. The methods
 * listed at {@link org.operaton.bpm.engine.IdentityService#isReadOnly()} then throw an
 * {@link UnsupportedOperationException} without calling a provider.</p>
 *
 * <h2>Implementor's contract</h2>
 *
 * <ul>
 *   <li>The session rules of {@link ReadOnlyIdentityProvider} apply: one instance per command context, called
 *   inside a command, flushed and closed with the command context. The engine asks the factory separately
 *   for the read-only and for the writable session. A command that uses both may therefore work with two
 *   instances of the same provider class.</li>
 *   <li>With the exception of {@link #unlockUser(String)}, the engine does not check authorizations before
 *   it calls a provider. The built-in provider checks the {@code CREATE}, {@code UPDATE} and {@code DELETE}
 *   permissions on the affected resource itself. If authorization is enabled, it also stores the default
 *   authorizations supplied by the
 *   {@link org.operaton.bpm.engine.impl.cfg.auth.ResourceAuthorizationProvider}.</li>
 *   <li>Every modifying method returns an {@link IdentityOperationResult}. Its operation tells the engine
 *   what happened, and the engine writes the matching entry to the user operation log. Return
 *   {@link IdentityOperationResult#OPERATION_NONE} if nothing was changed, for example when the entity to
 *   delete does not exist. No entry is written then.</li>
 *   <li>The engine does not catch exceptions thrown by a provider. They fail the current command, roll back
 *   its transaction and reach the caller of the identity service.</li>
 * </ul>
 *
 * @author Daniel Meyer
 *
 */
public interface WritableIdentityProvider extends Session {

  // users /////////////////////////////////////////////////

  /**
   * <p>Returns a new (transient) {@link User} object. The Object is not
   * yet persistent and must be saved using the {@link #saveUser(User)}
   * method.</p>
   *
   * <p>NOTE: the implementation does not validate the uniqueness of the userId
   * parameter at this time.</p>
   *
   * @param userId the id of the new user
   * @return an non-persistent user object.
   */
  User createNewUser(String userId);

  /**
   * Saves a new {@code User} or updates an existing one.
   *
   * <p>The engine has validated the user id against the configured whitelist pattern for user ids before.
   * If the password policy is enabled and the caller did not ask to skip it, the engine has also checked a
   * new password of a {@link org.operaton.bpm.engine.impl.persistence.entity.UserEntity} against the policy.
   * The built-in provider encrypts a new password here.</p>
   *
   * @param user a user created by {@link #createNewUser(String)} or read from this provider
   * @return a result with {@link IdentityOperationResult#OPERATION_CREATE} for a new user and
   *         {@link IdentityOperationResult#OPERATION_UPDATE} for an existing one
   * @throws IdentityProviderException in case an internal error occurs
   */
  IdentityOperationResult saveUser(User user);

  /**
   * Deletes a persistent {@code User} object.
   *
   * <p>The engine has deleted the picture and the identity info entries of the user before. The built-in
   * provider also deletes the group and tenant memberships and the authorizations of the user.</p>
   *
   * @param userId the id of the User object to delete.
   * @return a result with {@link IdentityOperationResult#OPERATION_DELETE}, or with
   *         {@link IdentityOperationResult#OPERATION_NONE} if no such user exists
   * @throws IdentityProviderException in case an internal error occurs
   */
  IdentityOperationResult deleteUser(String userId);

  /**
   * Unlocks a user that was locked after failed login attempts.
   *
   * <p>The engine performs the authorization check before it calls this method. If authorization is enabled,
   * only an administrator may unlock a user, that is a member of a configured admin group such as
   * {@link org.operaton.bpm.engine.authorization.Groups#OPERATON_ADMIN} or a configured admin user. Any other
   * authenticated caller gets an {@link org.operaton.bpm.engine.AuthorizationException} and this method is
   * not invoked.</p>
   *
   * @param userId the id of the User object to unlock.
   * @return a result with {@link IdentityOperationResult#OPERATION_UNLOCK}, or with
   *         {@link IdentityOperationResult#OPERATION_NONE} if the user does not exist or is not locked
   */
  IdentityOperationResult unlockUser(String userId);

  // groups /////////////////////////////////////////////////

  /**
   * <p>Returns a new (transient) {@link Group} object. The Object is not
   * yet persistent and must be saved using the {@link #saveGroup(Group)}
   * method.</p>
   *
   * <p>NOTE: the implementation does not validate the uniqueness of the groupId
   * parameter at this time.</p>
   *
   * @param groupId the id of the new group
   * @return an non-persistent group object.
   */
  Group createNewGroup(String groupId);

  /**
   * Saves a new {@code Group} or updates an existing one.
   *
   * <p>The engine has validated the group id against the configured whitelist pattern for group ids before.</p>
   *
   * @param group a group created by {@link #createNewGroup(String)} or read from this provider
   * @return a result with {@link IdentityOperationResult#OPERATION_CREATE} for a new group and
   *         {@link IdentityOperationResult#OPERATION_UPDATE} for an existing one
   * @throws IdentityProviderException in case an internal error occurs
   */
  IdentityOperationResult saveGroup(Group group);

  /**
   * Deletes a persistent {@code Group} object.
   *
   * <p>The built-in provider also deletes the memberships and the authorizations of the group.</p>
   *
   * @param groupId the id of the group object to delete.
   * @return a result with {@link IdentityOperationResult#OPERATION_DELETE}, or with
   *         {@link IdentityOperationResult#OPERATION_NONE} if no such group exists
   * @throws IdentityProviderException in case an internal error occurs
   */
  IdentityOperationResult deleteGroup(String groupId);

  /**
   * <p>
   * Returns a new (transient) {@link Tenant} object. The Object is not yet
   * persistent and must be saved using the {@link #saveTenant(Tenant)} method.
   * </p>
   *
   * <p>
   * NOTE: the implementation does not validate the uniqueness of the tenantId
   * parameter at this time.
   * </p>
   *
   * @param tenantId
   *          the id of the new tenant
   * @return an non-persistent tenant object.
   */
  Tenant createNewTenant(String tenantId);

  /**
   * Saves a new {@code Tenant} or updates an existing one.
   *
   * <p>The engine has validated the tenant id against the configured whitelist pattern for tenant ids before.</p>
   *
   * @param tenant
   *          a tenant created by {@link #createNewTenant(String)} or read from this provider
   * @return a result with {@link IdentityOperationResult#OPERATION_CREATE} for a new tenant and
   *         {@link IdentityOperationResult#OPERATION_UPDATE} for an existing one
   * @throws IdentityProviderException
   *           in case an internal error occurs
   */
  IdentityOperationResult saveTenant(Tenant tenant);

  /**
   * Deletes a persistent {@code Tenant} object.
   *
   * <p>The built-in provider also deletes the memberships and the authorizations of the tenant.</p>
   *
   * @param tenantId
   *          the id of the tenant object to delete.
   * @return a result with {@link IdentityOperationResult#OPERATION_DELETE}, or with
   *         {@link IdentityOperationResult#OPERATION_NONE} if no such tenant exists
   * @throws IdentityProviderException
   *           in case an internal error occurs
   */
  IdentityOperationResult deleteTenant(String tenantId);

  // Membership ///////////////////////////////////////////////

  /**
   * Creates a membership relation between a user and a group.
   *
   * <p>The call must fail if the user or the group does not exist or if the user is already part of that
   * group. The built-in provider does not look for an existing membership. It relies on the database to
   * reject the duplicate row when the session is flushed.</p>
   *
   * @param userId the id of the user
   * @param groupId id of the group
   * @return a result with {@link IdentityOperationResult#OPERATION_CREATE}
   * @throws IdentityProviderException in case an internal error occurs
   */
  IdentityOperationResult createMembership(String userId, String groupId);

  /**
   * Deletes a membership relation between a user and a group.
   *
   * @param userId the id of the user
   * @param groupId id of the group
   * @return a result with {@link IdentityOperationResult#OPERATION_DELETE}, or with
   *         {@link IdentityOperationResult#OPERATION_NONE} if the user is not a member of the group
   * @throws IdentityProviderException in case an internal error occurs
   */
  IdentityOperationResult deleteMembership(String userId, String groupId);

  /**
   * Creates a membership relation between a tenant and a user.
   *
   * @param tenantId
   *          the id of the tenant
   * @param userId
   *          the id of the user
   * @return the operation result object.
   */
  IdentityOperationResult createTenantUserMembership(String tenantId, String userId);

  /**
   * Creates a membership relation between a tenant and a group.
   *
   * @param tenantId
   *          the id of the tenant
   * @param groupId
   *          the id of the group
   * @return the operation result object.
   */
  IdentityOperationResult createTenantGroupMembership(String tenantId, String groupId);

  /**
   * Deletes a membership relation between a tenant and a user.
   *
   * @param tenantId
   *          the id of the tenant
   * @param userId
   *          the id of the user
   * @return the operation result object
   */
  IdentityOperationResult deleteTenantUserMembership(String tenantId, String userId);

  /**
   * Deletes a membership relation between a tenant and a group.
   *
   * @param tenantId
   *          the id of the tenant
   * @param groupId
   *          the id of the group
   * @return the operation result object.
   */
  IdentityOperationResult deleteTenantGroupMembership(String tenantId, String groupId);

}
