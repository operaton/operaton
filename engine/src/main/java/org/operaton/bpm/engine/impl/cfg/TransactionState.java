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


/**
 * The points in the life of a transaction at which a {@link TransactionListener} can be invoked.
 *
 * <p>With transactions that are managed outside the engine (JTA or Spring), listeners for {@link #ROLLINGBACK}
 * are invoked from the before-completion callback of the transaction, which does not check the outcome of the
 * transaction.</p>
 *
 * @author Tom Baeyens
 */
public enum TransactionState {

  /** The transaction has been committed. */
  COMMITTED,
  /** The transaction has been rolled back. */
  ROLLED_BACK,
  /** The transaction is about to be committed. */
  COMMITTING,
  /** The transaction is about to be rolled back. */
  ROLLINGBACK

}
