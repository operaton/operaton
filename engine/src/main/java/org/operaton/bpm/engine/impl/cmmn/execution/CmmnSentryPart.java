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
package org.operaton.bpm.engine.impl.cmmn.execution;

import java.io.Serial;
import java.io.Serializable;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

/**
 * @author Roman Smirnov
 *
 */
public abstract @NullMarked class CmmnSentryPart implements Serializable {

  @Serial private static final long serialVersionUID = 1L;

  protected @Nullable String type;
  protected @Nullable String sentryId;
  protected @Nullable String standardEvent;
  protected @Nullable String source;
  protected @Nullable String variableEvent;
  protected @Nullable String variableName;
  protected boolean satisfied;

  public abstract @Nullable CmmnExecution getCaseInstance();

  public abstract void setCaseInstance(@Nullable CmmnExecution caseInstance);

  public abstract @Nullable CmmnExecution getCaseExecution();

  public abstract void setCaseExecution(@Nullable CmmnExecution caseExecution);

  public @Nullable String getSentryId() {
    return sentryId;
  }

  public void setSentryId(@Nullable String sentryId) {
    this.sentryId = sentryId;
  }

  public @Nullable String getType() {
    return type;
  }

  public void setType(@Nullable String type) {
    this.type = type;
  }

  public @Nullable String getSource() {
    return source;
  }

  public void setSource(@Nullable String source) {
    this.source = source;
  }

  /**
   * @deprecated since 7.4 A new instance of a sentry
   * does not reference the source case execution id anymore.
   */
  @Deprecated(since = "1.0", forRemoval = true)
  public abstract @Nullable String getSourceCaseExecutionId();

  /**
   * @deprecated since 7.4 A new instance of a sentry
   * does not reference the source case execution id anymore.
   */
  @Deprecated(since = "1.0", forRemoval = true)
  public abstract @Nullable CmmnExecution getSourceCaseExecution();

  /**
   * @deprecated since 7.4 A new instance of a sentry
   * does not reference the source case execution id anymore.
   */
  @Deprecated(since = "1.0", forRemoval = true)
  public abstract void setSourceCaseExecution(@Nullable CmmnExecution sourceCaseExecution);

  public @Nullable String getStandardEvent() {
    return standardEvent;
  }

  public void setStandardEvent(@Nullable String standardEvent) {
    this.standardEvent = standardEvent;
  }

  public boolean isSatisfied() {
    return satisfied;
  }

  public void setSatisfied(boolean satisfied) {
    this.satisfied = satisfied;
  }

  public @Nullable String getVariableEvent() {
    return variableEvent;
  }

  public void setVariableEvent(@Nullable String variableEvent) {
    this.variableEvent = variableEvent;
  }

  public @Nullable String getVariableName() {
    return variableName;
  }

  public void setVariableName(@Nullable String variableName) {
    this.variableName = variableName;
  }

}
