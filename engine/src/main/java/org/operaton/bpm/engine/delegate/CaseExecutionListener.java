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
package org.operaton.bpm.engine.delegate;

import org.operaton.bpm.engine.runtime.CaseExecution;
import org.operaton.bpm.engine.runtime.CaseInstance;
import org.operaton.bpm.model.cmmn.instance.Stage;
import org.operaton.bpm.model.cmmn.instance.Task;

/**
 * Listener interface implemented by user code which wants to be notified
 * when a state transition happens on a {@link CaseExecution}.
 *
 * <p>A listener is declared with an {@code operaton:caseExecutionListener} extension element of a plan item
 * definition or of the case plan model, which names the implementation by one of {@code class},
 * {@code expression}, {@code delegateExpression} or a nested {@code operaton:script}. Without the
 * {@code event} attribute the listener is registered for all events of the element.</p>
 *
 * <pre>{@code
 * <humanTask id="reviewTask">
 *   <extensionElements>
 *     <operaton:caseExecutionListener event="complete" class="org.example.ReviewCompletedListener" />
 *   </extensionElements>
 * </humanTask>
 * }</pre>
 *
 * <p>When a listener throws an exception, the remaining listeners of the event are not invoked and the
 * operation that caused the state transition fails.</p>
 *
 * <p>
 * The following state transition are supported on a {@link CaseInstance}:
 * </p>
 * <ul>
 * <li>{@link #CREATE}</li>
 * <li>{@link #COMPLETE}</li>
 * <li>{@link #TERMINATE}</li>
 * <li>{@link #SUSPEND}</li>
 * <li>{@link #RE_ACTIVATE}</li>
 * <li>{@link #CLOSE}</li>
 * </ul>
 *
 * <p>
 * And on a {@link CaseExecution} which is not a {@link CaseInstance} and which
 * is associated with a {@link Task} or a {@link Stage} the following state transition
 * are supported:
 * </p>
 * <ul>
 * <li>{@link #CREATE}</li>
 * <li>{@link #ENABLE}</li>
 * <li>{@link #DISABLE}</li>
 * <li>{@link #RE_ENABLE}</li>
 * <li>{@link #START}</li>
 * <li>{@link #MANUAL_START}</li>
 * <li>{@link #COMPLETE}</li>
 * <li>{@link #TERMINATE}</li>
 * <li>{@link #EXIT}</li>
 * <li>{@link #SUSPEND}</li>
 * <li>{@link #RESUME}</li>
 * <li>{@link #PARENT_SUSPEND}</li>
 * <li>{@link #PARENT_RESUME}</li>
 * </ul>
 *
 * <p>
 * On a {@link CaseExecution} which is associated with a milestone the following state transition
 * are supported:
 * </p>
 * <ul>
 * <li>{@link #CREATE}</li>
 * <li>{@link #OCCUR}</li>
 * <li>{@link #TERMINATE}</li>
 * <li>{@link #PARENT_TERMINATE}</li>
 * <li>{@link #SUSPEND}</li>
 * <li>{@link #RESUME}</li>
 * </ul>
 *
 * @author Roman Smirnov
 *
 */
public interface CaseExecutionListener extends DelegateListener<DelegateCaseExecution> {

  String CREATE = "create";
  String ENABLE = "enable";
  String DISABLE = "disable";
  String RE_ENABLE = "reenable";
  String START = "start";
  String MANUAL_START = "manualStart";
  String COMPLETE = "complete";
  String RE_ACTIVATE = "reactivate";
  String TERMINATE = "terminate";
  String EXIT = "exit";
  String PARENT_TERMINATE = "parentTerminate";
  String SUSPEND = "suspend";
  String RESUME = "resume";
  String PARENT_SUSPEND = "parentSuspend";
  String PARENT_RESUME = "parentResume";
  String CLOSE = "close";
  String OCCUR = "occur";

  @Override
  void notify(DelegateCaseExecution caseExecution) throws Exception;

}
