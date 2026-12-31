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
package org.operaton.bpm.application;

import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.ServiceLoader;
import java.util.concurrent.Callable;
import jakarta.el.BeanELResolver;
import jakarta.el.ELResolver;
import org.jspecify.annotations.Nullable;

import javax.script.ScriptEngine;

import org.operaton.bpm.application.impl.DefaultElResolverLookup;
import org.operaton.bpm.application.impl.ProcessApplicationLogger;
import org.operaton.bpm.application.impl.ProcessApplicationScriptEnvironment;
import org.operaton.bpm.container.RuntimeContainerDelegate;
import org.operaton.bpm.engine.ProcessEngines;
import org.operaton.bpm.engine.delegate.ExecutionListener;
import org.operaton.bpm.engine.delegate.TaskListener;
import org.operaton.bpm.engine.impl.ProcessEngineLogger;
import org.operaton.bpm.engine.impl.context.Context;
import org.operaton.bpm.engine.impl.scripting.ExecutableScript;
import org.operaton.bpm.engine.impl.util.ClassLoaderUtil;
import org.operaton.bpm.engine.impl.variable.serializer.VariableSerializers;
import org.operaton.bpm.engine.repository.DeploymentBuilder;


/**
 * Base class for process applications, implementing the parts of {@link ProcessApplicationInterface} that do
 * not depend on the runtime environment.
 *
 * <p>A process application is not meant to extend this class directly but one of the environment-specific
 * subclasses, which add the lifecycle integration, the {@link #getReference() reference} and the detection of
 * the name:</p>
 * <ul>
 * <li>{@link org.operaton.bpm.application.impl.JakartaServletProcessApplication} in a servlet container</li>
 * <li>{@link org.operaton.bpm.application.impl.JakartaEjbProcessApplication} in a Jakarta EE application
 * server</li>
 * <li>{@link org.operaton.bpm.application.impl.EmbeddedProcessApplication} in a Java SE application</li>
 * </ul>
 *
 * <p>Extend this class directly only to support another environment. Such a subclass has to implement
 * {@link #getReference()} and {@link #autodetectProcessApplicationName()} and to call {@link #deploy()} and
 * {@link #undeploy()} when the application starts and stops.</p>
 *
 * <p>The following hooks can be overridden by the application-provided subclass:</p>
 * <ul>
 * <li>{@link #createDeployment(String, DeploymentBuilder)} adds resources to a deployment programmatically.</li>
 * <li>{@link #getExecutionListener()} and {@link #getTaskListener()} provide listeners for all process
 * instances of this process application.</li>
 * <li>{@link #getProperties()} publishes properties of this process application.</li>
 * <li>{@link #execute(Callable, InvocationContext)} hooks into every invocation the process engine makes into
 * this process application.</li>
 * <li>{@link #initProcessApplicationElResolver()} provides the EL resolver of this process application.</li>
 * <li>A method annotated with {@link PostDeploy} is invoked after the deployment, a method annotated with
 * {@link PreUndeploy} before the undeployment.</li>
 * </ul>
 *
 * <p>The process engine calls into an instance from several threads at the same time. The state this class
 * keeps itself is initialized lazily in synchronized methods; state added by a subclass has to be thread-safe
 * as well.</p>
 *
 * @author Daniel Meyer
 */
public abstract class AbstractProcessApplication implements ProcessApplicationInterface {

  private static final ProcessApplicationLogger LOG = ProcessEngineLogger.PROCESS_APPLICATION_LOGGER;

  protected ELResolver processApplicationElResolver;
  protected BeanELResolver processApplicationBeanElResolver;
  protected ProcessApplicationScriptEnvironment processApplicationScriptEnvironment;

  protected VariableSerializers variableSerializers;

  protected boolean isDeployed;

  protected String defaultDeployToEngineName = ProcessEngines.NAME_DEFAULT;

  // deployment /////////////////////////////////////////////////////

  @Override
  public void deploy() {
    if (isDeployed) {
      LOG.alreadyDeployed();
    } else {
      try {
        ProcessApplicationReference reference = getReference();
        Context.setCurrentProcessApplication(reference);

        // deploy the application
        RuntimeContainerDelegate.INSTANCE.get().deployProcessApplication(this);
        isDeployed = true;

      } finally {
        Context.removeCurrentProcessApplication();

      }
    }
  }

  @Override
  public void undeploy() {
    if (!isDeployed) {
      LOG.notDeployed();
    } else {
      // delegate stopping of the process application to the runtime container.
      RuntimeContainerDelegate.INSTANCE.get().undeployProcessApplication(this);
      isDeployed = false;
    }
  }

  @Override
  public void createDeployment(String processArchiveName, DeploymentBuilder deploymentBuilder) {
    // default implementation does nothing
  }

  // Runtime ////////////////////////////////////////////

  @Override
  public String getName() {
    Class<? extends AbstractProcessApplication> processApplicationClass = getClass();
    String name = null;

    ProcessApplication annotation = processApplicationClass.getAnnotation(ProcessApplication.class);
    if (annotation != null) {
      name = annotation.value();

      if (name == null || name.isEmpty()) {
        name = annotation.name();
      }
    }


    if (name == null || name.isEmpty()) {
      name = autodetectProcessApplicationName();
    }

    return name;
  }

  /**
   * Determines the name of this process application from the runtime environment. Invoked by {@link #getName()}
   * if the class is not annotated with {@link ProcessApplication} or if the annotation specifies no name.
   *
   * @return the detected name, which has to be unique among the process applications of the runtime container
   */
  protected abstract String autodetectProcessApplicationName();

  @Override
  public <T> T execute(Callable<T> callable) throws ProcessApplicationExecutionException {
    ClassLoader originalClassloader = ClassLoaderUtil.getContextClassloader();
    ClassLoader processApplicationClassloader = getProcessApplicationClassloader();

    try {
      ClassLoaderUtil.setContextClassloader(processApplicationClassloader);

      return callable.call();

    } catch (Exception e) {
      throw LOG.processApplicationExecutionException(e);
    } finally {
      ClassLoaderUtil.setContextClassloader(originalClassloader);
    }
  }

  @Override
  public <T> T execute(Callable<T> callable, InvocationContext invocationContext) throws ProcessApplicationExecutionException {
    // allows to hook into the invocation
    return execute(callable);
  }

  @Override
  public ClassLoader getProcessApplicationClassloader() {
    // the default implementation uses the classloader that loaded
    // the application-provided subclass of this class.
    return ClassLoaderUtil.getClassloader(getClass());
  }

  @Override
  public ProcessApplicationInterface getRawObject() {
    return this;
  }

  @Override
  public Map<String, String> getProperties() {
    return Collections.emptyMap();
  }

  @Override
  public synchronized ELResolver getElResolver() {
    if (processApplicationElResolver == null) {
      processApplicationElResolver = initProcessApplicationElResolver();
    }
    return processApplicationElResolver;

  }

  @Override
  public synchronized BeanELResolver getBeanElResolver() {
    if (processApplicationBeanElResolver == null) {
      processApplicationBeanElResolver = new BeanELResolver();
    }
    return processApplicationBeanElResolver;
  }

  /**
   * Initializes the EL resolver provided by this process application. Invoked once, on the first call of
   * {@link #getElResolver()}.
   *
   * <p>This implementation uses the Java SE {@link ServiceLoader} facilities for resolving implementations of
   * {@link ProcessApplicationElResolver} and combines the resolvers they provide into one composite resolver.</p>
   *
   * <p>If you want to provide a custom implementation in your application, place a file named
   * {@code META-INF/services/org.operaton.bpm.application.ProcessApplicationElResolver} inside your application
   * which contains the fully qualified class name of your implementation. Or simply override this method.</p>
   *
   * @return the EL resolver of this process application, or {@code null} if no
   *         {@code ProcessApplicationElResolver} is found
   */
  protected ELResolver initProcessApplicationElResolver() {

    return DefaultElResolverLookup.lookupResolver(this);

  }

  @Override
  public @Nullable ExecutionListener getExecutionListener() {
    return null;
  }

  @Override
  public @Nullable TaskListener getTaskListener() {
    return null;
  }

  /**
   * Returns a script engine that is resolved with the {@link #getProcessApplicationClassloader() class loader of
   * this process application}, so that script engines packaged with the application are found. The process
   * engine calls this method for a script that is executed in the context of this process application, if
   * the engine configuration property {@code enableFetchScriptEngineFromProcessApplication} is {@code true}.
   *
   * @param name the name of the script language
   * @param cache whether the script engine is kept and returned again for later calls with the same name
   * @see ProcessApplicationScriptEnvironment#getScriptEngineForName(String, boolean)
   */
  public ScriptEngine getScriptEngineForName(String name, boolean cache) {
    return getProcessApplicationScriptEnvironment().getScriptEngineForName(name, cache);
  }

  /**
   * Returns the cache of the environment scripts that the process engine has resolved for this process
   * application, by script language. The process engine fills the returned map.
   *
   * @see ProcessApplicationScriptEnvironment#getEnvironmentScripts()
   * @see org.operaton.bpm.engine.impl.scripting.env.ScriptEnvResolver
   */
  public Map<String, List<ExecutableScript>> getEnvironmentScripts() {
    return getProcessApplicationScriptEnvironment().getEnvironmentScripts();
  }

  protected synchronized ProcessApplicationScriptEnvironment getProcessApplicationScriptEnvironment() {
    if (processApplicationScriptEnvironment == null) {
      processApplicationScriptEnvironment = new ProcessApplicationScriptEnvironment(this);
    }
    return processApplicationScriptEnvironment;
  }

  /**
   * Returns the variable serializers that only apply in the context of this process application. When the
   * process engine reads or writes a variable in the context of this process application, such a serializer
   * replaces the serializer of the process engine configuration that has the same name; serializers with
   * other names are added after those of the process engine configuration.
   *
   * @return the serializers of this process application, or {@code null} if none have been set
   */
  public VariableSerializers getVariableSerializers() {
    return variableSerializers;
  }

  public void setVariableSerializers(VariableSerializers variableSerializers) {
    this.variableSerializers = variableSerializers;
  }

  /**
   * Provides the name of the process engine a process archive is deployed to, if it defines no process engine
   * in {@code processes.xml}.
   *
   * @return the default deploy-to process engine name.
   *         The default value is {@value org.operaton.bpm.engine.ProcessEngines#NAME_DEFAULT}.
   */
  public String getDefaultDeployToEngineName() {
    return defaultDeployToEngineName;
  }

  /**
   * Programmatically sets the name of the process engine to deploy to if no process engine
   * is defined in {@code processes.xml}. This allows to circumvent the "default" process
   * engine name and set a custom one. Has to be called before {@link #deploy()}.
   */
  protected void setDefaultDeployToEngineName(String defaultDeployToEngineName) {
    this.defaultDeployToEngineName = defaultDeployToEngineName;
  }
}
