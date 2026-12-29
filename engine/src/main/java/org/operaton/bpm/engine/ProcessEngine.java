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
package org.operaton.bpm.engine;

import org.jspecify.annotations.NullMarked;

/**
 * Provides access to all the services that expose the BPM and workflow operations.
 *
 * <ul>
 * <li>
 * <b>{@link org.operaton.bpm.engine.RepositoryService}: </b> Allows the creation of
 * {@link org.operaton.bpm.engine.repository.Deployment}s.</li>
 * <li>
 * <b>{@link org.operaton.bpm.engine.RuntimeService}: </b> Allows the starting of and searching on
 * {@link org.operaton.bpm.engine.runtime.ProcessInstance}s.</li>
 * <li>
 * <b>{@link org.operaton.bpm.engine.TaskService}: </b> Exposes operations to manage human
 * (standalone) {@link org.operaton.bpm.engine.task.Task}s, such as claiming, completing and
 * assigning tasks</li>
 * <li>
 * <b>{@link org.operaton.bpm.engine.IdentityService}: </b> Used for managing
 * {@link org.operaton.bpm.engine.identity.User}s, {@link org.operaton.bpm.engine.identity.Group}s and
 * the relations between them</li>
 * <li>
 * <b>{@link org.operaton.bpm.engine.ManagementService}: </b> Exposes engine admin and
 * maintenance operations</li>
 *  <li>
 * <b>{@link org.operaton.bpm.engine.HistoryService}: </b> Service exposing information about
 * ongoing and past process instances.</li>
 * <li><b>{@link org.operaton.bpm.engine.AuthorizationService}:</b> Service allowing
 * to manage access permissions for users and groups.</li>
 * </ul>
 *
 * <p>
 * Typically, there will be only one central ProcessEngine instance needed in a
 * end-user application. Building a ProcessEngine is done through a
 * {@link ProcessEngineConfiguration} instance and is a costly operation which should be
 * avoided. For that purpose, it is advised to store it in a static field or
 * JNDI location (or something similar). This is a thread-safe object, so no
 * special precautions need to be taken.
 * </p>
 *
 * @author Tom Baeyens
 * @author Joram Barrez
 * @author Daniel Meyer
 */
public @NullMarked interface ProcessEngine extends ProcessEngineServices {

  /** the version of the process engine library */
  String VERSION = "fox";

  /** The name as specified in 'process-engine-name' in
   * the operaton.cfg.xml configuration file.
   * The default name for a process engine is 'default */
  String getName();

  void close();

  ProcessEngineConfiguration getProcessEngineConfiguration();
}
