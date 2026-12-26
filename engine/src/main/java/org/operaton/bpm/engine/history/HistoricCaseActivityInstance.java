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
package org.operaton.bpm.engine.history;

import java.util.Date;
import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

/**
 * Represents one execution of a case activity which is stored permanent for statistics, audit and other business intelligence purposes.
 *
 * @author Sebastian Menski
 */
public @NullMarked interface HistoricCaseActivityInstance {

   /** The id of the case activity instance (== as the id of the runtime activity). */
   String getId();

   /** The id of the parent case activity instance. */
   @Nullable String getParentCaseActivityInstanceId();

   /** The unique identifier of the case activity in the case. */
   String getCaseActivityId();

   /** The display name for the case activity. */
   @Nullable String getCaseActivityName();

   /** The display type for the case activity. */
   @Nullable String getCaseActivityType();

   /** The case definition reference. */
   String getCaseDefinitionId();

   /** The case instance reference. */
   String getCaseInstanceId();

   /** The case execution reference. */
   @Nullable String getCaseExecutionId();

   /** The corresponding task in case of a human task activity. */
   @Nullable String getTaskId();

   /** The corresponding process in case of a process task activity. */
   @Nullable String getCalledProcessInstanceId();

   /** The corresponding case in case of a case task activity. */
   @Nullable String getCalledCaseInstanceId();

   /**
    * The id of the tenant this historic case activity instance belongs to. Can be <code>null</code>
    * if the historic case activity instance belongs to no single tenant.
    */
   @Nullable String getTenantId();

   /** The time when the case activity was created. */
   Date getCreateTime();

   /** The time when the case activity ended */
   @Nullable Date getEndTime();

   /** Difference between {@link #getEndTime()} and {@link #getCreateTime()}.  */
   @Nullable Long getDurationInMillis();

   /** Check if the case activity is required. */
   boolean isRequired();

    /** Check if the case activity is available. */
   boolean isAvailable();

   /** Check if the case activity is enabled. */
   boolean isEnabled();

   /** Check if the case activity is disabled. */
   boolean isDisabled();

   /** Check if the case activity is active. */
   boolean isActive();

   /** Check if the case activity is completed. */
   boolean isCompleted();

   /** Check if the case activity is terminated. */
   boolean isTerminated();

}
