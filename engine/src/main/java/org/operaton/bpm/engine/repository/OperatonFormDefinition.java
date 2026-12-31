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

/** An object structure representing an Operaton Form used to present forms to users
 * either when starting a process instance or when assigned to a user task.
 *
 * <p>
 * Operaton Forms are usually composed with the help of a form modeling tool
 * and deployed to the engine along with or separate from other resources, like process
 * definitions.
 * </p>
 *
 * <p>
 * On execution of the process instance a referenced Operaton Form (either through start
 * events or user tasks) is represented by an instance of this class.
 * </p>
 *
 * <p>
 * A form definition has no name, category, diagram resource or history time to live: {@link #getName()},
 * {@link #getCategory()}, {@link #getDiagramResourceName()} and {@link #getHistoryTimeToLive()} throw an
 * {@code UnsupportedOperationException}.
 * </p>
 */
public interface OperatonFormDefinition extends ResourceDefinition {

}
