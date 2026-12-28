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

  default void transformCasePlanModel(CasePlanModel casePlanModel, CmmnActivity caseActivity) {
  }

  default void transformHumanTask(PlanItem planItem, HumanTask humanTask, CmmnActivity caseActivity) {
  }

  default void transformProcessTask(PlanItem planItem, ProcessTask processTask, CmmnActivity caseActivity) {
  }

  default void transformCaseTask(PlanItem planItem, CaseTask caseTask, CmmnActivity caseActivity) {
  }

  default void transformDecisionTask(PlanItem planItem, DecisionTask decisionTask, CmmnActivity caseActivity) {
  }

  default void transformTask(PlanItem planItem, Task task, CmmnActivity caseActivity) {
  }

  default void transformStage(PlanItem planItem, Stage stage, CmmnActivity caseActivity) {
  }

  default void transformMilestone(PlanItem planItem, Milestone milestone, CmmnActivity caseActivity) {
  }

  default void transformEventListener(PlanItem planItem, EventListener eventListener, CmmnActivity caseActivity) {
  }

  default void transformSentry(Sentry sentry, CmmnSentryDeclaration sentryDeclaration) {
  }

}
