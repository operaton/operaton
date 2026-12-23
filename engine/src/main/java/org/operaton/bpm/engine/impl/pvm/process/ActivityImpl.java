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
package org.operaton.bpm.engine.impl.pvm.process;

import java.io.Serial;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.operaton.bpm.engine.impl.bpmn.helper.BpmnProperties;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;
import org.operaton.bpm.engine.impl.bpmn.parser.BpmnParse;
import org.operaton.bpm.engine.impl.pvm.PvmActivity;
import org.operaton.bpm.engine.impl.pvm.PvmException;
import org.operaton.bpm.engine.impl.pvm.PvmScope;
import org.operaton.bpm.engine.impl.pvm.PvmTransition;
import org.operaton.bpm.engine.impl.pvm.delegate.ActivityBehavior;


/**
 * @author Tom Baeyens
 * @author Daniel Meyer
 * @author Christopher Zell
 */
public @NullMarked class ActivityImpl extends ScopeImpl implements PvmActivity, HasDIBounds {

  @Serial private static final long serialVersionUID = 1L;

  private List<TransitionImpl> outgoingTransitions = new ArrayList<>();
  private final Map<String, TransitionImpl> namedOutgoingTransitions = new HashMap<>();
  private List<TransitionImpl> incomingTransitions = new ArrayList<>();

  /** the inner behavior of an activity. For activities which are flow scopes,
   * this must be a CompositeActivityBehavior. */
  private transient @Nullable ActivityBehavior activityBehavior;

  /** The start behavior for this activity. */
  protected ActivityStartBehavior activityStartBehavior = ActivityStartBehavior.DEFAULT;

  protected @Nullable ScopeImpl eventScope;
  protected ScopeImpl flowScope;

  protected boolean isScope;

  protected boolean isAsyncBefore;
  protected boolean isAsyncAfter;

  public ActivityImpl(@Nullable String id, ProcessDefinitionImpl processDefinition) {
    super(id, processDefinition);
  }

  @SuppressWarnings("unused")
  public TransitionImpl createOutgoingTransition() {
    return createOutgoingTransition(null);
  }

  public TransitionImpl createOutgoingTransition(@Nullable String transitionId) {
    TransitionImpl transition = new TransitionImpl(transitionId, processDefinition);
    transition.setSource(this);
    outgoingTransitions.add(transition);

    if (transitionId!=null) {
      if (namedOutgoingTransitions.containsKey(transitionId)) {
        throw new PvmException("activity '%s' has duplicate transition '%s'".formatted(id, transitionId));
      }
      namedOutgoingTransitions.put(transitionId, transition);
    }

    return transition;
  }

  @Override
  public @Nullable TransitionImpl findOutgoingTransition(@Nullable String transitionId) {
    return namedOutgoingTransitions.get(transitionId);
  }

  // restricted setters ///////////////////////////////////////////////////////

  @SuppressWarnings("unused")
  protected void setOutgoingTransitions(List<TransitionImpl> outgoingTransitions) {
    this.outgoingTransitions = outgoingTransitions;
  }

  @SuppressWarnings("unused")
  protected void setIncomingTransitions(List<TransitionImpl> incomingTransitions) {
    this.incomingTransitions = incomingTransitions;
  }

  // getters and setters //////////////////////////////////////////////////////

  @Override
  @SuppressWarnings({"unchecked", "rawtypes"})
  public List<PvmTransition> getOutgoingTransitions() {
    return (List) outgoingTransitions;
  }

  @Override
  public @Nullable ActivityBehavior getActivityBehavior() {
    return activityBehavior;
  }

  public void setActivityBehavior(@Nullable ActivityBehavior activityBehavior) {
    this.activityBehavior = activityBehavior;
  }

  @Override
  public ActivityStartBehavior getActivityStartBehavior() {
    return activityStartBehavior;
  }

  public void setActivityStartBehavior(ActivityStartBehavior activityStartBehavior) {
    this.activityStartBehavior = activityStartBehavior;
  }

  @Override
  @SuppressWarnings({"unchecked", "rawtypes"})
  public List<PvmTransition> getIncomingTransitions() {
    return (List) incomingTransitions;
  }

  @Override
  public boolean isScope() {
    return isScope;
  }

  public void setScope(boolean isScope) {
    this.isScope = isScope;
  }

  @Override
  public boolean isAsyncBefore() {
    return isAsyncBefore;
  }

  public void setAsyncBefore(boolean isAsyncBefore) {
    setAsyncBefore(isAsyncBefore, true);
  }

  public void setAsyncBefore(boolean isAsyncBefore, boolean exclusive) {
    if (delegateAsyncBeforeUpdate != null) {
      delegateAsyncBeforeUpdate.updateAsyncBefore(isAsyncBefore, exclusive);
    }
    this.isAsyncBefore = isAsyncBefore;
  }

  @Override
  public boolean isAsyncAfter() {
    return isAsyncAfter;
  }

  public void setAsyncAfter(boolean isAsyncAfter) {
    setAsyncAfter(isAsyncAfter, true);
  }

  public void setAsyncAfter(boolean isAsyncAfter, boolean exclusive) {
    if (delegateAsyncAfterUpdate != null) {
      delegateAsyncAfterUpdate.updateAsyncAfter(isAsyncAfter, exclusive);
    }
    this.isAsyncAfter = isAsyncAfter;
  }

  public @Nullable String getActivityId() {
    return super.getId();
  }

  @Override
  public ScopeImpl getFlowScope() {
    return flowScope;
  }

  @Override
  public @Nullable ScopeImpl getEventScope() {
    return eventScope;
  }

  public void setEventScope(@Nullable ScopeImpl eventScope) {
    if (this.eventScope != null) {
      this.eventScope.getEventActivities().remove(this);
    }

    this.eventScope = eventScope;

    if (eventScope != null) {
      this.eventScope.getEventActivities().add(this);
    }
  }

  @Override
  public PvmScope getLevelOfSubprocessScope() {
    ScopeImpl levelOfSubprocessScope = getFlowScope();
    while(!levelOfSubprocessScope.isSubProcessScope) {
      // cast always possible since process definition is always a sub process scope
      levelOfSubprocessScope = levelOfSubprocessScope.getFlowScope();
    }
    return levelOfSubprocessScope;
  }

  // Graphical information ///////////////////////////////////////////

  protected int x = -1;
  protected int y = -1;
  protected int width = -1;
  protected int height = -1;

  @Override
  public int getX() {
    return x;
  }

  @Override
  public void setX(int x) {
    this.x = x;
  }

  @Override
  public int getY() {
    return y;
  }

  @Override
  public void setY(int y) {
    this.y = y;
  }

  @Override
  public int getWidth() {
    return width;
  }

  @Override
  public void setWidth(int width) {
    this.width = width;
  }

  @Override
  public int getHeight() {
    return height;
  }

  @Override
  public void setHeight(int height) {
    this.height = height;
  }

  public @Nullable ActivityImpl getParentFlowScopeActivity() {
    ScopeImpl scope = getFlowScope();
    if(scope != getProcessDefinition()) {
      return (ActivityImpl) scope;
    }
    else {
      return null;
    }
  }

  /**
   * Indicates whether activity is for compensation.
   *
   * @return true if this activity is for compensation.
   */
  public boolean isCompensationHandler() {
    Boolean isForCompensation = (Boolean) getProperty(BpmnParse.PROPERTYNAME_IS_FOR_COMPENSATION);
    return Boolean.TRUE.equals(isForCompensation);
  }

  /**
   * Find the compensation handler of this activity.
   *
   * @return the compensation handler or <code>null</code>, if this activity has no compensation handler.
   */
  public @Nullable ActivityImpl findCompensationHandler() {
    String compensationHandlerId = (String) getProperty(BpmnParse.PROPERTYNAME_COMPENSATION_HANDLER_ID);
    if(compensationHandlerId != null) {
      return getProcessDefinition().findActivity(compensationHandlerId);
    } else {
      return null;
    }
  }

  /**
   * Indicates whether activity is a multi instance activity.
   *
   * @return true if this activity is a multi instance activity.
   */
  public boolean isMultiInstance() {
    Boolean isMultiInstance = (Boolean) getProperty(BpmnParse.PROPERTYNAME_IS_MULTI_INSTANCE);
    return Boolean.TRUE.equals(isMultiInstance);
  }

  public boolean isTriggeredByEvent() {
    Boolean isTriggeredByEvent = getProperties().get(BpmnProperties.TRIGGERED_BY_EVENT);
    return Boolean.TRUE.equals(isTriggeredByEvent);
  }

  //============================================================================
  //===============================DELEGATES====================================
  //============================================================================
  /**
   * The delegate for the async before attribute update.
   */
  protected transient @Nullable AsyncBeforeUpdate delegateAsyncBeforeUpdate;
  /**
   * The delegate for the async after attribute update.
   */
  protected transient @Nullable AsyncAfterUpdate delegateAsyncAfterUpdate;

  @SuppressWarnings("unused")
  public @Nullable AsyncBeforeUpdate getDelegateAsyncBeforeUpdate() {
    return delegateAsyncBeforeUpdate;
  }

  public void setDelegateAsyncBeforeUpdate(@Nullable AsyncBeforeUpdate delegateAsyncBeforeUpdate) {
    this.delegateAsyncBeforeUpdate = delegateAsyncBeforeUpdate;
  }

  @SuppressWarnings("unused")
  public @Nullable AsyncAfterUpdate getDelegateAsyncAfterUpdate() {
    return delegateAsyncAfterUpdate;
  }

  public void setDelegateAsyncAfterUpdate(@Nullable AsyncAfterUpdate delegateAsyncAfterUpdate) {
    this.delegateAsyncAfterUpdate = delegateAsyncAfterUpdate;
  }

  /**
   * Delegate interface for the asyncBefore property update.
   */
  public interface AsyncBeforeUpdate {
    /**
     * Method which is called if the asyncBefore property should be updated.
     *
     * @param asyncBefore the new value for the asyncBefore flag
     * @param exclusive the exclusive flag
     */
    void updateAsyncBefore(boolean asyncBefore, boolean exclusive);
  }

  /**
   * Delegate interface for the asyncAfter property update
   */
  public interface AsyncAfterUpdate {

    /**
     * Method which is called if the asyncAfter property should be updated.
     *
     * @param asyncAfter the new value for the asyncBefore flag
     * @param exclusive the exclusive flag
     */
    void updateAsyncAfter(boolean asyncAfter, boolean exclusive);
  }
}
