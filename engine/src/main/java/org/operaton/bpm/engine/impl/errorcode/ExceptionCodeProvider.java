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
package org.operaton.bpm.engine.impl.errorcode;

import java.sql.SQLException;

import org.operaton.bpm.engine.OptimisticLockingException;
import org.operaton.bpm.engine.ProcessEngineException;
import org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.operaton.bpm.engine.impl.util.ExceptionUtil;

import static org.operaton.bpm.engine.impl.errorcode.BuiltinExceptionCode.COLUMN_SIZE_TOO_SMALL;
import static org.operaton.bpm.engine.impl.errorcode.BuiltinExceptionCode.DEADLOCK;
import static org.operaton.bpm.engine.impl.errorcode.BuiltinExceptionCode.FOREIGN_KEY_CONSTRAINT_VIOLATION;
import static org.operaton.bpm.engine.impl.errorcode.BuiltinExceptionCode.OPTIMISTIC_LOCKING;

/**
 * Provider of the numeric code that the engine assigns to a failed command's {@link ProcessEngineException}.
 *
 * <p>When a command fails with a {@link ProcessEngineException}, the
 * {@link org.operaton.bpm.engine.impl.interceptor.ExceptionCodeInterceptor ExceptionCodeInterceptor} asks the providers
 * for a code and sets
 * it with {@link ProcessEngineException#setCode(int)}. On each provider it calls exactly one of the two methods:
 * {@link #provideCode(SQLException)} if the exception was caused by a {@link SQLException} in the persistence layer,
 * {@link #provideCode(ProcessEngineException)} otherwise.
 * The default implementation provides the built-in exception codes, see {@link BuiltinExceptionCode}.</p>
 *
 * <p>
 * You can disable the built-in or/and additionally register a custom provider via
 * the {@link ProcessEngineConfigurationImpl} using the following properties:
 * </p>
 * <ul>
 *   <li>{@code disableExceptionCode} - disables the whole feature</li>
 *   <li>{@code disableBuiltinExceptionCodeProvider} - only disables the built-in provider
 *   and allows overriding reserved exception codes</li>
 *   <li>{@code customExceptionCodeProvider} - provide custom exception codes</li>
 * </ul>
 *
 * <p>The code of an exception is determined in this order:</p>
 * <ol>
 *   <li>A code of the built-in provider always wins, unless that provider is disabled.</li>
 *   <li>Otherwise a code that delegation code has set on the exception is kept, and the custom provider is not
 *   called.</li>
 *   <li>Otherwise the code of the custom provider is used.</li>
 * </ol>
 *
 * <p>Codes of a custom provider and of delegation code must lie between
 * {@value org.operaton.bpm.engine.impl.interceptor.ExceptionCodeInterceptor#MIN_CUSTOM_CODE} and
 * {@value org.operaton.bpm.engine.impl.interceptor.ExceptionCodeInterceptor#MAX_CUSTOM_CODE}. All other codes are
 * reserved. While the built-in provider is enabled, the engine logs a warning for a reserved code and replaces it
 * with {@link BuiltinExceptionCode#FALLBACK}.</p>
 *
 * <p>The following provider assigns a code to a custom exception. It is registered with
 * {@link ProcessEngineConfigurationImpl#setCustomExceptionCodeProvider(ExceptionCodeProvider)}:</p>
 *
 * <pre>{@code
 * public class InvoiceExceptionCodeProvider implements ExceptionCodeProvider {
 *   public Integer provideCode(ProcessEngineException processEngineException) {
 *     return processEngineException instanceof InvoiceRejectedException ? 20_001 : null;
 *   }
 * }
 * }</pre>
 *
 * <p>An implementation has to observe the following:</p>
 * <ul>
 *   <li>A process engine uses one provider instance in all its threads, so the provider must be thread-safe.</li>
 *   <li>The provider is called by a command interceptor that surrounds the transaction and command context
 *   handling. It must not rely on an open command context.</li>
 *   <li>An exception thrown by a provider method replaces the exception of the failed command.</li>
 *   <li>A method that is not overridden keeps returning the built-in codes. Override both methods if the provider
 *   replaces the built-in provider.</li>
 * </ul>
 *
 * <p>This interface is a supported extension point although it lives in an {@code impl} package.</p>
 */
public interface ExceptionCodeProvider {

  /**
   * Called when a {@link ProcessEngineException} occurs.
   *
   * <p>
   * Provides the exception code that can be determined based on the passed {@link ProcessEngineException}.
   * Only called when no other provider method is called.
   * </p>
   *
   * <p>The default implementation returns {@link BuiltinExceptionCode#OPTIMISTIC_LOCKING} for an
   * {@link OptimisticLockingException} and {@code null} for every other exception.</p>
   *
   * @param processEngineException the exception thrown by the failed command
   * @return an integer value representing the error code, or {@code null} if this provider has no code for the
   * exception. If no provider returns a code, the exception keeps its code. This is
   * {@link BuiltinExceptionCode#FALLBACK} unless delegation code has set another one.
   */
  default Integer provideCode(ProcessEngineException processEngineException) {
    if (processEngineException instanceof OptimisticLockingException) {
      return OPTIMISTIC_LOCKING.getCode();

    }

    return null;
  }

  /**
   * Called when a {@link SQLException} occurs.
   *
   * <p>
   * Provides the exception code that can be determined based on the passed {@link SQLException}.
   * The error code is assigned to the top level {@link ProcessEngineException}.
   * Only called when no other provider method is called.
   * </p>
   *
   * <p>The default implementation detects deadlocks, foreign key constraint violations and values that are too
   * long for their column. It returns {@link BuiltinExceptionCode#DEADLOCK},
   * {@link BuiltinExceptionCode#FOREIGN_KEY_CONSTRAINT_VIOLATION} or
   * {@link BuiltinExceptionCode#COLUMN_SIZE_TOO_SMALL} for them and {@code null} for every other exception.</p>
   *
   * @param sqlException the exception that caused the failure in the persistence layer. If the driver chained
   * another exception to it with {@link SQLException#setNextException(SQLException)}, that next exception is passed
   * @return an integer value representing the error code, or {@code null} if this provider has no code for the
   * exception. If no provider returns a code, the exception keeps its code. This is
   * {@link BuiltinExceptionCode#FALLBACK} unless delegation code has set another one.
   */
  default Integer provideCode(SQLException sqlException) {
    boolean deadlockDetected = ExceptionUtil.checkDeadlockException(sqlException);
    if (deadlockDetected) {
      return DEADLOCK.getCode();
    }

    boolean foreignKeyConstraintViolated = ExceptionUtil.checkForeignKeyConstraintViolation(sqlException);
    if (foreignKeyConstraintViolated) {
      return FOREIGN_KEY_CONSTRAINT_VIOLATION.getCode();
    }

    boolean columnSizeTooSmall = ExceptionUtil.checkValueTooLongException(sqlException);
    if (columnSizeTooSmall) {
      return COLUMN_SIZE_TOO_SMALL.getCode();
    }

    return null;
  }

}
