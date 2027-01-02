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

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.history.HistoricProcessInstanceQuery;
import org.operaton.bpm.engine.runtime.ProcessInstanceQuery;

public @NullMarked interface UpdateExternalTaskRetriesSelectBuilder {

  /**
   * Selects a list of external tasks with the given list of ids.
   */
  UpdateExternalTaskRetriesBuilder externalTaskIds(@Nullable List<@Nullable String> externalTaskIds);

  /**
   * Selects a list of external tasks with the given list of ids.
   */
  UpdateExternalTaskRetriesBuilder externalTaskIds(@Nullable String @Nullable... externalTaskIds);

  /**
   * Selects a list of external tasks with the given list of process instances ids.
   */
  UpdateExternalTaskRetriesBuilder processInstanceIds(@Nullable List<@Nullable String> processInstanceIds);

  /**
   * Selects a list of external tasks with the given list of process instances ids.
   */
  UpdateExternalTaskRetriesBuilder processInstanceIds(@Nullable String @Nullable... processInstanceIds);

  /**
   * Selects a list of external tasks with the given external task query.
   */
  UpdateExternalTaskRetriesBuilder externalTaskQuery(@Nullable ExternalTaskQuery externalTaskQuery);

  /**
   * Selects a list of external tasks with the given process instance query.
   */
  UpdateExternalTaskRetriesBuilder processInstanceQuery(@Nullable ProcessInstanceQuery processInstanceQuery);

  /**
   * Selects a list of external tasks with the given historic process instance query.
   */
  UpdateExternalTaskRetriesBuilder historicProcessInstanceQuery(@Nullable HistoricProcessInstanceQuery historicProcessInstanceQuery);

}
