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
package org.operaton.bpm.application.impl;

import java.util.Set;
import jakarta.servlet.ServletContainerInitializer;
import jakarta.servlet.ServletContext;
import jakarta.servlet.ServletContextListener;
import jakarta.servlet.ServletException;
import jakarta.servlet.annotation.HandlesTypes;

import org.jspecify.annotations.NullMarked;
import org.operaton.bpm.application.ProcessApplication;

/**
 * <p>This class is an implementation of {@link ServletContainerInitializer} and
 * is notified whenever a subclass of {@link JakartaServletProcessApplication} or
 * {@link ServletProcessApplication} annotated with the {@link ProcessApplication}
 * annotation is deployed. In such an event, we automatically add the class as
 * {@link ServletContextListener} to the {@link ServletContext}.</p>
 *
 * <p><strong>NOTE:</strong> Only works with Servlet 3.0 or better.</p>
 *
 */
@HandlesTypes(ProcessApplication.class)
public @NullMarked class JakartaServletProcessApplicationDeployer extends AbstractServletProcessApplicationDeployer implements ServletContainerInitializer {

  @Override
  public void onStartup(Set<Class<?>> c, ServletContext ctx) throws ServletException {
    try {
      onStartUp(c, ctx.getContextPath(), JakartaServletProcessApplicationDeployer::isServletProcessApplication, ctx::addListener);
    } catch (ServletException e) {
      throw e;
    } catch (Exception e) {
      throw new ServletException(LOG.exceptionWhileDetectingPa(ctx.getContextPath(), e), e);
    }
  }

  /**
   * A process application is added as listener if it is a servlet process application,
   * i.e. a subclass of {@link JakartaServletProcessApplication} or {@link ServletProcessApplication}.
   */
  protected static boolean isServletProcessApplication(Class<?> paClass) {
    return AbstractServletProcessApplication.class.isAssignableFrom(paClass)
        && ServletContextListener.class.isAssignableFrom(paClass);
  }

  @Override
  protected Exception getServletException(String message) {
    return new ServletException(message);
  }

}
