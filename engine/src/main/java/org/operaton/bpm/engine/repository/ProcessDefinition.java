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

import org.operaton.bpm.engine.FormService;
import org.operaton.bpm.engine.runtime.ProcessInstance;

/** An object structure representing an executable process composed of
 * activities and transitions.
 *
 * <p>
 * Business processes are often created with graphical editors that store the
 * process definition in certain file format. These files can be added to a
 * {@link Deployment} artifact, such as for example a Business Archive (.bar)
 * file.
 * </p>
 *
 * <p>
 * At deploy time, the engine will then parse the process definition files to an
 * executable instance of this class, that can be used to start a {@link ProcessInstance}.
 * </p>
 *
 * @author Tom Baeyens
 * @author Joram Barez
 * @author Daniel Meyer
 */
public interface ProcessDefinition extends ResourceDefinition {

  /** description of this process **/
  String getDescription();

  /**
   * Returns true if the start event of this process definition defines a
   * {@link FormService#getStartFormData(String) start form key}.
   */
  boolean hasStartFormKey();

  /**
   * Returns true if the process definition is in suspended state. No process instances can be started from a
   * suspended process definition.
   */
  boolean isSuspended();

  /** Version tag of the process definition. */
  String getVersionTag();


  /**
   * Returns true if the process definition is startable in Tasklist. This is the case unless the
   * {@code isStartableInTasklist} extension attribute of the process is set to {@code false}.
   */
  boolean isStartableInTasklist();
}
