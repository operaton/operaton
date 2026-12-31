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
package org.operaton.bpm.integrationtest.deployment.war.apps;

import org.operaton.bpm.application.ProcessApplication;
import org.operaton.bpm.application.impl.ServletProcessApplication;

/**
 * Process application extending the deprecated {@link ServletProcessApplication}
 * instead of the JakartaServletProcessApplication.
 */
@ProcessApplication(name = DeprecatedServletPA.NAME)
@SuppressWarnings("deprecation")
public class DeprecatedServletPA extends ServletProcessApplication {

  public static final String NAME = "deprecated-servlet-pa";
}
