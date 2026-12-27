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

/**
 * <p>A variable listener can be defined on a scope in a case model.
 * Depending on its configuration, it is invoked when a variable is create/updated/deleted
 * on a case execution that corresponds to that scope or to any of its descendant scopes.</p>
 *
 * <p>What counts is the case execution on which the variable is set or removed, not the scope that holds the
 * variable: a listener on a task is not invoked when a variable is set on the case instance, but it is invoked
 * when the task's case execution updates a variable that lives on the case instance.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>A listener is declared with an {@code operaton:variableListener} extension element of a plan item
 * definition, which names the implementation by one of {@code class}, {@code expression},
 * {@code delegateExpression} or a nested {@code operaton:script}. Without the {@code event} attribute the
 * listener is notified about all three events.</p>
 *
 * <pre>{@code
 * <humanTask id="reviewTask">
 *   <extensionElements>
 *     <operaton:variableListener event="create" class="org.example.AuditVariableListener" />
 *   </extensionElements>
 * </humanTask>
 * }</pre>
 *
 * <h2>Invocation</h2>
 *
 * <p>Listeners are invoked synchronously within the operation that changes the variable, first those of the
 * scope the variable was set on, then those of its ancestors. An exception thrown by a listener is wrapped in a
 * {@link org.operaton.bpm.engine.ProcessEngineException} and fails that operation. Custom variable listeners
 * are not invoked at all if {@code invokeCustomVariableListeners} is disabled in the process engine
 * configuration.</p>
 *
 * <p>
 * <strong>Beware:</strong> If you set a variable inside a {@link VariableListener} implementation,
 * this will result in new variable listener invocations, which take place after all listeners of the current
 * event have been invoked. Make sure that your implementation
 * allows to exit such a cascade as otherwise there will be an <strong>infinite loop</strong>.
 * </p>
 *
 * @author Thorben Lindhauer
 */
public interface CaseVariableListener extends VariableListener<DelegateCaseVariableInstance> {

  String CREATE = VariableListener.CREATE;
  String UPDATE = VariableListener.UPDATE;
  String DELETE = VariableListener.DELETE;

  @Override
  void notify(DelegateCaseVariableInstance variableInstance) throws Exception;
}
