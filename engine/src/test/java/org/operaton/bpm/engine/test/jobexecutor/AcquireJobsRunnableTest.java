/*
 * Copyright 2026 the Operaton contributors.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at:
 *
 *     https://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package org.operaton.bpm.engine.test.jobexecutor;

import java.time.Duration;

import org.junit.jupiter.api.Test;

import org.operaton.bpm.engine.impl.jobexecutor.DefaultJobExecutor;
import org.operaton.bpm.engine.impl.jobexecutor.SequentialJobAcquisitionRunnable;

import static org.junit.jupiter.api.Assertions.assertTimeoutPreemptively;

class AcquireJobsRunnableTest {

  @Test
  void shouldNotSuspendWhenJobWasAddedBeforeSuspension() {
    var runnable = new SequentialJobAcquisitionRunnable(new DefaultJobExecutor()) {
      void suspend(long millis) {
        suspendAcquisition(millis);
      }
    };

    // given a hint that arrives after the acquisition cycle, but before the thread waits
    runnable.jobWasAdded();

    // when/then the hint is not lost
    assertTimeoutPreemptively(Duration.ofSeconds(5), () -> runnable.suspend(60_000));
  }

}
