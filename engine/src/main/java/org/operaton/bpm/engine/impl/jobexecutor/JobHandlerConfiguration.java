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
package org.operaton.bpm.engine.impl.jobexecutor;

/**
 * The data a {@link JobHandler} needs to execute one job. It is stored with the job in string form and recreated
 * by {@link JobHandler#newConfiguration(String)} when the job is executed or deleted.
 *
 * @author Thorben Lindhauer
 *
 */
public interface JobHandlerConfiguration {

  /**
   * Returns the string form of this configuration that is stored with the job. The database column holds at most
   * 4000 characters, on Oracle 2000.
   *
   * @return the string that {@link JobHandler#newConfiguration(String)} turns back into a configuration
   */
  String toCanonicalString();
}
