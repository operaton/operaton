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

import java.util.List;

/**
 * A {@link ProcessDefinition} that is called by one or more call activities of another process definition, the
 * calling process definition.
 *
 * <p>Instances are returned by
 * {@link org.operaton.bpm.engine.RepositoryService#getStaticCalledProcessDefinitions(String)}. The properties
 * inherited from {@code ProcessDefinition} describe the called process definition.</p>
 *
 * <p>Only static references are resolved: a call activity is covered if neither its called element nor the
 * version, version tag or tenant id it refers to is given as an expression. The reference is resolved with the
 * binding of the call activity (latest, deployment, version or version tag) when the method is invoked, so with
 * the latest binding the result changes when a new version of the called process is deployed. Not covered are
 * call activities that call a case definition, references for which no process definition is deployed, and
 * called process definitions the authenticated user is not authorized to read.</p>
 */
public interface CalledProcessDefinition extends ProcessDefinition {

  /** Returns the id of the process definition that contains the calling call activities. */
  String getCallingProcessDefinitionId();

  /**
   * Returns the ids of the call activities of the calling process definition that call this process
   * definition. The list contains at least one id and also includes call activities that are nested in
   * subprocesses.
   */
  List<String> getCalledFromActivityIds();

}
