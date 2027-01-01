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

import org.operaton.bpm.engine.AuthorizationException;
import org.operaton.bpm.engine.BadUserRequestException;
import org.operaton.bpm.engine.authorization.BatchPermissions;
import org.operaton.bpm.engine.authorization.Permissions;
import org.operaton.bpm.engine.authorization.Resources;
import org.operaton.bpm.engine.batch.Batch;

/**
 * Builder to set the retries of the selected external tasks, returned by the selection methods of
 * {@link UpdateExternalTaskRetriesSelectBuilder}.
 *
 * <p>The selection can be extended with the inherited methods, see {@code UpdateExternalTaskRetriesSelectBuilder}
 * for how they combine and for an example. The operation is then executed in one of two ways:</p>
 *
 * <ul>
 *   <li>{@link #set(int)} sets the retries of all selected tasks synchronously, within the calling command.</li>
 *   <li>{@link #setAsync(int)} creates a {@link Batch} and returns immediately. The retries are set later by the
 *   jobs of the batch.</li>
 * </ul>
 *
 * <p>The number of retries determines whether a task can be fetched and whether it has an incident. A task with
 * 0 retries is not fetched by workers anymore. When the retries of a task that has retries left are set to 0, an
 * incident is created for it. When the retries of a task without retries left are set to a value greater than 0,
 * its incident is resolved and the task can be fetched again.</p>
 */
public interface UpdateExternalTaskRetriesBuilder extends UpdateExternalTaskRetriesSelectBuilder {

  /**
   * Sets the retries for external tasks.
   *
   * <p>
   * If the new value is 0 and the task has retries left, a new incident is created. Its message is the error
   * message of the latest failure reported for the task, or {@code null} if there is none.
   * If the old value is 0 and the new value is greater than 0, an existing incident
   * is resolved.
   * </p>
   *
   * @param retries the new number of retries; not negative
   *
   * @throws org.operaton.bpm.engine.exception.NotFoundException
   *   if no external task exists for one of the given external task ids
   * @throws BadUserRequestException
   *   <ul>
   *     <li>If no external tasks are found</li>
   *     <li>If a external task id is set to {@code null}</li>
   *     <li>If {@code retries} is negative</li>
   *     <li>
   *       When the affected instances count exceeds the maximum results limit. A maximum results
   *       limit can be specified with the process engine configuration property
   *       {@code queryMaxResultsLimit} (default {@link Integer#MAX_VALUE}).
   *       Please use the batch operation {@link #setAsync} instead.
   *     </li>
   *   </ul>
   * @throws AuthorizationException thrown if the current user does not possess any of the following permissions:
   *   <ul>
   *     <li>{@link Permissions#UPDATE} on {@link Resources#PROCESS_INSTANCE}</li>
   *     <li>{@link Permissions#UPDATE_INSTANCE} on {@link Resources#PROCESS_DEFINITION}</li>
   *   </ul>
   */
  void set(int retries);

  /**
   * Sets the retries for external tasks asynchronously as batch. The returned batch
   * can be used to track the progress.
   *
   * <p>
   * If the new value is 0 and the task has retries left, a new incident is created. Its message is the error
   * message of the latest failure reported for the task, or {@code null} if there is none.
   * If the old value is 0 and the new value is greater than 0, an existing incident
   * is resolved.
   * </p>
   *
   * <p>An external task id for which no task exists and a negative number of retries are not rejected by this
   * method. They make the jobs of the batch fail.</p>
   *
   * @param retries the new number of retries; not negative
   *
   * @throws BadUserRequestException
   *           If no external tasks are found or if a external task id is set to {@code null}
   *
   * @throws AuthorizationException
   *           if the user has no {@link Permissions#CREATE} or
   *           {@link BatchPermissions#CREATE_BATCH_SET_EXTERNAL_TASK_RETRIES} permission on {@link Resources#BATCH}.
   */
  Batch setAsync(int retries);

}
