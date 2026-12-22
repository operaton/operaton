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

import org.operaton.bpm.engine.ProcessEngine;

/**
 * Customizes a process engine while it is being built. A plugin is the supported way to package a set of
 * configuration changes, for example registering custom job handlers, command interceptors, variable
 * serializers or BPMN parse listeners, so that it can be reused across engines.
 *
 * <h2>Registration</h2>
 *
 * <p>Plugins are added to {@link ProcessEngineConfigurationImpl#getProcessEnginePlugins()}, for example in a
 * Spring XML configuration:</p>
 *
 * <pre>{@code
 * <bean id="processEngineConfiguration" class="org.operaton.bpm.engine.impl.cfg.StandaloneProcessEngineConfiguration">
 *   <property name="processEnginePlugins">
 *     <list>
 *       <bean class="org.example.AuditPlugin" />
 *     </list>
 *   </property>
 * </bean>
 * }</pre>
 *
 * <p>For a container-managed engine, plugins are declared in the {@code <plugins>} element of the process engine
 * in {@code bpm-platform.xml} or {@code processes.xml}. Such a plugin is created through its no-argument
 * constructor and the declared properties are applied through its setters.</p>
 *
 * <h2>Lifecycle</h2>
 *
 * <p>{@link ProcessEngineConfigurationImpl#buildProcessEngine()} calls the three methods once each, in this
 * order, and each of them for all plugins in the order of the plugin list:</p>
 * <ol>
 *   <li>{@link #preInit(ProcessEngineConfigurationImpl)}</li>
 *   <li>{@link #postInit(ProcessEngineConfigurationImpl)}</li>
 *   <li>{@link #postProcessEngineBuild(ProcessEngine)}</li>
 * </ol>
 *
 * <p>An exception thrown by a plugin is not caught and aborts the build of the process engine.</p>
 *
 * <p>Example:</p>
 *
 * <pre>{@code
 * public class AuditPlugin extends AbstractProcessEnginePlugin {
 *
 *   @Override
 *   public void preInit(ProcessEngineConfigurationImpl configuration) {
 *     List<CommandInterceptor> interceptors = new ArrayList<>();
 *     interceptors.add(new AuditInterceptor());
 *     configuration.setCustomPreCommandInterceptorsTxRequired(interceptors);
 *   }
 * }
 * }</pre>
 *
 * @see AbstractProcessEnginePlugin
 * @see CompositeProcessEnginePlugin
 * @author Daniel Meyer
 *
 */
public interface ProcessEnginePlugin {

  /**
   * Invoked before the process engine configuration is initialized.
   *
   * <p>This is the place to set configuration properties that the initialization reads, such as the
   * {@code custom*} lists (for example {@link ProcessEngineConfigurationImpl#setCustomJobHandlers(java.util.List)}
   * or {@link ProcessEngineConfigurationImpl#setCustomPreCommandInterceptorsTxRequired(java.util.List)}).
   * Nothing has been initialized yet: properties hold only the values that were configured explicitly, and
   * components the engine creates during initialization, such as the command executors, are still
   * {@code null} unless they were configured.</p>
   *
   * @param processEngineConfiguration the configuration of the engine being built
   */
  void preInit(ProcessEngineConfigurationImpl processEngineConfiguration);

  /**
   * Invoked after the process engine configuration is initialized and before the process engine is created.
   *
   * <p>All components of the configuration exist at this point, so this is the place to inspect or modify what
   * the initialization produced. Setting a {@code custom*} list that the initialization
   * has already evaluated, such as the custom job handlers or command interceptors, has no effect here.</p>
   *
   * @param processEngineConfiguration the configuration of the engine being built
   */
  void postInit(ProcessEngineConfigurationImpl processEngineConfiguration);

  /**
   * Invoked after the process engine has been built.
   *
   * <p>At this point the database schema operations configured by
   * {@link ProcessEngineConfigurationImpl#getDatabaseSchemaUpdate()} have been performed, the engine is registered
   * with {@link org.operaton.bpm.engine.ProcessEngines} and with its job executor, and its services can be used.</p>
   *
   * @param processEngine the process engine that was built
   */
  void postProcessEngineBuild(ProcessEngine processEngine);

}
