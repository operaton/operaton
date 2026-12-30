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

import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.identity.*;
import org.operaton.bpm.engine.impl.interceptor.CommandContext;
import org.operaton.bpm.engine.impl.interceptor.Session;

/**
 * SPI interface for read-only identity service providers.
 *
 * <p>This interface provides access to a read-only user / group repository. The engine delegates the reading
 * part of the {@link org.operaton.bpm.engine.IdentityService} to this type: the user, group and tenant queries
 * and {@code checkPassword}. It also uses it internally, for example to
 * resolve the groups of a user for the candidate group filters of task and process definition queries.
 * Implement it to connect the engine to an existing user directory. This is a supported extension point even
 * though it lives in an {@code impl} package.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>The engine does not hold a provider instance. It holds a
 * {@link org.operaton.bpm.engine.impl.interceptor.SessionFactory} that creates one. Set the factory with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setIdentityProviderSessionFactory
 * setIdentityProviderSessionFactory} before the engine is built, typically in
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#preInit ProcessEnginePlugin#preInit}. The LDAP
 * identity provider plugin replaces the built-in provider this way. If no factory is set, the engine uses the
 * database-backed {@link org.operaton.bpm.engine.impl.identity.db.DbIdentityServiceProvider}.</p>
 *
 * <pre>{@code
 * public class DirectoryIdentityProviderFactory implements SessionFactory {
 *
 *   public Class<?> getSessionType() {
 *     return DirectoryIdentityProvider.class;
 *   }
 *
 *   public Session openSession() {
 *     return new DirectoryIdentityProvider();
 *   }
 * }
 *
 * // in ProcessEnginePlugin#preInit
 * processEngineConfiguration.setIdentityProviderSessionFactory(new DirectoryIdentityProviderFactory());
 * }</pre>
 *
 * <p>During engine startup the factory is registered for {@code ReadOnlyIdentityProvider}. It is registered
 * for {@link WritableIdentityProvider} as well if the class returned by {@code getSessionType()} implements
 * that interface. Otherwise the identity service is read-only:
 * {@link org.operaton.bpm.engine.IdentityService#isReadOnly()} returns {@code true} and its modifying methods
 * throw an {@link UnsupportedOperationException}.</p>
 *
 * <h2>Implementor's contract</h2>
 *
 * <ul>
 *   <li>A provider is a {@link Session}. The engine opens it through the factory the first time a command asks
 *   for it and keeps it for the rest of that command context. It is used by one thread only and may hold
 *   state, such as a connection to the directory. The factory is shared by all threads and must be
 *   thread-safe.</li>
 *   <li>All methods are called inside a command, so
 *   {@link org.operaton.bpm.engine.impl.context.Context#getCommandContext()} is available.</li>
 *   <li>When the command context closes, the engine calls {@code flush()} if the command did not fail, and
 *   then always {@code close()}. Release resources in {@code close()}.</li>
 *   <li>The engine does not catch exceptions thrown by a provider. They fail the current command and reach
 *   the caller of the engine API. Report failures of the user directory as
 *   {@link IdentityProviderException}.</li>
 *   <li>The engine does not check authorizations before it calls a provider. The built-in provider checks
 *   the {@code READ} permission on the user, group or tenant itself and restricts its queries
 *   accordingly.</li>
 * </ul>
 *
 * @author Daniel Meyer
 *
 * @see WritableIdentityProvider
 */
public interface ReadOnlyIdentityProvider extends Session {

  // users ////////////////////////////////////////

  /**
   * Returns the user with the given id.
   *
   * @return the user, or {@code null} if no such user exists
   * @throws IdentityProviderException in case an error occurs
   */
  @Nullable User findUserById(String userId);


  /**
   * Returns a new user query for callers of the engine API.
   *
   * <p>Invoked for {@link org.operaton.bpm.engine.IdentityService#createUserQuery()}. The query is handed out
   * and evaluated after the current command has ended, so it must be able to open a command of its own. The
   * built-in provider passes it the command executor of the engine for that purpose.</p>
   *
   * @throws IdentityProviderException in case an error occurs
   */
  UserQuery createUserQuery();

  /**
   * Returns a new user query for use inside a running command.
   *
   * <p>In contrast to {@link #createUserQuery()}, the query needs no command executor. The built-in
   * providers return a query that is evaluated in the command context of the calling thread, and use it for
   * their own lookups.</p>
   *
   * @param commandContext the current command context
   * @throws IdentityProviderException in case an error occurs
   */
  UserQuery createUserQuery(CommandContext commandContext);

  /**
   * Creates a {@link NativeUserQuery} that allows to select users with native queries.
   *
   * <p>Invoked for {@link org.operaton.bpm.engine.IdentityService#createNativeUserQuery()}. The query of the
   * built-in provider runs SQL against the identity tables of the engine and requires a provider that
   * extends {@link org.operaton.bpm.engine.impl.identity.db.DbReadOnlyIdentityServiceProvider}.</p>
   */
  NativeUserQuery createNativeUserQuery();

  /**
   * Checks whether the given password is the password of the given user.
   *
   * <p>Invoked for {@link org.operaton.bpm.engine.IdentityService#checkPassword(String, String)}, which passes
   * its arguments on unchecked. The built-in providers return {@code false} for an unknown user and for a
   * {@code null} password. {@link org.operaton.bpm.engine.impl.identity.db.DbIdentityServiceProvider} also
   * counts failed attempts here and returns {@code false} while the user is locked.</p>
   *
   * @param userId the id of the user, may be {@code null}
   * @param password the plain text password to verify, may be {@code null}
   * @return {@code true} if the password matches the password of the user
   * @throws IdentityProviderException in case an error occurs
   */
  boolean checkPassword(@Nullable String userId, @Nullable String password);

  // groups //////////////////////////////////////

  /**
   * Returns the group with the given id.
   *
   * @return the group, or {@code null} if no such group exists
   * @throws IdentityProviderException in case an error occurs
   */
  @Nullable Group findGroupById(String groupId);

  /**
   * Returns a new group query for callers of the engine API.
   *
   * <p>Invoked for {@link org.operaton.bpm.engine.IdentityService#createGroupQuery()} and by the engine itself
   * to look up the groups of a user. See {@link #createUserQuery()} for the requirements.</p>
   *
   * @throws IdentityProviderException in case an error occurs
   */
  GroupQuery createGroupQuery();

  /**
   * Returns a new group query for use inside a running command.
   *
   * <p>See {@link #createUserQuery(CommandContext)} for the difference to {@link #createGroupQuery()}.</p>
   *
   * @param commandContext the current command context
   * @throws IdentityProviderException in case an error occurs
   */
  GroupQuery createGroupQuery(CommandContext commandContext);

  // tenants //////////////////////////////////////

  /**
   * Returns the tenant with the given id.
   *
   * @return the tenant, or {@code null} if no such tenant exists
   * @throws IdentityProviderException
   *           in case an error occurs
   */
  @Nullable Tenant findTenantById(String tenantId);

  /**
   * Returns a new tenant query for callers of the engine API.
   *
   * <p>Invoked for {@link org.operaton.bpm.engine.IdentityService#createTenantQuery()}. See
   * {@link #createUserQuery()} for the requirements.</p>
   *
   * @throws IdentityProviderException
   *           in case an error occurs
   */
  TenantQuery createTenantQuery();

  /**
   * Returns a new tenant query for use inside a running command.
   *
   * <p>See {@link #createUserQuery(CommandContext)} for the difference to {@link #createTenantQuery()}.</p>
   *
   * @param commandContext the current command context
   * @throws IdentityProviderException
   *           in case an error occurs
   */
  TenantQuery createTenantQuery(CommandContext commandContext);

}
