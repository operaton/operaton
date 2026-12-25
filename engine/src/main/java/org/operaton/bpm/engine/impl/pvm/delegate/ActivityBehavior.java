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
package org.operaton.bpm.engine.impl.pvm.delegate;

import org.jspecify.annotations.NullMarked;
import org.operaton.bpm.engine.impl.core.delegate.CoreActivityBehavior;


/**
 * The behavior of an activity: what the engine does when an execution arrives at the activity,
 * and how the execution continues afterwards.
 *
 * <p>
 * Although this interface is located in an internal package, it is a supported extension point
 * for activities that need to control the flow of the process. For logic that only has to be
 * executed and then continues with the default BPMN 2.0 behavior, implement
 * {@link org.operaton.bpm.engine.delegate.JavaDelegate} instead.
 * </p>
 *
 * <h2>Registration</h2>
 * <p>
 * A custom behavior is registered like a {@link org.operaton.bpm.engine.delegate.JavaDelegate},
 * with {@code operaton:class} or {@code operaton:delegateExpression} on a service task or a similar
 * activity. A class that implements both interfaces is treated as an activity behavior.
 * With {@code operaton:class} and the default {@link org.operaton.bpm.engine.ArtifactFactory},
 * the instance that receives
 * {@link SignallableActivityBehavior#signal(ActivityExecution, String, Object)} is not the instance
 * that received {@link #execute(ActivityExecution)}, so state must be kept in the execution, not
 * in fields.
 * </p>
 *
 * <h2>Leaving the activity</h2>
 * <p>
 * The engine does nothing after {@link #execute(ActivityExecution)} returns. An implementation that
 * does not leave the activity therefore turns it into a wait state. The behaviors of the engine
 * extend {@link org.operaton.bpm.engine.impl.bpmn.behavior.AbstractBpmnActivityBehavior}, whose
 * {@code leave} method continues with the default BPMN 2.0 behavior of taking the outgoing
 * sequence flows:
 * </p>
 *
 * <pre>{@code
 * public class WaitForCallback extends AbstractBpmnActivityBehavior {
 *   public void execute(ActivityExecution execution) {
 *     // do not leave: the execution waits here
 *   }
 *
 *   public void signal(ActivityExecution execution, String signalName, Object signalData) {
 *     leave(execution);
 *   }
 * }
 * }</pre>
 *
 * @author Tom Baeyens
 */
public @NullMarked interface ActivityBehavior extends CoreActivityBehavior<ActivityExecution> {

  /**
   * Invoked when an execution arrives at the activity, in the thread and within the command that
   * drives the process instance.
   *
   * @param execution the execution that arrived at the activity
   * @throws Exception if the behavior fails. For a behavior registered with {@code operaton:class}
   *   or {@code operaton:delegateExpression} the exception is handled as described for
   *   {@link org.operaton.bpm.engine.delegate.JavaDelegate#execute}.
   */
  @Override
  void execute(ActivityExecution execution) throws Exception;
}
