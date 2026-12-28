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
package org.operaton.bpm.engine.impl.cmmn.transformer;

import java.util.List;

import org.operaton.bpm.engine.impl.cmmn.model.CmmnActivity;
import org.operaton.bpm.engine.impl.cmmn.model.CmmnCaseDefinition;
import org.operaton.bpm.engine.impl.cmmn.model.CmmnSentryDeclaration;
import org.operaton.bpm.model.cmmn.instance.Case;
import org.operaton.bpm.model.cmmn.instance.CasePlanModel;
import org.operaton.bpm.model.cmmn.instance.CaseTask;
import org.operaton.bpm.model.cmmn.instance.DecisionTask;
import org.operaton.bpm.model.cmmn.instance.Definitions;
import org.operaton.bpm.model.cmmn.instance.EventListener;
import org.operaton.bpm.model.cmmn.instance.HumanTask;
import org.operaton.bpm.model.cmmn.instance.Milestone;
import org.operaton.bpm.model.cmmn.instance.PlanItem;
import org.operaton.bpm.model.cmmn.instance.ProcessTask;
import org.operaton.bpm.model.cmmn.instance.Sentry;
import org.operaton.bpm.model.cmmn.instance.Stage;
import org.operaton.bpm.model.cmmn.instance.Task;

/**
 * Listener that is notified about each CMMN element the engine transforms and can adjust the result.
 *
 * <p>The engine transforms a CMMN resource into its executable model: a {@link CmmnCaseDefinition} with
 * {@link CmmnActivity} and {@link CmmnSentryDeclaration} objects. After the engine has transformed an element, it
 * invokes the matching method of every registered listener with the model API element and the object created for
 * it. A listener can read the element and change the created object, for example add a case execution
 * listener.</p>
 *
 * <h2>Invocation</h2>
 *
 * <p>Listeners are invoked on every transformation of a CMMN resource. That is when the resource is deployed,
 * and again each time a case definition has to be loaded into the deployment cache, for example after an engine
 * restart or after the definition was evicted from the cache. The changes a listener makes to the model are not
 * stored in the database. A listener must therefore produce the same result on every transformation.</p>
 *
 * <p>A method is invoked after the engine has transformed the element itself. For a stage, the plan items and
 * sentries it contains are reported before {@code transformStage}. For a case, {@code transformCasePlanModel}
 * follows the content of the case plan model and is itself followed by {@code transformCase}.
 * {@code transformRootElement} comes last.</p>
 *
 * <p>For each element the listeners are invoked in this order:</p>
 * <ol>
 * <li>the listeners of the {@code customPreCmmnTransformListeners} property, in list order</li>
 * <li>the listeners the engine registers itself for history and metrics</li>
 * <li>the listeners of the {@code customPostCmmnTransformListeners} property, in list order</li>
 * </ol>
 *
 * <h2>Registration</h2>
 *
 * <p>Listeners are registered with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPreCmmnTransformListeners(List)}
 * or
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPostCmmnTransformListeners(List)}
 * before the process engine is built, typically in
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#preInit ProcessEnginePlugin.preInit}. The engine
 * reads both lists once while it is built. They have no effect if CMMN is disabled in the configuration.</p>
 *
 * <h2>Contract for implementations</h2>
 *
 * <ul>
 * <li>All methods have an empty default implementation. Implement this interface directly and override only the
 * methods you need, which also keeps the implementation robust to methods added in the future.
 * {@link AbstractCmmnTransformListener} is deprecated.</li>
 * <li>One listener instance is used for all transformations of the process engine and can be invoked by several
 * threads at the same time. Implementations must be stateless or thread-safe.</li>
 * <li>The methods are invoked inside the command that deploys the resource or that needs the case
 * definition.</li>
 * <li>An exception thrown by a listener is wrapped in a {@link org.operaton.bpm.engine.ProcessEngineException}.
 * The deployment, or the command that needed the case definition, fails.</li>
 * </ul>
 *
 * <p>This interface is a supported extension point although it lives in an {@code impl} package.</p>
 *
 * @author Sebastian Menski
 *
 */
public interface CmmnTransformListener {

  /**
   * Invoked once per CMMN resource, after all other methods of this listener.
   *
   * @param caseDefinitions all case definitions transformed from the resource
   */
  default void transformRootElement(Definitions definitions, List<? extends CmmnCaseDefinition> caseDefinitions) {
  }

  /**
   * Invoked for each case after its case plan model and everything the case plan model contains have been transformed.
   *
   * <p>The listener can still change the case definition, for example its key or name. The id and the version of
   * the case definition are assigned after the transformation and are not set yet.</p>
   *
   * @param caseDefinition the case definition created for the case
   */
  default void transformCase(Case element, CmmnCaseDefinition caseDefinition) {
  }

  /**
   * Invoked when a case plan model has been transformed.
   *
   * <p>This is the method the engine invokes. Its default implementation delegates to
   * {@link #transformCasePlanModel(org.operaton.bpm.model.cmmn.instance.CasePlanModel, CmmnActivity)}.</p>
   *
   * @deprecated Use {@link #transformCasePlanModel(org.operaton.bpm.model.cmmn.instance.CasePlanModel, CmmnActivity)} instead.
   */
  @Deprecated(forRemoval = true, since = "1.0")
  default void transformCasePlanModel(org.operaton.bpm.model.cmmn.impl.instance.CasePlanModel casePlanModel, CmmnActivity caseActivity) {
    transformCasePlanModel((org.operaton.bpm.model.cmmn.instance.CasePlanModel) casePlanModel, caseActivity);
  }

  /**
   * Invoked when a case plan model has been transformed.
   *
   * <p>The stages, plan items and sentries the case plan model contains have been reported before, and
   * {@link #transformCase} follows. The engine does not invoke this method directly. It invokes the deprecated
   * overload, whose default implementation delegates to this method. If an implementation overrides the deprecated
   * overload, this method is only invoked if that override delegates to it.</p>
   *
   * @param caseActivity the activity created for the case plan model, a child of the case definition
   */
  default void transformCasePlanModel(CasePlanModel casePlanModel, CmmnActivity caseActivity) {
  }

  /**
   * Invoked for each plan item that references a human task, after the activity for the plan item is created.
   *
   * @param caseActivity the activity created for the plan item, a child of the activity of the enclosing stage or
   *          case plan model
   */
  default void transformHumanTask(PlanItem planItem, HumanTask humanTask, CmmnActivity caseActivity) {
  }

  /**
   * Invoked for each plan item that references a process task, after the activity for the plan item is created.
   *
   * @param caseActivity the activity created for the plan item, a child of the activity of the enclosing stage or
   *          case plan model
   */
  default void transformProcessTask(PlanItem planItem, ProcessTask processTask, CmmnActivity caseActivity) {
  }

  /**
   * Invoked for each plan item that references a case task, after the activity for the plan item is created.
   *
   * @param caseActivity the activity created for the plan item, a child of the activity of the enclosing stage or
   *          case plan model
   */
  default void transformCaseTask(PlanItem planItem, CaseTask caseTask, CmmnActivity caseActivity) {
  }

  /**
   * Invoked for each plan item that references a decision task, after the activity for the plan item is created.
   *
   * @param caseActivity the activity created for the plan item, a child of the activity of the enclosing stage or
   *          case plan model
   */
  default void transformDecisionTask(PlanItem planItem, DecisionTask decisionTask, CmmnActivity caseActivity) {
  }

  /**
   * Invoked for each plan item that references a plain task, after the activity for the plan item is created.
   *
   * <p>A plain task is a {@code task} element that is not a human task, process task, case task or decision
   * task. Those are reported to their own methods only.</p>
   *
   * @param caseActivity the activity created for the plan item, a child of the activity of the enclosing stage or
   *          case plan model
   */
  default void transformTask(PlanItem planItem, Task task, CmmnActivity caseActivity) {
  }

  /**
   * Invoked for each plan item that references a stage, after the content of the stage has been transformed.
   *
   * <p>The sentries and plan items of the stage have been reported before. The case plan model is not reported to
   * this method but to {@code transformCasePlanModel}.</p>
   *
   * @param caseActivity the activity created for the plan item, a child of the activity of the enclosing stage or
   *          case plan model
   */
  default void transformStage(PlanItem planItem, Stage stage, CmmnActivity caseActivity) {
  }

  /**
   * Invoked for each plan item that references a milestone, after the activity for the plan item is created.
   *
   * @param caseActivity the activity created for the plan item, a child of the activity of the enclosing stage or
   *          case plan model
   */
  default void transformMilestone(PlanItem planItem, Milestone milestone, CmmnActivity caseActivity) {
  }

  /**
   * Invoked for each plan item that references an event listener, if a handler for event listeners is registered.
   *
   * <p>The engine currently does not invoke this method. It does not support event listeners: its handler registry
   * contains no handler for them, and the transformation skips a plan item without a handler.</p>
   */
  default void transformEventListener(PlanItem planItem, EventListener eventListener, CmmnActivity caseActivity) {
  }

  /**
   * Invoked for each sentry of a stage or case plan model, after its on parts have been resolved.
   *
   * <p>The engine invokes this method after it has transformed all plan items of the stage or case plan model that
   * contains the sentry, and before it invokes {@link #transformStage} or {@code transformCasePlanModel} for
   * that container.</p>
   *
   * @param sentryDeclaration the declaration created for the sentry. It is {@code null} if the engine ignores the
   *          sentry because it has neither an if part with a condition, nor a variable on part, nor a plan item on
   *          part with a source and a standard event.
   */
  default void transformSentry(Sentry sentry, CmmnSentryDeclaration sentryDeclaration) {
  }

}
