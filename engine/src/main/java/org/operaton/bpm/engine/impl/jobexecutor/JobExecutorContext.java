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

import java.util.LinkedList;
import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.db.entitymanager.cache.DbEntityCache;
import org.operaton.bpm.engine.impl.persistence.entity.JobEntity;

/**
 * @author Daniel Meyer
 */
public @NullMarked class JobExecutorContext {

  protected List<String> currentProcessorJobQueue = new LinkedList<>();

  /** the currently executed job */
  protected @Nullable JobEntity currentJob;

  /** reusable cache */
  protected @Nullable DbEntityCache entityCache;

  public List<String> getCurrentProcessorJobQueue() {
    return currentProcessorJobQueue;
  }

  public boolean isExecutingExclusiveJob() {
    return currentJob != null && currentJob.isExclusive();
  }

  public void setCurrentJob(@Nullable JobEntity currentJob) {
    this.currentJob = currentJob;
  }

  public @Nullable JobEntity getCurrentJob() {
    return currentJob;
  }

  public @Nullable DbEntityCache getEntityCache() {
    return entityCache;
  }

  public void setEntityCache(@Nullable DbEntityCache entityCache) {
    this.entityCache = entityCache;
  }

}
