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
package org.operaton.bpm.engine.impl.jobexecutor.historycleanup;

import java.util.Date;

import org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;

/**
 * Strategy that determines the batch windows of the history cleanup. A batch window is the time frame in which
 * the history cleanup jobs remove data.
 *
 * <p>The engine asks the manager whenever it schedules or reschedules a history cleanup job, and when a cleanup
 * job checks whether it may run now. The default implementation is {@link DefaultBatchWindowManager}. It reads
 * the batch windows from the {@code historyCleanupBatchWindowStartTime} and
 * {@code historyCleanupBatchWindowEndTime} properties of the engine configuration and from the windows
 * configured per weekday.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>A custom manager is set with {@link ProcessEngineConfigurationImpl#setBatchWindowManager}. This is a
 * supported extension point even though it lives in an {@code impl} package.</p>
 *
 * <h2>Contract for implementations</h2>
 *
 * <p>One manager instance serves all threads of a process engine and must be thread-safe. Not every call happens
 * inside a command, so an implementation must work with the given configuration only. A returned
 * {@link BatchWindow} includes its start and excludes its end.</p>
 *
 * @author Svetlana Dorokhova.
 */
public interface BatchWindowManager {

  /**
   * Returns the batch window that contains the given date or, if there is none, the next batch window that
   * starts after it. The engine uses the start of the returned window as due date of a new history cleanup job,
   * and the window itself to check whether a date lies within a batch window.
   *
   * @return the batch window, or {@code null} if no batch window can be determined
   */
  BatchWindow getCurrentOrNextBatchWindow(Date date, ProcessEngineConfigurationImpl configuration);

  /**
   * Returns the next batch window that starts after the given date, even if the date lies within a batch window.
   * The engine reschedules a history cleanup job to the start of the returned window when the job can no longer
   * run in the current window.
   *
   * @return the batch window, or {@code null} if no batch window can be determined. The engine then logs a
   *         warning and suspends the history cleanup job
   */
  BatchWindow getNextBatchWindow(Date date, ProcessEngineConfigurationImpl configuration);

  /**
   * When true, then for each date, it's possible to determine next batch window.
   *
   * <p>When {@code false}, no date is treated as lying within a batch window, and the engine suspends history
   * cleanup jobs instead of scheduling them for a next batch window.</p>
   */
  boolean isBatchWindowConfigured(ProcessEngineConfigurationImpl configuration);
}
