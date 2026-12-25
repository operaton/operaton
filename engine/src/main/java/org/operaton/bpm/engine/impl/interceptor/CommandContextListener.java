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
package org.operaton.bpm.engine.impl.interceptor;

/**
 * Receives notifications about the end of a command context. A listener is registered for the current command
 * with {@link CommandContext#registerCommandContextListener(CommandContextListener)} and is discarded together
 * with that command context.
 *
 * <p>The listener is invoked when the command context is closed, which happens when the outermost command of the
 * context has finished, not when a nested command that reuses the context returns.</p>
 *
 * @see org.operaton.bpm.engine.impl.cfg.TransactionListener
 * @author Daniel Meyer
 *
 */
public interface CommandContextListener {

  /**
   * Invoked when the command has completed without an exception, before the changes of the command are flushed
   * to the database and before the transaction is committed. Changes made by the listener are therefore part of
   * the flush.
   *
   * <p>An exception thrown here fails the command: nothing is flushed and the transaction is rolled back.</p>
   *
   * @param commandContext the command context that is being closed
   */
  void onCommandContextClose(CommandContext commandContext);

  /**
   * Invoked when the command has failed, before the transaction is rolled back. The failure can come from the
   * command itself, from {@link #onCommandContextClose(CommandContext)}, from the flush or from the commit.
   *
   * <p>An exception thrown here is logged and otherwise ignored.</p>
   *
   * @param commandContext the command context that is being closed
   * @param t the failure
   */
  void onCommandFailed(CommandContext commandContext, Throwable t);

}
