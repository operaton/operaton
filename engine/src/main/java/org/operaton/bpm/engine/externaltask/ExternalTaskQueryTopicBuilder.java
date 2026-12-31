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
package org.operaton.bpm.engine.externaltask;

import java.util.List;
import java.util.Map;

/**
 * Builder to refine the subscription to one topic of a fetch and lock operation, returned by
 * {@link ExternalTaskQueryBuilder#topic(String, long)}.
 *
 * <p>All methods of this interface apply to the current topic only, that is the topic of the latest {@code topic}
 * call. They have two purposes:</p>
 *
 * <ul>
 *   <li>Filters restrict which tasks of the topic are fetched: {@code businessKey}, the {@code processDefinition}
 *   methods, {@code tenantIdIn}, {@code withoutTenantId} and {@code processInstanceVariableEquals}.</li>
 *   <li>The other methods define what is returned with each fetched task of the topic: {@code variables},
 *   {@code localVariables}, {@code enableCustomObjectDeserialization} and {@code includeExtensionProperties}.</li>
 * </ul>
 *
 * <p>Filters of different kinds are combined with AND: a task of the topic is fetched only if it matches all of
 * them. The variable filters are an exception among themselves: a task matches them if its process instance has
 * at least one of the given variables with the given value. Filters never affect other topics. A task is fetched
 * if it matches the subscription to its own topic.</p>
 *
 * <p>The following fetches tasks of the topic {@code "createInvoice"} that belong to the process definition with
 * key {@code "invoice"} and to the tenant {@code "tenant1"}, together with two of their variables. Tasks of the
 * topic {@code "archiveInvoice"} are fetched without restriction and with all variables:</p>
 *
 * <pre>{@code
 * List<LockedExternalTask> tasks = externalTaskService.fetchAndLock(10, "invoiceWorker")
 *   .topic("createInvoice", 60000L)
 *     .processDefinitionKey("invoice")
 *     .tenantIdIn("tenant1")
 *     .variables("amount", "customerId")
 *   .topic("archiveInvoice", 60000L)
 *   .execute();
 * }</pre>
 *
 * <p>See {@link ExternalTaskQueryBuilder} for which tasks are candidates for fetching and what {@code execute()}
 * does.</p>
 *
 * @author Thorben Lindhauer
 *
 */
public interface ExternalTaskQueryTopicBuilder extends ExternalTaskQueryBuilder {

  /**
   * Define variables to fetch with all tasks for the current topic. Calling
   * this method multiple times overrides the previously specified variables.
   *
   * <p>If this method is not called, all variables that are visible from the execution of the task are fetched.
   * They are available with {@link LockedExternalTask#getVariables()}.</p>
   *
   * @param variables the variable names to fetch; names for which no variable exists are ignored; if no names
   *   are given no variables are fetched; {@code null} leaves the variables to fetch unchanged
   */
  ExternalTaskQueryTopicBuilder variables(String... variables);

  /**
   * Define variables to fetch with all tasks for the current topic. Calling
   * this method multiple times overrides the previously specified variables.
   *
   * <p>See {@link #variables(String...)} for the default.</p>
   *
   * @param variables the variable names to fetch; names for which no variable exists are ignored; if the list is
   *   empty no variables are fetched; if {@code null} all variables will be fetched
   */
  ExternalTaskQueryTopicBuilder variables(List<String> variables);

  /**
   * Adds a variable filter to the current topic for every entry of the given map. Calling this method multiple
   * times adds to the previously specified variable filters.
   *
   * <p>See {@link #processInstanceVariableEquals(String, Object)} for the match semantics.</p>
   *
   * @param variables a map of the variable names (keys) and the values to filter by
   */
  ExternalTaskQueryTopicBuilder processInstanceVariableEquals(Map<String, Object> variables);

  /**
   * Adds a variable filter to the current topic: only fetches tasks of a process instance that has a variable
   * with the given name and value. The variable must be set on the process instance itself, not on a
   * sub-scope. Multiple calls to this method add to the existing variable filters. A task matches the
   * variable filters if at least one of them matches its process instance.
   *
   * <p>The filter does not define which variables are fetched with a task, see {@link #variables(String...)}
   * for that.</p>
   *
   * @param name the name of the variable to filter by
   * @param value the value the variable must be equal to
   */
  ExternalTaskQueryTopicBuilder processInstanceVariableEquals(String name, Object value);

  /**
   * Only fetches tasks of the current topic that belong to a process instance with exactly the given
   * business key.
   *
   * @param businessKey the business key to filter by; {@code null} removes the filter
   */
  ExternalTaskQueryTopicBuilder businessKey(String businessKey);

  /**
   * Only fetches tasks of the current topic that belong to the process definition with the given id. Applies in
   * addition to {@link #processDefinitionIdIn(String...)}, it does not replace it.
   *
   * @param processDefinitionId the definition id to filter by; {@code null} removes the filter
   */
  ExternalTaskQueryTopicBuilder processDefinitionId(String processDefinitionId);

  /**
   * Only fetches tasks of the current topic that belong to a process definition with any of the given ids.
   *
   * @param processDefinitionIds the definition ids to filter by; without ids the filter is not applied
   */
  ExternalTaskQueryTopicBuilder processDefinitionIdIn(String... processDefinitionIds);

  /**
   * Only fetches tasks of the current topic that belong to a process definition with the given key, in any
   * version. Applies in addition to {@link #processDefinitionKeyIn(String...)}, it does not replace it.
   *
   * @param processDefinitionKey the definition key to filter by; {@code null} removes the filter
   */
  ExternalTaskQueryTopicBuilder processDefinitionKey(String processDefinitionKey);

  /**
   * Only fetches tasks of the current topic that belong to a process definition with any of the given keys.
   *
   * @param processDefinitionKeys the definition keys to filter by; without keys the filter is not applied
   */
  ExternalTaskQueryTopicBuilder processDefinitionKeyIn(String... processDefinitionKeys);


  /**
   * Only fetches tasks of the current topic that belong to a process definition with a matching version tag.
   * The version tag is compared with SQL {@code LIKE}, so {@code %} and {@code _} in the given value act as
   * wildcards. Tasks of process definitions without a version tag do not match.
   *
   * @param versionTag the version tag to filter by; {@code null} removes the filter
   */
  ExternalTaskQueryTopicBuilder processDefinitionVersionTag(String versionTag);

  /**
   * Filter external tasks only with {@code null} tenant id. Replaces a filter set with
   * {@link #tenantIdIn(String...)}.
   */
  ExternalTaskQueryTopicBuilder withoutTenantId();

  /**
   * Only fetches tasks of the current topic that belong to any of the given tenants. Replaces a filter set with
   * {@link #withoutTenantId()}.
   *
   * @param tenantIds the tenant ids to filter by; without ids the filter is not applied
   */
  ExternalTaskQueryTopicBuilder tenantIdIn(String... tenantIds);

  /**
   * Enable deserialization of variable values that are custom objects. By default, the query
   * will not attempt to deserialize the value of these variables.
   */
  ExternalTaskQueryTopicBuilder enableCustomObjectDeserialization();

  /**
   * Restricts the variables fetched with all tasks for the current topic to local variables, that is variables
   * set on the execution of the external task itself. By default, variables of the parent scopes up to the
   * process instance are fetched as well.
   */
  ExternalTaskQueryTopicBuilder localVariables();

  /**
   * Configure the query to include custom extension properties, if available, for all fetched tasks.
   * They are available with {@link LockedExternalTask#getExtensionProperties()}.
   */
  ExternalTaskQueryTopicBuilder includeExtensionProperties();
}
