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

import org.operaton.bpm.engine.impl.context.Context;
import org.operaton.bpm.engine.impl.interceptor.CommandContext;


/**
 * A callback that is invoked when the transaction of a command reaches a given {@link TransactionState}.
 * A listener is registered for the current transaction with
 * {@link TransactionContext#addTransactionListener(TransactionState, TransactionListener)}, which is available
 * from {@link CommandContext#getTransactionContext()}.
 *
 * <p>Implementations may not assume that this is executed by the same thread as the command itself.
 * With JTA, the listener is invoked from the transaction manager's synchronization callbacks, and the JTA
 * specification does not require these to run on the thread that executes the command. Thread-local state such
 * as the one available through {@link Context} must therefore not be relied on; use the command context passed
 * to {@link #execute(CommandContext)} instead.</p>
 *
 * @author Tom Baeyens
 */
public interface TransactionListener {

  /**
   * Invoked when the transaction reaches the state the listener was registered for.
   *
   * @param commandContext the command context in which the listener was registered
   */
  void execute(CommandContext commandContext);
}
