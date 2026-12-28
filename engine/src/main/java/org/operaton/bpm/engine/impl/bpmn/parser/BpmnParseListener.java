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

import java.util.List;

import org.operaton.bpm.engine.impl.core.variable.mapping.IoMapping;
import org.operaton.bpm.engine.impl.persistence.entity.ProcessDefinitionEntity;
import org.operaton.bpm.engine.impl.pvm.process.ActivityImpl;
import org.operaton.bpm.engine.impl.pvm.process.ScopeImpl;
import org.operaton.bpm.engine.impl.pvm.process.TransitionImpl;
import org.operaton.bpm.engine.impl.util.xml.Element;
import org.operaton.bpm.engine.impl.variable.VariableDeclaration;

/**
 * Listener that is notified about each BPMN element the engine parses and can adjust the parsed model.
 *
 * <p>The engine parses a BPMN 2.0 resource into its executable model: a {@link ProcessDefinitionEntity} with
 * {@link ActivityImpl} and {@link TransitionImpl} objects. After the engine has parsed an element, it invokes the
 * matching method of every registered listener with the XML element and the object created for it. A listener can
 * read attributes and extension elements from the XML and change the created object. For example, it can add an
 * execution listener, make an activity asynchronous or replace the activity behavior.</p>
 *
 * <h2>Invocation</h2>
 *
 * <p>Listeners are invoked on every parse of a BPMN resource. That is when the resource is deployed, and again
 * each time a process definition has to be loaded into the deployment cache, for example after an engine restart
 * or after the definition was evicted from the cache. The changes a listener makes to the model are not stored in
 * the database. A listener must therefore produce the same result on every parse.</p>
 *
 * <p>A method is invoked after the engine has finished parsing the element itself. Elements that contain other
 * elements are reported after their content: {@code parseSubProcess}, {@code parseTransaction} and
 * {@code parseProcess} follow the methods for the contained elements, and {@code parseRootElement} comes last.
 * The method for an event definition of a boundary event or intermediate catch event precedes the
 * {@code parseBoundaryEvent} or {@code parseIntermediateCatchEvent} call for the same event.</p>
 *
 * <p>For each element the listeners are invoked in this order:</p>
 * <ol>
 * <li>the listeners of the {@code customPreBPMNParseListeners} property, in list order</li>
 * <li>the listeners the engine registers itself for history and metrics</li>
 * <li>the listeners of the {@code customPostBPMNParseListeners} property, in list order, followed by the
 * listener the engine appends to that list for the failed job retry configuration</li>
 * </ol>
 *
 * <h2>Registration</h2>
 *
 * <p>Listeners are registered with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPreBPMNParseListeners(List)} or
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPostBPMNParseListeners(List)}
 * before the process engine is built, typically in
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#preInit ProcessEnginePlugin.preInit}. The engine
 * reads both lists once while it is built. The following listener makes every service task asynchronous:</p>
 *
 * <pre>{@code
 * public class AsyncServiceTaskParseListener implements BpmnParseListener {
 *   public void parseServiceTask(Element serviceTaskElement, ScopeImpl scope, ActivityImpl activity) {
 *     activity.setAsyncBefore(true);
 *   }
 * }
 * }</pre>
 *
 * <p>It is registered in a process engine plugin:</p>
 *
 * <pre>{@code
 * public void preInit(ProcessEngineConfigurationImpl configuration) {
 *   List<BpmnParseListener> listeners = configuration.getCustomPreBPMNParseListeners();
 *   if (listeners == null) {
 *     listeners = new ArrayList<>();
 *     configuration.setCustomPreBPMNParseListeners(listeners);
 *   }
 *   listeners.add(new AsyncServiceTaskParseListener());
 * }
 * }</pre>
 *
 * <h2>Contract for implementations</h2>
 *
 * <ul>
 * <li>All methods have an empty default implementation. Implement this interface directly and override only the
 * methods you need, which also keeps the implementation robust to methods added in the future.
 * {@link AbstractBpmnParseListener} is deprecated.</li>
 * <li>One listener instance is used for all parses of the process engine and can be invoked by several threads
 * at the same time. Implementations must be stateless or thread-safe.</li>
 * <li>The methods are invoked inside the command that deploys the resource or that needs the process
 * definition.</li>
 * <li>A {@link org.operaton.bpm.engine.BpmnParseException} thrown by a listener is reported as a parse error in
 * a {@link org.operaton.bpm.engine.ParseException}. Any other exception is wrapped in a
 * {@link org.operaton.bpm.engine.ProcessEngineException}. In both cases the deployment, or the command that
 * needed the process definition, fails.</li>
 * </ul>
 *
 * <p>This interface is a supported extension point although it lives in an {@code impl} package.</p>
 *
 * @author Tom Baeyens
 * @author Falko Menge
 * @author Joram Barrez
 */
public interface BpmnParseListener {

  /**
   * Invoked after the process and all elements it contains have been parsed.
   */
  default void parseProcess(Element processElement, ProcessDefinitionEntity processDefinition) {
  }
  default void parseStartEvent(Element startEventElement, ScopeImpl scope, ActivityImpl startEventActivity) {
  }
  default void parseExclusiveGateway(Element exclusiveGwElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseInclusiveGateway(Element inclusiveGwElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseParallelGateway(Element parallelGwElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseScriptTask(Element scriptTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseServiceTask(Element serviceTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseBusinessRuleTask(Element businessRuleTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseTask(Element taskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseManualTask(Element manualTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseUserTask(Element userTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseEndEvent(Element endEventElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseBoundaryTimerEventDefinition(Element timerEventDefinition, boolean interrupting, ActivityImpl timerActivity) {
  }
  /**
   * Invoked when an error event definition of a boundary event has been parsed.
   *
   * @param interrupting always {@code true}, because an error boundary event always interrupts
   * @param activity the event scope of the boundary event: the activity it is attached to, or the
   *          multi-instance body of that activity
   * @param nestedErrorEventActivity the activity of the boundary event
   */
  default void parseBoundaryErrorEventDefinition(Element errorEventDefinition, boolean interrupting, ActivityImpl activity, ActivityImpl nestedErrorEventActivity) {
  }
  default void parseSubProcess(Element subProcessElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseCallActivity(Element callActivityElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseProperty(Element propertyElement, VariableDeclaration variableDeclaration, ActivityImpl activity) {
  }
  default void parseSequenceFlow(Element sequenceFlowElement, ScopeImpl scopeElement, TransitionImpl transition) {
  }
  default void parseSendTask(Element sendTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when the multi-instance loop characteristics of an activity have been parsed, before the method for
   * the activity itself is invoked.
   *
   * @param activityElement the XML element of the multi-instance activity
   * @param activity the multi-instance body that the engine creates around the activity. It is also the
   *          {@code scope} passed to the method for the activity itself.
   */
  default void parseMultiInstanceLoopCharacteristics(Element activityElement, Element multiInstanceLoopCharacteristicsElement, ActivityImpl activity) {
  }
  default void parseIntermediateTimerEventDefinition(Element timerEventDefinition, ActivityImpl timerActivity) {
  }
  /**
   * Invoked once per BPMN resource, after all other methods of this listener.
   *
   * @param rootElement the {@code definitions} element
   * @param processDefinitions all process definitions parsed from the resource
   */
  default void parseRootElement(Element rootElement, List<ProcessDefinitionEntity> processDefinitions) {
  }
  default void parseReceiveTask(Element receiveTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseIntermediateSignalCatchEventDefinition(Element signalEventDefinition, ActivityImpl signalActivity) {
  }
  default void parseIntermediateMessageCatchEventDefinition(Element messageEventDefinition, ActivityImpl nestedActivity) {
  }
  default void parseBoundarySignalEventDefinition(Element signalEventDefinition, boolean interrupting, ActivityImpl signalActivity) {
  }
  default void parseEventBasedGateway(Element eventBasedGwElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseTransaction(Element transactionElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseCompensateEventDefinition(Element compensateEventDefinition, ActivityImpl compensationActivity) {
  }
  default void parseIntermediateThrowEvent(Element intermediateEventElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseIntermediateCatchEvent(Element intermediateEventElement, ScopeImpl scope, ActivityImpl activity) {
  }
  default void parseBoundaryEvent(Element boundaryEventElement, ScopeImpl scopeElement, ActivityImpl nestedActivity) {
  }
  default void parseBoundaryMessageEventDefinition(Element element, boolean interrupting, ActivityImpl messageActivity) {
  }
  default void parseBoundaryEscalationEventDefinition(Element escalationEventDefinition, boolean interrupting, ActivityImpl boundaryEventActivity) {
  }
  default void parseBoundaryConditionalEventDefinition(Element element, boolean interrupting, ActivityImpl conditionalActivity) {
  }
  default void parseIntermediateConditionalEventDefinition(Element conditionalEventDefinition, ActivityImpl conditionalActivity) {
  }
  default void parseConditionalStartEventForEventSubprocess(Element element, ActivityImpl conditionalActivity, boolean interrupting) {
  }
  default void parseIoMapping(Element extensionElements, ActivityImpl activity, IoMapping inputOutput) {
  }
}
