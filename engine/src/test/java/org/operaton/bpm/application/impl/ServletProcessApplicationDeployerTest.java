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
package org.operaton.bpm.application.impl;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

import jakarta.servlet.ServletContext;
import jakarta.servlet.ServletException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import org.operaton.bpm.application.ProcessApplication;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class ServletProcessApplicationDeployerTest {

  @ProcessApplication
  static class JakartaServletPa extends JakartaServletProcessApplication {
  }

  @ProcessApplication
  @SuppressWarnings("deprecation")
  static class ServletPa extends ServletProcessApplication {
  }

  @ProcessApplication
  static class EmbeddedPa extends EmbeddedProcessApplication {
  }

  @ProcessApplication
  static class NoProcessApplication {
  }

  /** Exposes the template method of the abstract deployer to the test. */
  static class TestDeployer extends AbstractServletProcessApplicationDeployer {

    final List<String> listeners = new ArrayList<>();

    void onStartUp(Set<Class<?>> c, Class<?> servletProcessApplicationClass) throws Exception {
      onStartUp(c, "/test", servletProcessApplicationClass, listeners::add);
    }

    @Override
    protected Exception getServletException(String message) {
      return new ServletException(message);
    }
  }

  ServletContext servletContext;
  JakartaServletProcessApplicationDeployer deployer;

  @BeforeEach
  void setUp() {
    servletContext = mock(ServletContext.class);
    when(servletContext.getContextPath()).thenReturn("/test");
    deployer = new JakartaServletProcessApplicationDeployer();
  }

  @Test
  void shouldAddJakartaServletProcessApplicationAsListener() throws Exception {
    deployer.onStartup(Set.of(ProcessApplication.class, JakartaServletPa.class), servletContext);

    verify(servletContext).addListener(JakartaServletPa.class.getName());
  }

  @Test
  void shouldAddServletProcessApplicationAsListener() throws Exception {
    deployer.onStartup(Set.of(ProcessApplication.class, ServletPa.class), servletContext);

    verify(servletContext).addListener(ServletPa.class.getName());
  }

  @Test
  void shouldNotAddOtherProcessApplicationAsListener() throws Exception {
    deployer.onStartup(Set.of(EmbeddedPa.class), servletContext);

    verify(servletContext, never()).addListener(anyString());
  }

  @Test
  void shouldIgnoreDeploymentWithoutProcessApplication() throws Exception {
    deployer.onStartup(null, servletContext);
    deployer.onStartup(Set.of(), servletContext);
    deployer.onStartup(Set.of(ProcessApplication.class), servletContext);

    verify(servletContext, never()).addListener(anyString());
  }

  @Test
  void shouldRejectClassThatIsNoProcessApplication() {
    Set<Class<?>> classes = Set.of(NoProcessApplication.class);

    assertThatThrownBy(() -> deployer.onStartup(classes, servletContext))
        .isInstanceOf(ServletException.class)
        .hasMessageContaining(NoProcessApplication.class.getName());
  }

  @Test
  void shouldRejectMultipleProcessApplications() {
    Set<Class<?>> classes = Set.of(JakartaServletPa.class, ServletPa.class);

    assertThatThrownBy(() -> deployer.onStartup(classes, servletContext))
        .isInstanceOf(ServletException.class)
        .hasMessageContaining("more than one class annotated with @ProcessApplication");
  }

  @Test
  void shouldReportExceptionWhileAddingListener() {
    IllegalStateException cause = new IllegalStateException("context already initialized");
    doThrow(cause).when(servletContext).addListener(anyString());
    Set<Class<?>> classes = Set.of(JakartaServletPa.class);

    assertThatThrownBy(() -> deployer.onStartup(classes, servletContext))
        .isInstanceOf(ServletException.class)
        .hasMessageContaining("/test")
        .hasMessageContaining("context already initialized")
        .hasCause(cause);
  }

  @Test
  void shouldMatchGivenServletProcessApplicationClassOnly() throws Exception {
    TestDeployer jakartaDeployer = new TestDeployer();
    jakartaDeployer.onStartUp(Set.of(JakartaServletPa.class), JakartaServletProcessApplication.class);
    jakartaDeployer.onStartUp(Set.of(ServletPa.class), JakartaServletProcessApplication.class);

    TestDeployer servletDeployer = new TestDeployer();
    servletDeployer.onStartUp(Set.of(JakartaServletPa.class), ServletProcessApplication.class);
    servletDeployer.onStartUp(Set.of(ServletPa.class), ServletProcessApplication.class);

    assertThat(jakartaDeployer.listeners).containsExactly(JakartaServletPa.class.getName());
    assertThat(servletDeployer.listeners).containsExactly(ServletPa.class.getName());
  }

  @Test
  void shouldMatchBothServletProcessApplicationClassesWithCommonBaseClass() throws Exception {
    TestDeployer testDeployer = new TestDeployer();
    testDeployer.onStartUp(Set.of(JakartaServletPa.class), AbstractServletProcessApplication.class);
    testDeployer.onStartUp(Set.of(ServletPa.class), AbstractServletProcessApplication.class);
    testDeployer.onStartUp(Set.of(EmbeddedPa.class), AbstractServletProcessApplication.class);

    assertThat(testDeployer.listeners)
        .containsExactly(JakartaServletPa.class.getName(), ServletPa.class.getName());
  }
}
