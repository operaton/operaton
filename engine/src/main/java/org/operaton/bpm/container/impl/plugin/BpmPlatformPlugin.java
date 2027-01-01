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
package org.operaton.bpm.container.impl.plugin;

import org.operaton.bpm.application.ProcessApplicationInterface;

/**
 * Extension point that is notified when a process application has been deployed to or undeployed from the
 * runtime container. It allows an engine extension to prepare a process application for its use, for example
 * to look up resources with the class loader of the process application.
 *
 * <p>Implementations are looked up through the Java SE {@link java.util.ServiceLoader} facilities when the
 * shared process engine platform starts in Apache Tomcat, in WildFly or as an EJB module. To register an
 * implementation, place a file named
 * {@code META-INF/services/org.operaton.bpm.container.impl.plugin.BpmPlatformPlugin} which contains the fully
 * qualified class name of the implementation in a library that is visible to the class loader of the process
 * engine. Implementations need a public no-argument constructor. Where the platform is not started this way,
 * for example for an embedded process application in a Java SE application, no plugins are discovered and
 * none is notified.</p>
 *
 * <p>One instance is shared by all process applications of the runtime container and therefore has to be
 * thread-safe.</p>
 *
 * <p>This is a supported extension point even though it lives in an {@code impl} package.</p>
 *
 * @author Thorben Lindhauer
 */
public interface BpmPlatformPlugin {

  /**
   * Invoked when the given process application has been deployed: its process archives are deployed to the
   * process engine. The method of the process application that is annotated with
   * {@link org.operaton.bpm.application.PostDeploy} has not been invoked yet.
   *
   * <p>An exception thrown by this method fails the deployment of the process application.</p>
   *
   * @param processApplication the deployed process application, which may be a proxy; use
   *        {@link ProcessApplicationInterface#getRawObject()} to access the application-provided object
   */
  void postProcessApplicationDeploy(ProcessApplicationInterface processApplication);

  /**
   * Invoked when the given process application has been undeployed: its
   * {@link org.operaton.bpm.application.PreUndeploy} method has been invoked and its process archives are
   * undeployed.
   *
   * @param processApplication the undeployed process application, which may be a proxy; use
   *        {@link ProcessApplicationInterface#getRawObject()} to access the application-provided object
   */
  void postProcessApplicationUndeploy(ProcessApplicationInterface processApplication);

}
