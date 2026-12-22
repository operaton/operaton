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

import java.io.Serial;


/**
 * Exception that is thrown when the process engine discovers a mismatch between the
 * database schema version and the engine version.
 *
 * <p>
 * The check is done when the engine is created in {@link ProcessEngineConfiguration#buildProcessEngine()}.
 * </p>
 *
 * @author Tom Baeyens
 */
@SuppressWarnings("unused")
public @NullMarked class WrongDbException extends ProcessEngineException {

  @Serial private static final long serialVersionUID = 1L;

  final String libraryVersion;
  final String dbVersion;

  public WrongDbException(String libraryVersion, String dbVersion) {
    this("version mismatch: Operaton library version is '%s', db version is %s Hint: Set <property name=\"databaseSchemaUpdate\" to value=\"true\" or value=\"create-drop\" (use create-drop for testing only!) in bean processEngineConfiguration in operaton.cfg.xml for automatic schema creation".formatted(libraryVersion, dbVersion),
        libraryVersion, dbVersion);
  }

  public WrongDbException(String exceptionMessage, String libraryVersion, String dbVersion) {
    super(exceptionMessage);
    this.libraryVersion = libraryVersion;
    this.dbVersion = dbVersion;
  }

  /**
   * The version of the Operaton library used.
   */
  public String getLibraryVersion() {
    return libraryVersion;
  }

  /**
   * The version of the Operaton library that was used to create the database schema.
   */
  public String getDbVersion() {
    return dbVersion;
  }
}
