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
package org.operaton.bpm.application;

import org.operaton.bpm.engine.delegate.BaseDelegateExecution;

/**
 * The context of an invocation the process engine makes into a process application, passed to
 * {@link ProcessApplicationInterface#execute(java.util.concurrent.Callable, InvocationContext)}.
 *
 * <p>The process engine creates an instance when it invokes user code, for example a delegate or a listener,
 * for an execution. A process application that overrides the {@code execute} method can use it to find out
 * on whose behalf the invocation is made.</p>
 */
public class InvocationContext {

  protected final BaseDelegateExecution execution;

  public InvocationContext(BaseDelegateExecution execution) {
    this.execution = execution;
  }

  /**
   * Returns the execution the invocation is made for. This is a
   * {@link org.operaton.bpm.engine.delegate.DelegateExecution} for a process instance and a
   * {@link org.operaton.bpm.engine.delegate.DelegateCaseExecution} for a case instance.
   */
  public BaseDelegateExecution getExecution() {
    return execution;
  }

  @Override
  public String toString() {
    return "InvocationContext [execution=%s]".formatted(execution);
  }

}
