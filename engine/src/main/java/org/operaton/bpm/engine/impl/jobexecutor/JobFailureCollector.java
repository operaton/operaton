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

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.interceptor.CommandContext;
import org.operaton.bpm.engine.impl.interceptor.CommandContextListener;
import org.operaton.bpm.engine.impl.persistence.entity.JobEntity;

public @NullMarked class JobFailureCollector implements CommandContextListener {

  protected @Nullable Throwable failure;
  protected @Nullable JobEntity job;
  protected String jobId;
  protected @Nullable String failedActivityId;

  public JobFailureCollector(String jobId) {
    this.jobId = jobId;
  }

  public void setFailure(Throwable failure) {
    // log failure if not already present
    if (this.failure == null) {
      this.failure = failure;
    }
  }

  public @Nullable Throwable getFailure() {
    return failure;
  }

  @Override
  public void onCommandFailed(CommandContext commandContext, Throwable t) {
    setFailure(t);
  }

  @Override
  public void onCommandContextClose(CommandContext commandContext) {
    // ignore
  }

  public void setJob(JobEntity job) {
    this.job = job;
  }

  public @Nullable JobEntity getJob() {
    return job;
  }

  public String getJobId() {
    return jobId;
  }

  public @Nullable String getFailedActivityId() {
    return failedActivityId;
  }

  public void setFailedActivityId(@Nullable String activityId) {
    this.failedActivityId = activityId;
  }

}
