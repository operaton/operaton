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
import org.operaton.bpm.engine.filter.Filter;
import org.operaton.bpm.engine.identity.Group;
import org.operaton.bpm.engine.identity.Tenant;
import org.operaton.bpm.engine.identity.User;
import org.operaton.bpm.engine.impl.persistence.entity.AuthorizationEntity;
import org.operaton.bpm.engine.repository.DecisionDefinition;
import org.operaton.bpm.engine.repository.DecisionRequirementsDefinition;
import org.operaton.bpm.engine.repository.Deployment;
import org.operaton.bpm.engine.repository.ProcessDefinition;
import org.operaton.bpm.engine.runtime.ProcessInstance;
import org.operaton.bpm.engine.task.IdentityLinkType;
import org.operaton.bpm.engine.task.Task;

/**
 * Provider of the default authorizations that the engine creates, updates or deletes when an entity is
 * changed.
 *
 * <p>The engine asks this provider which authorizations go along with a change, for example which
 * permissions the assignee of a task receives. {@link DefaultAuthorizationProvider} is the built-in
 * implementation. Among others, it grants a new user all permissions on itself. It grants the assignee, the
 * owner and every user or group with an identity link to a task the {@code READ} permission and, depending
 * on the configuration, the {@code UPDATE} or {@code TASK_WORK} permission on that task. This is a supported
 * extension point even though it lives in an {@code impl} package.</p>
 *
 * <h2>When it is invoked</h2>
 *
 * <p>The methods are invoked only if authorization is enabled in the process engine configuration. Each call
 * happens inside the command that performs the change. The methods that take a {@link Task} and report a
 * change of the assignee, the owner or an identity link are not invoked for tasks of a case instance.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>Set the provider with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setResourceAuthorizationProvider
 * resourceAuthorizationProvider} before the engine is built. To change the default authorizations of single
 * events only, extend {@code DefaultAuthorizationProvider}. The following provider additionally lets the
 * group {@code management} read every new process instance:</p>
 *
 * <pre>{@code
 * public class ManagementAuthorizationProvider extends DefaultAuthorizationProvider {
 *
 *   public AuthorizationEntity[] newProcessInstance(ProcessInstance processInstance) {
 *     return new AuthorizationEntity[] {
 *       createGrantAuthorization(null, "management", Resources.PROCESS_INSTANCE, processInstance.getId(),
 *           Permissions.READ)
 *     };
 *   }
 * }
 *
 * processEngineConfiguration.setResourceAuthorizationProvider(new ManagementAuthorizationProvider());
 * }</pre>
 *
 * <h2>Implementor's contract</h2>
 *
 * <ul>
 *   <li>One instance serves all threads of an engine. It must be thread-safe.</li>
 *   <li>The engine persists the returned authorizations without checking the permissions of the current
 *   user. An authorization without an id is inserted, one with an id is updated. To extend an existing
 *   authorization instead of creating a second one for the same identity and resource, load it and return
 *   it with the added permissions, as {@code DefaultAuthorizationProvider} does for tasks. The
 *   authorizations returned by the {@code delete} methods are deleted.</li>
 *   <li>Return an empty array if the event requires no authorization.</li>
 *   <li>Exceptions are not caught. They fail the command that performs the change.</li>
 *   <li>Implementations should throw an exception when a specific resource's id is {@code *}, as
 *   {@code *} represents access to all resources/by all users.</li>
 * </ul>
 *
 * @author Daniel Meyer
 */
public @NullMarked interface ResourceAuthorizationProvider {

  // Users /////////////////////////////////////////////

  /**
   * <p>Invoked whenever a new user is created</p>
   *
   * @param user
   *          a newly created user
   * @return a list of authorizations to be automatically added when a new user
   *         is created. Never {@code null}.
   */
  AuthorizationEntity[] newUser(User user);

  /**
   * <p>Invoked whenever a new group is created</p>
   *
   * @param group
   *          a newly created {@link Group}
   * @return a list of authorizations to be automatically added when a new
   *         {@link Group} is created. Never {@code null}.
   */
  AuthorizationEntity[] newGroup(Group group);

  /**
   * <p>
   * Invoked whenever a new tenant is created
   * </p>
   *
   * @param tenant
   *          a newly created {@link Tenant}
   * @return a list of authorizations to be automatically added when a new
   *         {@link Tenant} is created. Never {@code null}.
   */
  AuthorizationEntity[] newTenant(Tenant tenant);

  /**
   * Invoked whenever a user is added to a group.
   *
   * @param groupId
   *          the id of the group to which the user is added
   * @param userId
   *          the id of the user who is added to the group
   * @return a list of authorizations to be automatically added when a user
   *         is added to a group. Never {@code null}.
   */
  AuthorizationEntity[] groupMembershipCreated(String groupId, String userId);

  /**
   * Invoked whenever a user is added to a tenant.
   *
   * @param tenant
   *          the tenant to which the user is added
   * @param user
   *          the user who is added to the tenant
   * @return a list of authorizations to be automatically added when a new
   *         membership is created. Never {@code null}.
   */
  AuthorizationEntity[] tenantMembershipCreated(Tenant tenant, User user);

  /**
   * Invoked whenever a group is added to a tenant.
   *
   * @param tenant
   *          the tenant to which the group is added
   * @param group
   *          the group that is added to the tenant
   * @return a list of authorizations to be automatically added when a new
   *         membership is created. Never {@code null}.
   */
  AuthorizationEntity[] tenantMembershipCreated(Tenant tenant, Group group);

  // Filter ////////////////////////////////////////////////

  /**
   * <p>Invoked whenever a new filter is created</p>
   *
   * @param filter the newly created filter
   * @return a list of authorizations to be automatically added when a new
   *         {@link Filter} is created. Never {@code null}.
   */
  AuthorizationEntity[] newFilter(Filter filter);

  // Deployment //////////////////////////////////////////////

  /**
   * <p>Invoked whenever a new deployment is created</p>
   *
   * @param deployment the newly created deployment
   * @return a list of authorizations to be automatically added when a new
   *         {@link Deployment} is created. Never {@code null}.
   */
  AuthorizationEntity[] newDeployment(Deployment deployment);

  // Process Definition //////////////////////////////////////

  /**
   * <p>Invoked whenever a new process definition is created</p>
   *
   * @param processDefinition the newly created process definition
   * @return a list of authorizations to be automatically added when a new
   *         {@link ProcessDefinition} is created. Never {@code null}.
   */
  AuthorizationEntity[] newProcessDefinition(ProcessDefinition processDefinition);

  // Process Instance ///////////////////////////////////////

  /**
   * <p>Invoked whenever a new process instance is started</p>
   *
   * @param processInstance the newly started process instance
   * @return a list of authorizations to be automatically added when a new
   *         {@link ProcessInstance} is started. Never {@code null}.
   */
  AuthorizationEntity[] newProcessInstance(ProcessInstance processInstance);

  // Task /////////////////////////////////////////////////

  /**
   * <p>Invoked whenever a new task is created</p>
   *
   * @param task the newly created task
   * @return a list of authorizations to be automatically added when a new
   *         {@link Task} is created. Never {@code null}.
   */
  AuthorizationEntity[] newTask(Task task);

  /**
   * Invoked whenever the assignee of a task has been changed.
   *
   * @param task the task on which the assignee has been changed
   * @param oldAssignee the old assignee of the task, {@code null} if the task was unassigned
   * @param newAssignee the new assignee of the task, {@code null} if the assignee has been removed
   *
   * @return a list of authorizations to be automatically added when an
   *          assignee of a task changes. Never {@code null}.
   */
  AuthorizationEntity[] newTaskAssignee(Task task, String oldAssignee, String newAssignee);

  /**
   * Invoked whenever the owner of a task has been changed.
   *
   * @param task the task on which the owner has been changed
   * @param oldOwner the old owner of the task, {@code null} if the task had no owner
   * @param newOwner the new owner of the task, {@code null} if the owner has been removed
   *
   * @return a list of authorizations to be automatically added when the
   *          owner of a task changes. Never {@code null}.
   */
  AuthorizationEntity[] newTaskOwner(Task task, String oldOwner, String newOwner);

  /**
   * Invoked whenever a new user identity link has been added to a task.
   *
   * @param task the task on which a new identity link has been added
   * @param userId the user for which the identity link has been created
   * @param type the type of the identity link (for example {@link IdentityLinkType#CANDIDATE})
   *
   * @return a list of authorizations to be automatically added when
   *          a new user identity link has been added. Never {@code null}.
   */
  AuthorizationEntity[] newTaskUserIdentityLink(Task task, String userId, String type);

  /**
   * Invoked whenever a new group identity link has been added to a task.
   *
   * @param task the task on which a new identity link has been added
   * @param groupId the group for which the identity link has been created
   * @param type the type of the identity link (for example {@link IdentityLinkType#CANDIDATE})
   *
   * @return a list of authorizations to be automatically added when
   *          a new group identity link has been added. Never {@code null}.
   */
  AuthorizationEntity[] newTaskGroupIdentityLink(Task task, String groupId, String type);

  /**
   * Invoked whenever a user identity link of a task has been deleted.
   *
   * @param task the task on which the identity link has been deleted
   * @param userId the user for which the identity link has been deleted
   * @param type the type of the identity link (for example {@link IdentityLinkType#CANDIDATE})
   *
   * @return a list of authorizations to be automatically deleted when
   *          a user identity link has been deleted. Never {@code null}.
   */
  AuthorizationEntity[] deleteTaskUserIdentityLink(Task task, String userId, String type);

  /**
   * Invoked whenever a group identity link of a task has been deleted.
   *
   * @param task the task on which the identity link has been deleted
   * @param groupId the group for which the identity link has been deleted
   * @param type the type of the identity link (for example {@link IdentityLinkType#CANDIDATE})
   *
   * @return a list of authorizations to be automatically deleted when
   *          a group identity link has been deleted. Never {@code null}.
   */
  AuthorizationEntity[] deleteTaskGroupIdentityLink(Task task, String groupId, String type);

  /**
   * <p>Invoked whenever a new decision definition is created.</p>
   *
   * @param decisionDefinition the newly created decision definition
   * @return a list of authorizations to be automatically added when a new
   *         {@link DecisionDefinition} is created. Never {@code null}.
   */
  AuthorizationEntity[] newDecisionDefinition(DecisionDefinition decisionDefinition);

  /**
   * <p>Invoked whenever a new decision requirements definition is created.</p>
   *
   * @param decisionRequirementsDefinition the newly created decision requirements definition
   * @return a list of authorizations to be automatically added when a new
   *         {@link DecisionRequirementsDefinition} is created. Never {@code null}.
   */
  AuthorizationEntity[] newDecisionRequirementsDefinition(DecisionRequirementsDefinition decisionRequirementsDefinition);

}
