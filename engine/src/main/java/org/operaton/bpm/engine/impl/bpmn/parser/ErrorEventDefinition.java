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
package org.operaton.bpm.engine.impl.bpmn.parser;

import java.util.Comparator;

import javax.script.ScriptException;
import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.ProcessEngineException;

/**
 * @author Daniel Meyer
 * @author Ronny Bräunlich
 */
public @NullMarked class ErrorEventDefinition {

  public static final Comparator<ErrorEventDefinition> comparator = (o1, o2) -> o2.getPrecedence().compareTo(o1.getPrecedence());

  protected final @Nullable String handlerActivityId;
  protected @Nullable String errorCode;
  protected Integer precedence =0;
  protected @Nullable String errorCodeVariable;
  protected @Nullable String errorMessageVariable;

  public ErrorEventDefinition(@Nullable String handlerActivityId) {
    this.handlerActivityId=handlerActivityId;
  }

  public @Nullable String getErrorCode() {
    return errorCode;
  }

  public void setErrorCode(@Nullable String errorCode) {
    this.errorCode = errorCode;
  }

  public @Nullable String getHandlerActivityId() {
    return handlerActivityId;
  }

  public Integer getPrecedence() {
    // handlers with error code take precedence over catchall-handlers
    return precedence + (errorCode != null ? 1 : 0);
  }

  public void setPrecedence(Integer precedence) {
    this.precedence = precedence;
  }

  public boolean catchesError(@Nullable String errorCode) {
    return this.errorCode == null || this.errorCode.equals(errorCode);
  }

  public boolean catchesException(Exception ex) {

    if(this.errorCode == null) {
      return false;

    } else {

      // unbox exception
      while ((ex instanceof ProcessEngineException || ex instanceof ScriptException) && ex.getCause() != null) {
        ex = (Exception) ex.getCause();
      }

      // check exception hierarchy
      Class<?> exceptionClass = ex.getClass();
      do {
        if(this.errorCode.equals(exceptionClass.getName())) {
          return true;
        }
        exceptionClass = exceptionClass.getSuperclass();
      } while(exceptionClass != null);

      return false;
    }
  }

  public void setErrorCodeVariable(@Nullable String errorCodeVariable) {
    this.errorCodeVariable = errorCodeVariable;
  }

  public @Nullable String getErrorCodeVariable() {
    return errorCodeVariable;
  }

  public void setErrorMessageVariable(@Nullable String errorMessageVariable) {
    this.errorMessageVariable = errorMessageVariable;
  }

  public @Nullable String getErrorMessageVariable() {
    return errorMessageVariable;
  }
}
