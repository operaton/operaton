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

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

/**
 * @author Roman Smirnov
 *
 */
public @NullMarked class CaseSentryPartImpl extends CmmnSentryPart {

  @Serial private static final long serialVersionUID = 1L;

  protected @Nullable CaseExecutionImpl caseInstance;
  protected @Nullable CaseExecutionImpl caseExecution;
  protected @Nullable CaseExecutionImpl sourceCaseExecution;

  @Override
  public @Nullable CaseExecutionImpl getCaseInstance() {
    return caseInstance;
  }

  @Override
  public void setCaseInstance(@Nullable CmmnExecution caseInstance) {
    this.caseInstance = (CaseExecutionImpl) caseInstance;
  }

  @Override
  public @Nullable CmmnExecution getCaseExecution() {
    return caseExecution;
  }

  @Override
  public void setCaseExecution(@Nullable CmmnExecution caseExecution) {
    this.caseExecution = (CaseExecutionImpl) caseExecution;
  }

  @Override
  public @Nullable CmmnExecution getSourceCaseExecution() {
    return sourceCaseExecution;
  }

  @Override
  public void setSourceCaseExecution(@Nullable CmmnExecution sourceCaseExecution) {
    this.sourceCaseExecution = (CaseExecutionImpl) sourceCaseExecution;
  }

  public String getId() {
    return String.valueOf(System.identityHashCode(this));
  }

  public @Nullable String getCaseInstanceId() {
    if (caseInstance != null) {
      return caseInstance.getId();
    }
    return null;
  }

  public @Nullable String getCaseExecutionId() {
    if (caseExecution != null) {
      return caseExecution.getId();
    }
    return null;
  }

  @Override
  public @Nullable String getSourceCaseExecutionId() {
    if (sourceCaseExecution != null) {
      return sourceCaseExecution.getId();
    }
    return null;
  }

}
