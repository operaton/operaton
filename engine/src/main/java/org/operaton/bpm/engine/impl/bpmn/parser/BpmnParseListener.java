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
  /**
   * Invoked for each start event of a process or sub-process, including transactions and event sub-processes.
   *
   * <p>The engine invokes this method after it has parsed all start events of the scope and before it parses the
   * other elements of the scope. A conditional start event of an event sub-process is reported to
   * {@link #parseConditionalStartEventForEventSubprocess} first. The other event definitions of a start event
   * have no method of their own.</p>
   *
   * @param scope the process definition, or the activity of the sub-process that contains the start event
   */
  default void parseStartEvent(Element startEventElement, ScopeImpl scope, ActivityImpl startEventActivity) {
  }
  /**
   * Invoked when an exclusive gateway has been parsed.
   *
   * <p>The sequence flows are parsed later, so the activity has no transitions yet.</p>
   *
   * @param scope the process definition or the activity of the sub-process that contains the gateway
   */
  default void parseExclusiveGateway(Element exclusiveGwElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when an inclusive gateway has been parsed.
   *
   * <p>The sequence flows are parsed later, so the activity has no transitions yet.</p>
   *
   * @param scope the process definition or the activity of the sub-process that contains the gateway
   */
  default void parseInclusiveGateway(Element inclusiveGwElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when a parallel gateway has been parsed.
   *
   * <p>The sequence flows are parsed later, so the activity has no transitions yet.</p>
   *
   * @param scope the process definition or the activity of the sub-process that contains the gateway
   */
  default void parseParallelGateway(Element parallelGwElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when a script task has been parsed.
   *
   * <p>The method is not invoked if the engine could not create the script of the task, which is a parse error.</p>
   *
   * @param scope the flow scope of the task: the process definition, a sub-process or a multi-instance body
   */
  default void parseScriptTask(Element scriptTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when a service task has been parsed, whatever its implementation.
   *
   * <p>The implementation can be a Java class, an expression, a delegate expression or one of the types
   * {@code external}, {@code mail} and {@code shell}. The engine checks only after this method that the activity
   * has a behavior. A listener can therefore set the behavior of a service task that declares none of these
   * implementations, as the connect plugin does for a service task with a connector.</p>
   *
   * @param scope the flow scope of the task: the process definition, a sub-process or a multi-instance body
   */
  default void parseServiceTask(Element serviceTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when a business rule task has been parsed.
   *
   * <p>This applies to a task that references a DMN decision with {@code operaton:decisionRef} and to a task that
   * is implemented like a service task. In the second case a listener can set the activity behavior as described
   * at {@link #parseServiceTask}.</p>
   *
   * @param scope the flow scope of the task: the process definition, a sub-process or a multi-instance body
   */
  default void parseBusinessRuleTask(Element businessRuleTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when a {@code task} element has been parsed, that is a task without a specific type.
   *
   * @param scope the flow scope of the task: the process definition, a sub-process or a multi-instance body
   */
  default void parseTask(Element taskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when a manual task has been parsed.
   *
   * @param scope the flow scope of the task: the process definition, a sub-process or a multi-instance body
   */
  default void parseManualTask(Element manualTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when a user task has been parsed.
   *
   * <p>The activity behavior is a {@link org.operaton.bpm.engine.impl.bpmn.behavior.UserTaskActivityBehavior},
   * which gives access to the parsed task definition, for example to add a task listener. The {@code property}
   * child elements of the task have been reported to {@link #parseProperty} before.</p>
   *
   * @param scope the flow scope of the task: the process definition, a sub-process or a multi-instance body
   */
  default void parseUserTask(Element userTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked for each end event, whatever its event definition.
   *
   * <p>End events are parsed after the activities and intermediate catch events of the same scope. An input
   * mapping of the end event has been reported to {@link #parseIoMapping} before. For a message end event that is
   * implemented like a service task, a listener can set the activity behavior as described at
   * {@link #parseServiceTask}.</p>
   *
   * @param scope the process definition or the activity of the sub-process that contains the end event
   */
  default void parseEndEvent(Element endEventElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when the timer event definition of a boundary event has been parsed.
   *
   * @param interrupting the value of the {@code cancelActivity} attribute of the boundary event, {@code true} if
   *          the attribute is missing
   * @param timerActivity the activity of the boundary event
   */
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
  /**
   * Invoked when a sub-process and all elements it contains have been parsed.
   *
   * <p>This includes event sub-processes. A transaction is reported to {@link #parseTransaction} instead. An ad-hoc
   * sub-process is not supported and not reported.</p>
   *
   * @param scope the flow scope of the sub-process: the process definition, a sub-process or a multi-instance body
   */
  default void parseSubProcess(Element subProcessElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when a call activity has been parsed.
   *
   * <p>This applies to a call activity that calls a process with {@code calledElement} and to one that calls a
   * CMMN case with {@code operaton:caseRef}.</p>
   *
   * @param scope the flow scope of the call activity: the process definition, a sub-process or a multi-instance body
   */
  default void parseCallActivity(Element callActivityElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked for each {@code property} child element of a user task, before the method for the user task itself.
   *
   * @param variableDeclaration the variable declaration the engine has created for the element and added to the
   *          activity
   * @param activity the activity of the user task
   */
  default void parseProperty(Element propertyElement, VariableDeclaration variableDeclaration, ActivityImpl activity) {
  }
  /**
   * Invoked when a sequence flow has been parsed and a transition has been created for it.
   *
   * <p>The sequence flows of a scope are parsed after its start events, activities, intermediate events, end
   * events and boundary events, so the source and the destination of the transition exist. A sequence flow that
   * leaves an event-based gateway gets no transition and is not reported. A sequence flow that leads to a link
   * throw event gets the matching link catch event as its destination.</p>
   *
   * @param scopeElement the process definition or the activity of the sub-process that contains the sequence flow
   * @param transition the transition created for the sequence flow. Its source or destination is the multi-instance
   *          body if the sequence flow connects a multi-instance activity.
   */
  default void parseSequenceFlow(Element sequenceFlowElement, ScopeImpl scopeElement, TransitionImpl transition) {
  }
  /**
   * Invoked when a send task has been parsed.
   *
   * <p>The engine checks only after this method that the activity has a behavior, so a listener can set it as
   * described at {@link #parseServiceTask}.</p>
   *
   * @param scope the flow scope of the task: the process definition, a sub-process or a multi-instance body
   */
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
  /**
   * Invoked when the timer event definition of an intermediate catch event has been parsed.
   *
   * <p>This includes an event that follows an event-based gateway.</p>
   *
   * @param timerActivity the activity of the intermediate catch event
   */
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
  /**
   * Invoked when a receive task has been parsed.
   *
   * <p>If the task has a {@code messageRef} attribute, the engine has already made the activity a scope and has
   * declared the message event subscription on it.</p>
   *
   * @param scope the flow scope of the task: the process definition, a sub-process or a multi-instance body
   */
  default void parseReceiveTask(Element receiveTaskElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when the signal event definition of an intermediate catch event has been parsed.
   *
   * <p>This includes an event that follows an event-based gateway.</p>
   *
   * @param signalActivity the activity of the intermediate catch event
   */
  default void parseIntermediateSignalCatchEventDefinition(Element signalEventDefinition, ActivityImpl signalActivity) {
  }
  /**
   * Invoked when the message event definition of an intermediate catch event has been parsed.
   *
   * <p>This includes an event that follows an event-based gateway.</p>
   *
   * @param nestedActivity the activity of the intermediate catch event
   */
  default void parseIntermediateMessageCatchEventDefinition(Element messageEventDefinition, ActivityImpl nestedActivity) {
  }
  /**
   * Invoked when the signal event definition of a boundary event has been parsed.
   *
   * @param interrupting the value of the {@code cancelActivity} attribute of the boundary event, {@code true} if
   *          the attribute is missing
   * @param signalActivity the activity of the boundary event
   */
  default void parseBoundarySignalEventDefinition(Element signalEventDefinition, boolean interrupting, ActivityImpl signalActivity) {
  }
  /**
   * Invoked when an event-based gateway has been parsed, before the events that follow it are parsed.
   *
   * <p>After this method the engine parses each intermediate catch event the gateway leads to. It reports the
   * event to the method for its event definition and to {@link #parseIntermediateCatchEvent}. The sequence flows
   * that leave the gateway are not reported to {@link #parseSequenceFlow}.</p>
   *
   * @param scope the process definition or the activity of the sub-process that contains the gateway
   * @param activity the activity of the gateway. It is the event scope of the events that follow the gateway.
   */
  default void parseEventBasedGateway(Element eventBasedGwElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when a transaction and all elements it contains have been parsed.
   *
   * @param scope the flow scope of the transaction: the process definition, a sub-process or a multi-instance body
   */
  default void parseTransaction(Element transactionElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * The engine currently does not invoke this method.
   *
   * <p>The engine parses the compensate event definitions of boundary events, of start events of event
   * sub-processes, of intermediate throw events and of end events, but it reports none of them here. A listener
   * can read the {@code compensateEventDefinition} child element in {@link #parseBoundaryEvent},
   * {@link #parseStartEvent}, {@link #parseIntermediateThrowEvent} or {@link #parseEndEvent} instead.</p>
   */
  default void parseCompensateEventDefinition(Element compensateEventDefinition, ActivityImpl compensationActivity) {
  }
  /**
   * Invoked when an intermediate throw event has been parsed.
   *
   * <p>This applies to none, signal, compensation, message and escalation events. A link throw event is not
   * reported, because the engine creates no activity for it. For a message throw event that is implemented like
   * a service task, a listener can set the activity behavior as described at {@link #parseServiceTask}.</p>
   *
   * @param scope the process definition or the activity of the sub-process that contains the event
   */
  default void parseIntermediateThrowEvent(Element intermediateEventElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked when an intermediate catch event has been parsed.
   *
   * <p>This applies to timer, signal, message, link and conditional events. Except for a link event, the method
   * for the event definition has been invoked before. An event that follows an event-based gateway is parsed
   * directly after the gateway, and its event scope is the activity of the gateway. All other intermediate catch
   * events are parsed after the activities of the same scope and before its end events, and each is its own event
   * scope.</p>
   *
   * @param scope the process definition or the activity of the sub-process that contains the event
   */
  default void parseIntermediateCatchEvent(Element intermediateEventElement, ScopeImpl scope, ActivityImpl activity) {
  }
  /**
   * Invoked for each boundary event, whatever its event definition.
   *
   * <p>The method for the event definition has been invoked before. Cancel and compensation boundary events are
   * only reported here. Boundary events are parsed after the activities, intermediate catch events and end events
   * of the same scope.</p>
   *
   * @param scopeElement the process definition or the activity of the sub-process that contains the boundary event
   *          and the activity it is attached to
   * @param nestedActivity the activity of the boundary event. Its event scope is the activity the event is
   *          attached to, or the multi-instance body of that activity.
   */
  default void parseBoundaryEvent(Element boundaryEventElement, ScopeImpl scopeElement, ActivityImpl nestedActivity) {
  }
  /**
   * Invoked when the message event definition of a boundary event has been parsed.
   *
   * @param element the {@code messageEventDefinition} element
   * @param interrupting the value of the {@code cancelActivity} attribute of the boundary event, {@code true} if
   *          the attribute is missing
   * @param messageActivity the activity of the boundary event
   */
  default void parseBoundaryMessageEventDefinition(Element element, boolean interrupting, ActivityImpl messageActivity) {
  }
  /**
   * Invoked when the escalation event definition of a boundary event has been parsed.
   *
   * <p>The boundary event must be attached to a sub-process, a call activity that calls a process, or a user task.
   * On any other activity it is a parse error and this method is not invoked.</p>
   *
   * @param interrupting the value of the {@code cancelActivity} attribute of the boundary event, {@code true} if
   *          the attribute is missing
   */
  default void parseBoundaryEscalationEventDefinition(Element escalationEventDefinition, boolean interrupting, ActivityImpl boundaryEventActivity) {
  }
  /**
   * Invoked when the conditional event definition of a boundary event has been parsed.
   *
   * @param element the {@code conditionalEventDefinition} element
   * @param interrupting the value of the {@code cancelActivity} attribute of the boundary event, {@code true} if
   *          the attribute is missing
   * @param conditionalActivity the activity of the boundary event
   */
  default void parseBoundaryConditionalEventDefinition(Element element, boolean interrupting, ActivityImpl conditionalActivity) {
  }
  /**
   * Invoked when the conditional event definition of an intermediate catch event has been parsed.
   *
   * <p>This includes an event that follows an event-based gateway.</p>
   *
   * @param conditionalActivity the activity of the intermediate catch event
   */
  default void parseIntermediateConditionalEventDefinition(Element conditionalEventDefinition, ActivityImpl conditionalActivity) {
  }
  /**
   * Invoked when the conditional event definition of a start event of an event sub-process has been parsed.
   *
   * <p>The start event itself is reported to {@link #parseStartEvent} afterwards. A conditional start event of a
   * process is not reported to this method.</p>
   *
   * @param element the {@code conditionalEventDefinition} element
   * @param conditionalActivity the activity of the start event
   * @param interrupting whether the {@code isInterrupting} attribute of the start event is {@code true}
   */
  default void parseConditionalStartEventForEventSubprocess(Element element, ActivityImpl conditionalActivity, boolean interrupting) {
  }
  /**
   * Invoked when the {@code operaton:inputOutput} mapping of an activity or event has been parsed.
   *
   * <p>For an end event this method is invoked before {@link #parseEndEvent}. For all other elements it is invoked
   * after the method for the element itself. Start events and boundary events do not support the mapping.</p>
   *
   * @param extensionElements the {@code extensionElements} element that contains the mapping
   * @param activity the activity the mapping is declared on. For a multi-instance activity this is the inner
   *          activity, not the multi-instance body.
   * @param inputOutput the parsed input and output parameters
   */
  default void parseIoMapping(Element extensionElements, ActivityImpl activity, IoMapping inputOutput) {
  }
}
