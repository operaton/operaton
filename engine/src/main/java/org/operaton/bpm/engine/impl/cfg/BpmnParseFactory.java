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
package org.operaton.bpm.engine.impl.cfg;

import org.operaton.bpm.engine.impl.bpmn.parser.BpmnParse;
import org.operaton.bpm.engine.impl.bpmn.parser.BpmnParser;


/**
 * Factory for the {@link BpmnParse} objects that parse BPMN 2.0 resources.
 *
 * <p>A custom factory returns a subclass of {@code BpmnParse} to change how the engine parses BPMN elements. It
 * is set with {@link ProcessEngineConfigurationImpl#setBpmnParseFactory(BpmnParseFactory)} before the process
 * engine is built. If none is set, the engine uses {@link DefaultBpmnParseFactory}. To react to parsed elements
 * without replacing the parse, register a
 * {@link org.operaton.bpm.engine.impl.bpmn.parser.BpmnParseListener} instead.</p>
 *
 * <p>One factory instance is used for all parses of the process engine and can be invoked by several threads at
 * the same time, so it must be thread-safe.</p>
 *
 * @author Nico Rehwaldt
 */
public interface BpmnParseFactory {

  /**
   * Creates the parse for one BPMN 2.0 resource.
   *
   * <p>Invoked once for every parse of a BPMN resource. A {@code BpmnParse} holds the state of one parse, so
   * implementations must return a new instance on each call.</p>
   *
   * @param bpmnParser the parser that requests the parse and provides the registered parse listeners
   */
  BpmnParse createBpmnParse(BpmnParser bpmnParser);

}
