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
package org.operaton.bpm.engine.impl.cmmn.model;

import java.util.ArrayDeque;
import java.util.Deque;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.delegate.CaseExecutionListener;
import org.operaton.bpm.engine.impl.cmmn.behavior.CmmnActivityBehavior;
import org.operaton.bpm.engine.impl.cmmn.behavior.StageActivityBehavior;
import org.operaton.bpm.engine.impl.core.model.CoreModelElement;

/**
 * @author Roman Smirnov
 *
 */
public @NullMarked class CaseDefinitionBuilder {

  protected CmmnCaseDefinition caseDefinition;
  protected @Nullable CmmnActivity casePlanModel;
  protected Deque<CmmnActivity> activityStack = new ArrayDeque<>();
  protected @Nullable CoreModelElement processElement = caseDefinition;

  public CaseDefinitionBuilder() {
    this(null);
  }

  public CaseDefinitionBuilder(@Nullable String caseDefinitionId) {
    // instantiate case definition
    caseDefinition = new CmmnCaseDefinition(caseDefinitionId);
    activityStack.push(caseDefinition);

    // instantiate casePlanModel of case definition (i.e. outermost stage)
    createActivity(caseDefinitionId);
    behavior(new StageActivityBehavior());
  }

  public CaseDefinitionBuilder createActivity(@Nullable String id) {
    CmmnActivity activity = activityStack.peek().createActivity(id);
    activityStack.push(activity);
    processElement = activity;

    return this;
  }

  public CaseDefinitionBuilder endActivity() {
    activityStack.pop();
    processElement = activityStack.peek();

    return this;
  }

  public CaseDefinitionBuilder behavior(CmmnActivityBehavior behavior) {
    getActivity().setActivityBehavior(behavior);
    return this;
  }

  public CaseDefinitionBuilder autoComplete(boolean autoComplete) {
    getActivity().setProperty("autoComplete", autoComplete);
    return this;
  }

  protected @Nullable CmmnActivity getActivity() {
    return activityStack.peek();
  }

  public CmmnCaseDefinition buildCaseDefinition() {
    return caseDefinition;
  }

  public CaseDefinitionBuilder listener(String eventName, CaseExecutionListener planItemListener) {
    activityStack.peek().addListener(eventName, planItemListener);
    return this;
  }

  public CaseDefinitionBuilder property(String name, @Nullable Object value) {
    activityStack.peek().setProperty(name, value);
    return this;
  }

}
