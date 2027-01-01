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
package org.operaton.bpm.application;


/**
 * A reference to a process application that can be passed to the process engine and to other applications.
 *
 * <p>The process engine never holds on to the process application object itself. It keeps the reference
 * that was passed when the process application was registered for its deployments, see
 * {@link org.operaton.bpm.engine.ManagementService#registerProcessApplication(String, ProcessApplicationReference)},
 * and resolves it with {@link #getProcessApplication()} each time it invokes code of the process
 * application. This allows a process application to be undeployed, and its classes to be unloaded, while a
 * shared process engine keeps running.</p>
 *
 * <p>A reference is obtained from {@link ProcessApplicationInterface#getReference()}. Its implementation
 * depends on the environment: a servlet process application is referenced by a
 * {@link java.lang.ref.WeakReference}, an EJB process application by a proxy of the session bean.</p>
 *
 * @author Daniel Meyer
 *
 */
public interface ProcessApplicationReference {

  /**
   *
   * @return the name of the process application
   */
  String getName();

  /**
   * Resolves this reference.
   *
   * @return the process application, which may be a proxy; see
   *         {@link ProcessApplicationInterface#getRawObject()}
   * @throws ProcessApplicationUnavailableException
   *           if the process application is unavailable, for example because it has been undeployed
   */
  ProcessApplicationInterface getProcessApplication() throws ProcessApplicationUnavailableException;

}
