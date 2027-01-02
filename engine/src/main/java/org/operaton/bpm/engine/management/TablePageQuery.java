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



/**
 * Allows programmatic querying of {@link TablePage}s. A query is created with
 * {@link org.operaton.bpm.engine.ManagementService#createTablePageQuery()}.
 *
 * @author Joram Barrez
 */
public interface TablePageQuery {

  /**
   * The name of the table of which a page must be fetched.
   */
  TablePageQuery tableName(String tableName);

  /**
   * Orders the resulting table page rows by the given column in ascending order.
   */
  TablePageQuery orderAsc(String column);

  /**
   * Orders the resulting table page rows by the given column in descending order.
   */
  TablePageQuery orderDesc(String column);

  /**
   * Executes the query and returns the {@link TablePage}.
   *
   * @param firstResult the index of the first row to return, starting at 0
   * @param maxResults the maximum number of rows to return
   * @throws org.operaton.bpm.engine.AuthorizationException
   *          if the user is not a member of the group
   *          {@link org.operaton.bpm.engine.authorization.Groups#OPERATON_ADMIN}.
   */
  TablePage listPage(int firstResult, int maxResults);
}
