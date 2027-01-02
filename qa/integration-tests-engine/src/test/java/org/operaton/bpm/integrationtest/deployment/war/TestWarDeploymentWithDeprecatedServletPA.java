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
package org.operaton.bpm.integrationtest.deployment.war;

import java.util.Set;

import org.jboss.arquillian.container.test.api.Deployment;
import org.jboss.arquillian.junit5.ArquillianExtension;
import org.jboss.shrinkwrap.api.ShrinkWrap;
import org.jboss.shrinkwrap.api.spec.WebArchive;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;

import org.operaton.bpm.BpmPlatform;
import org.operaton.bpm.integrationtest.deployment.war.apps.DeprecatedServletPA;
import org.operaton.bpm.integrationtest.util.AbstractFoxPlatformIntegrationTest;
import org.operaton.bpm.integrationtest.util.DeploymentHelper;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * Asserts that a process application extending the deprecated
 * {@link org.operaton.bpm.application.impl.ServletProcessApplication} is still
 * detected and deploys its processes, in a servlet container as well as in WildFly.
 */
@ExtendWith(ArquillianExtension.class)
public class TestWarDeploymentWithDeprecatedServletPA extends AbstractFoxPlatformIntegrationTest {

  @Deployment
  public static WebArchive processArchive() {
    return ShrinkWrap.create(WebArchive.class, "deprecated-servlet-pa.war")
        .addAsLibraries(DeploymentHelper.getTestingLibs())
        .addAsResource("META-INF/processes.xml")
        .addClass(AbstractFoxPlatformIntegrationTest.class)
        .addClass(DeprecatedServletPA.class)
        .addAsResource("org/operaton/bpm/integrationtest/testDeployProcessArchive.bpmn20.xml");
  }

  @Test
  void shouldRegisterProcessApplication() {
    Set<String> paNames = BpmPlatform.getProcessApplicationService().getProcessApplicationNames();

    assertThat(paNames).contains(DeprecatedServletPA.NAME);
  }

  @Test
  void shouldDeployProcessDefinition() {
    long count = repositoryService.createProcessDefinitionQuery()
        .processDefinitionKey("testDeployProcessArchive")
        .count();

    assertThat(count).isEqualTo(1);
  }
}
