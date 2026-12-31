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

import org.operaton.bpm.engine.history.HistoricProcessInstanceQuery;
import org.operaton.bpm.engine.runtime.ProcessInstanceQuery;

/**
 * Builder to select the external tasks whose retries are to be set, obtained from
 * {@link org.operaton.bpm.engine.ExternalTaskService#updateRetries()}.
 *
 * <p>The selection methods can be combined. The retries are then set for all external tasks that are selected by
 * at least one of them: the tasks with the given ids, the tasks found by the external task query, and all
 * external tasks of the process instances that are given by id or found by one of the process instance queries.
 * Calling a selection method again replaces what was selected with that method before.</p>
 *
 * <p>Every selection method returns an {@link UpdateExternalTaskRetriesBuilder}, on which the selection is
 * extended or the retries are set. The following gives three retries to the tasks of one topic that have no
 * retries left, and to the tasks of one process instance:</p>
 *
 * <pre>{@code
 * externalTaskService.updateRetries()
 *   .externalTaskQuery(externalTaskService.createExternalTaskQuery().topicName("createInvoice").noRetriesLeft())
 *   .processInstanceIds(processInstance.getId())
 *   .set(3);
 * }</pre>
 *
 * <p>The given queries are executed when the retries are set. If authorization checks are enabled, they find
 * only the tasks and process instances the authenticated user is permitted to read.</p>
 */
public interface UpdateExternalTaskRetriesSelectBuilder {

  /**
   * Selects the external tasks with the given ids.
   *
   * @param externalTaskIds the ids of the tasks; {@code null} is treated as an empty list
   */
  UpdateExternalTaskRetriesBuilder externalTaskIds(List<String> externalTaskIds);

  /**
   * Selects the external tasks with the given ids.
   *
   * @param externalTaskIds the ids of the tasks; {@code null} is treated as an empty list
   */
  UpdateExternalTaskRetriesBuilder externalTaskIds(String... externalTaskIds);

  /**
   * Selects all external tasks of the process instances with the given ids.
   *
   * @param processInstanceIds the ids of the process instances; {@code null} is treated as an empty list
   */
  UpdateExternalTaskRetriesBuilder processInstanceIds(List<String> processInstanceIds);

  /**
   * Selects all external tasks of the process instances with the given ids.
   *
   * @param processInstanceIds the ids of the process instances; {@code null} is treated as an empty list
   */
  UpdateExternalTaskRetriesBuilder processInstanceIds(String... processInstanceIds);

  /**
   * Selects the external tasks found by the given external task query.
   */
  UpdateExternalTaskRetriesBuilder externalTaskQuery(ExternalTaskQuery externalTaskQuery);

  /**
   * Selects all external tasks of the process instances found by the given process instance query.
   */
  UpdateExternalTaskRetriesBuilder processInstanceQuery(ProcessInstanceQuery processInstanceQuery);

  /**
   * Selects all external tasks of the process instances found by the given historic process instance query.
   * Process instances that are no longer running have no external tasks and do not contribute to the selection.
   */
  UpdateExternalTaskRetriesBuilder historicProcessInstanceQuery(HistoricProcessInstanceQuery historicProcessInstanceQuery);

}
