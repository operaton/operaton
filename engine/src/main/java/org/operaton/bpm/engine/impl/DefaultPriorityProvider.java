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
package org.operaton.bpm.engine.impl;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.ProcessEngineException;
import org.operaton.bpm.engine.impl.context.Context;
import org.operaton.bpm.engine.impl.context.ProcessApplicationContextUtil;
import org.operaton.bpm.engine.impl.core.variable.mapping.value.ParameterValueProvider;
import org.operaton.bpm.engine.impl.persistence.entity.ExecutionEntity;
import org.operaton.bpm.engine.impl.pvm.process.ProcessDefinitionImpl;

/**
 * Represents a default priority provider, which contains some functionality to evaluate the priority.
 * Can be used as base class for other priority providers.
 *
 * @author Christopher Zell <christopher.zell@camunda.com>
 * @param <T> the type of the param to determine the priority
 */
public abstract @NullMarked class DefaultPriorityProvider<T> implements PriorityProvider<T> {

  /**
   * The default priority.
   */
  public static long DEFAULT_PRIORITY;

  /**
   * The default priority in case of resolution failure.
   */
  public static long DEFAULT_PRIORITY_ON_RESOLUTION_FAILURE;

  /**
   * Returns the default priority.
   *
   * @return the default priority
   */
  public long getDefaultPriority() {
    return DEFAULT_PRIORITY;
  }

  /**
   * Returns the default priority in case of resolution failure.
   *
   * @return the default priority
   */
  public long getDefaultPriorityOnResolutionFailure() {
    return DEFAULT_PRIORITY_ON_RESOLUTION_FAILURE;
  }

  /**
   * Evaluates a given value provider with the given execution entity to determine
   * the correct value. The error message heading is used for the error message
   * if the validation fails because the value is no valid priority.
   *
   * @param valueProvider the provider which contains the value
   * @param execution the execution entity
   * @param errorMessageHeading the heading which is used for the error message
   * @return the valid priority value
   */
  protected Long evaluateValueProvider(ParameterValueProvider valueProvider, @Nullable ExecutionEntity execution, String errorMessageHeading) {
    Object value;
    try {
      value = valueProvider.getValue(execution);

    } catch (ProcessEngineException e) {

      if (Context.getProcessEngineConfiguration().isEnableGracefulDegradationOnContextSwitchFailure()
          && isSymptomOfContextSwitchFailure(e, execution)) {

        value = getDefaultPriorityOnResolutionFailure();
        logNotDeterminingPriority(execution, value, e);
      }
      else {
        throw e;
      }
    }

    if (!(value instanceof Number numberValue)) {
      throw new ProcessEngineException("%s: Priority value is not an Integer".formatted(errorMessageHeading));
    }
    else {
      if (isValidLongValue(numberValue)) {
        return numberValue.longValue();
      }
      else {
        throw new ProcessEngineException("%s: Priority value must be either Short, Integer, or Long".formatted(errorMessageHeading));
      }
    }
  }

  @Override
  public long determinePriority(@Nullable ExecutionEntity execution, @Nullable T param, @Nullable String jobDefinitionId) {
    if (param != null || execution != null) {
      Long specificPriority = getSpecificPriority(execution, param, jobDefinitionId);
      if (specificPriority != null) {
        return specificPriority;
      }

      Long processDefinitionPriority = getProcessDefinitionPriority(execution, param);
      if (processDefinitionPriority != null) {
        return processDefinitionPriority;
      }
    }
    return getDefaultPriority();
  }

  /**
   * Returns the priority defined in the specific entity. Like a job definition priority or
   * an activity priority. The result can also be {@code null} in that case the process
   * priority will be used.
   *
   * @param execution the current execution
   * @param param the generic param
   * @param jobDefinitionId the job definition id if related to a job
   * @return the specific priority
   */
  protected abstract @Nullable Long getSpecificPriority(@Nullable ExecutionEntity execution, @Nullable T param, @Nullable String jobDefinitionId);

  /**
   * Returns the priority defined in the process definition. Can also be {@code null}
   * in that case the fallback is the default priority.
   *
   * @param execution the current execution
   * @param param the generic param
   * @return the priority defined in the process definition
   */
  protected abstract @Nullable Long getProcessDefinitionPriority(@Nullable ExecutionEntity execution, @Nullable T param);

  /**
   * Returns the priority which is defined in the given process definition.
   * The priority value is identified with the given propertyKey.
   * Returns {@code null} if the process definition is {@code null} or no priority was defined.
   *
   * @param processDefinition the process definition that should contains the priority
   * @param propertyKey the key which identifies the property
   * @param execution the current execution
   * @param errorMsgHead the error message header which is used if the evaluation fails
   * @return the priority defined in the given process
   */
  protected @Nullable Long getProcessDefinedPriority(@Nullable ProcessDefinitionImpl processDefinition, String propertyKey, @Nullable ExecutionEntity execution, String errorMsgHead) {
    if (processDefinition != null) {
      ParameterValueProvider priorityProvider = (ParameterValueProvider) processDefinition.getProperty(propertyKey);
      if (priorityProvider != null) {
        return evaluateValueProvider(priorityProvider, execution, errorMsgHead);
      }
    }
    return null;
  }
  /**
   * Logs the exception which was thrown if the priority can not be determined.
   *
   * @param execution the current execution entity
   * @param value the current value
   * @param e the exception which was catched
   */
  protected abstract void logNotDeterminingPriority(@Nullable ExecutionEntity execution, Object value, ProcessEngineException e);


  @SuppressWarnings("unused")
  protected boolean isSymptomOfContextSwitchFailure(Throwable t, @Nullable ExecutionEntity contextExecution) {
    // a context switch failure can occur, if the current engine has no PA registration for the deployment
    // subclasses may assert the actual throwable to narrow down the diagnose
    return ProcessApplicationContextUtil.getTargetProcessApplication(contextExecution) == null;
  }

  /**
   * Checks if the given number is a valid long value.
   * @param value the number which should be checked
   * @return true if is a valid long value, false otherwise
   */
  protected boolean isValidLongValue(Number value) {
    return
      value instanceof Short ||
      value instanceof Integer ||
      value instanceof Long;
  }
}
