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
package org.operaton.bpm.engine.management;

import org.operaton.bpm.engine.query.Query;

/**
 * A query for the {@link SchemaLogEntry entries} of the database schema log, created with
 * {@link org.operaton.bpm.engine.ManagementService#createSchemaLogQuery()}.
 *
 * <p>The following returns all entries of the schema log, the most recent first:</p>
 *
 * <pre>{@code
 * List<SchemaLogEntry> entries = managementService.createSchemaLogQuery()
 *   .orderByTimestamp().desc()
 *   .list();
 * }</pre>
 *
 * <p>If authorization is enabled, the query only returns entries if the user is a member of the group
 * {@link org.operaton.bpm.engine.authorization.Groups#OPERATON_ADMIN} or has
 * {@link org.operaton.bpm.engine.authorization.SystemPermissions#READ READ} permission on
 * {@link org.operaton.bpm.engine.authorization.Resources#SYSTEM SYSTEM}. Otherwise the result is empty and the count
 * is 0; the query does not throw an {@link org.operaton.bpm.engine.AuthorizationException AuthorizationException}.</p>
 *
 * @author Miklas Boskamp
 *
 */
public interface SchemaLogQuery extends Query<SchemaLogQuery, SchemaLogEntry> {

  /**
   * Only show {@link SchemaLogEntry entries} whose version equals the given version.
   */
  SchemaLogQuery version(String version);

  /**
   * Order by timestamp (needs to be followed by {@link #asc()} or {@link #desc()}).
   */
  SchemaLogQuery orderByTimestamp();
}
