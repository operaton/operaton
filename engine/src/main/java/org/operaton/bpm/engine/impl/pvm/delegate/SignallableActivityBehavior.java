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
import org.jspecify.annotations.Nullable;


/**
 * An {@link ActivityBehavior} for a wait state: the execution stays in the activity when
 * {@link #execute(ActivityExecution)} returns and continues when the activity is signalled.
 *
 * <p>
 * Although this interface is located in an internal package, it is a supported extension point.
 * </p>
 *
 * @author Tom Baeyens
 */
public @NullMarked interface SignallableActivityBehavior extends ActivityBehavior {

  /**
   * Invoked when the execution that waits in the activity is signalled. The implementation
   * decides whether the execution leaves the activity or keeps waiting.
   *
   * <p>
   * The execution is signalled by {@link org.operaton.bpm.engine.RuntimeService#signal(String)}
   * and its overloads, and by the engine itself, for example when a user task or an external task
   * is completed or when a message, signal or timer that the activity waits for arrives.
   * </p>
   *
   * @param execution the execution that waits in the activity
   * @param signalEvent the name of the signal; {@code null} if the caller did not pass a name
   * @param signalData the payload of the signal; {@code null} if the caller did not pass any
   * @throws Exception if the behavior fails; handled as described for
   *   {@link ActivityBehavior#execute(ActivityExecution)}
   */
  void signal(ActivityExecution execution, @Nullable String signalEvent, @Nullable Object signalData) throws Exception;

}
