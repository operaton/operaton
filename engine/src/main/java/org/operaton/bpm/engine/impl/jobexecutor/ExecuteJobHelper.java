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
package org.operaton.bpm.engine.impl.jobexecutor;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.OptimisticLockingException;
import org.operaton.bpm.engine.impl.ProcessEngineLogger;
import org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.operaton.bpm.engine.impl.cmd.ExecuteJobsCmd;
import org.operaton.bpm.engine.impl.interceptor.Command;
import org.operaton.bpm.engine.impl.interceptor.CommandExecutor;
import org.operaton.bpm.engine.impl.interceptor.ProcessDataContext;

import static java.util.Objects.requireNonNull;

public final @NullMarked class ExecuteJobHelper {

  private static final JobExecutorLogger LOG = ProcessEngineLogger.JOB_EXECUTOR_LOGGER;

  // Default behavior, just log exception
  private static ExceptionLoggingHandler loggingHandler = LOG::exceptionWhileExecutingJob;

  private ExecuteJobHelper() {
  }

  public static ExceptionLoggingHandler getLoggingHandler() {
    return loggingHandler;
  }

  public static void setLoggingHandler(ExceptionLoggingHandler loggingHandler) {
    ExecuteJobHelper.loggingHandler = requireNonNull(loggingHandler);
  }

  public static void executeJob(String jobId, CommandExecutor commandExecutor) {

    JobFailureCollector jobFailureCollector = new JobFailureCollector(jobId);

    executeJob(commandExecutor, jobFailureCollector, new ExecuteJobsCmd(jobId, jobFailureCollector));

  }

  public static void executeJob(CommandExecutor commandExecutor, JobFailureCollector jobFailureCollector, Command<Void> cmd) {
    executeJob(commandExecutor, jobFailureCollector, cmd, null);
  }

  public static void executeJob(CommandExecutor commandExecutor, JobFailureCollector jobFailureCollector, Command<Void> cmd,
      @Nullable ProcessEngineConfigurationImpl configuration) {
    try {
      commandExecutor.execute(cmd);
    } catch (RuntimeException exception) {
      handleJobFailure(jobFailureCollector, exception);
      // throw the original exception to indicate the ExecuteJobCmd failed
      throw exception;
    } catch (Throwable exception) {
      handleJobFailure(jobFailureCollector, exception);
      // wrap the exception and throw it to indicate the ExecuteJobCmd failed
      throw LOG.wrapJobExecutionFailure(jobFailureCollector, exception);
    } finally {
      // preserve MDC properties before listener invocation and clear MDC for job listener
      ProcessDataContext processDataContext = null;
      if (configuration != null) {
        processDataContext = new ProcessDataContext(configuration, true);
        processDataContext.clearMdc();
      }
      // invoke job listener
      invokeJobListener(commandExecutor, jobFailureCollector);
      /*
       * reset MDC properties after successful listener invocation,
       * in case of an exception in the listener the logging context
       * of the listener is preserved and used from here on
       */
      if (processDataContext != null) {
        processDataContext.updateMdcFromCurrentValues();
      }
    }
  }

  protected static void invokeJobListener(CommandExecutor commandExecutor, JobFailureCollector jobFailureCollector) {
    if(jobFailureCollector.getJobId() != null) {
      if (jobFailureCollector.getFailure() != null) {
        // the failed job listener is responsible for decrementing the retries and logging the exception to the DB.

        FailedJobListener failedJobListener = createFailedJobListener(commandExecutor, jobFailureCollector);

        OptimisticLockingException exception = callFailedJobListenerWithRetries(commandExecutor, failedJobListener);
        if (exception != null) {
          throw exception;
        }

      } else {
        SuccessfulJobListener successListener = createSuccessfulJobListener();
        commandExecutor.execute(successListener);
      }
    }
  }

  /**
   * Calls FailedJobListener, in case of OptimisticLockException retries configured amount of times.
   *
   * @return exception or {@code null} if succeeded
   */
  private static @Nullable OptimisticLockingException callFailedJobListenerWithRetries(CommandExecutor commandExecutor, FailedJobListener failedJobListener) {
    try {
      commandExecutor.execute(failedJobListener);
      return null;
    } catch (OptimisticLockingException ex) {
      failedJobListener.incrementCountRetries();
      if (failedJobListener.getRetriesLeft() > 0) {
        return callFailedJobListenerWithRetries(commandExecutor, failedJobListener);
      }
      return ex;
    }
  }

  protected static void handleJobFailure(final JobFailureCollector jobFailureCollector, Throwable exception) {
    jobFailureCollector.setFailure(exception);
  }


  protected static FailedJobListener createFailedJobListener(CommandExecutor commandExecutor, JobFailureCollector jobFailureCollector) {
    return new FailedJobListener(commandExecutor, jobFailureCollector);
  }

  protected static SuccessfulJobListener createSuccessfulJobListener() {
    return new SuccessfulJobListener();
  }

  public interface ExceptionLoggingHandler {
    void exceptionWhileExecutingJob(String jobId, Throwable exception);

  }
}
