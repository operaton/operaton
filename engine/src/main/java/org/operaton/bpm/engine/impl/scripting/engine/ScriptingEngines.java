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
package org.operaton.bpm.engine.impl.scripting.engine;

import javax.script.Bindings;
import javax.script.ScriptContext;
import javax.script.ScriptEngine;
import javax.script.ScriptEngineFactory;
import javax.script.ScriptEngineManager;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.application.AbstractProcessApplication;
import org.operaton.bpm.application.ProcessApplicationInterface;
import org.operaton.bpm.application.ProcessApplicationReference;
import org.operaton.bpm.application.ProcessApplicationUnavailableException;
import org.operaton.bpm.dmn.engine.impl.spi.el.DmnScriptEngineResolver;
import org.operaton.bpm.engine.ProcessEngineException;
import org.operaton.bpm.engine.delegate.VariableScope;
import org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.operaton.bpm.engine.impl.context.Context;

import static java.util.Objects.requireNonNull;
import static org.operaton.bpm.engine.impl.util.EnsureUtil.ensureNotNull;

/**
 * <p>Manager for JSR-223 {@link ScriptEngine} handling.</p>
 *
 * <p><strong>Resolving a script engine:</strong>
 * This class supports resolving a script engine for a given 'language name' (eg. 'groovy').
 * If the configuration option {@link #enableScriptEngineCaching} is set to true,
 * the class will attempt to cache 'cachable' script engines. We assume a {@link ScriptEngine} is
 * 'cachable' if it declares to be threadsafe (see {@link #isCachable(ScriptEngine)})</p>
 *
 * <p><strong>Custom Bindings:</strong> this class supports custom {@link Bindings}
 * implementations through the {@link #scriptBindingsFactory}. See {@link ScriptBindingsFactory}.</p>
 * </p>
 *
 * @author Tom Baeyens
 * @author Daniel Meyer
 */
public @NullMarked class ScriptingEngines implements DmnScriptEngineResolver {

  public static final String DEFAULT_SCRIPTING_LANGUAGE = "juel";
  public static final String GROOVY_SCRIPTING_LANGUAGE = "groovy";
  public static final String JAVASCRIPT_SCRIPTING_LANGUAGE = "javascript";
  public static final String ECMASCRIPT_SCRIPTING_LANGUAGE = "ecmascript";

  public static final String GRAAL_JS_SCRIPT_ENGINE_NAME = "Graal.js";
  public static final String JYTHON_SCRIPT_ENGINE_NAME = "jython";
  public static final String DEFAULT_JS_SCRIPTING_LANGUAGE = GRAAL_JS_SCRIPT_ENGINE_NAME;

  protected ScriptEngineResolver scriptEngineResolver;
  protected @Nullable ScriptBindingsFactory scriptBindingsFactory;

  protected boolean enableScriptEngineCaching = true;

  public ScriptingEngines(ScriptBindingsFactory scriptBindingsFactory, ScriptEngineResolver scriptEngineResolver) {
    this(scriptEngineResolver);
    this.scriptBindingsFactory = scriptBindingsFactory;
  }

  public ScriptingEngines(ScriptEngineResolver scriptEngineResolver) {
    this.scriptEngineResolver = scriptEngineResolver;
  }

  public boolean isEnableScriptEngineCaching() {
    return enableScriptEngineCaching;
  }

  public void setEnableScriptEngineCaching(boolean enableScriptEngineCaching) {
    this.enableScriptEngineCaching = enableScriptEngineCaching;
  }

  public ScriptEngineManager getScriptEngineManager() {
    return scriptEngineResolver.getScriptEngineManager();
  }

  public ScriptingEngines addScriptEngineFactory(ScriptEngineFactory scriptEngineFactory) {
    scriptEngineResolver.addScriptEngineFactory(scriptEngineFactory);
    return this;
  }

  /**
   * Loads the given script engine by language name. Will throw an exception if no script engine can be loaded for the given language name.
   *
   * @param language the name of the script language to lookup an implementation for
   * @return the script engine
   * @throws ProcessEngineException if no such engine can be found.
   */
  @Override
  public ScriptEngine getScriptEngineForLanguage(String language) {

    if (language != null) {
      language = language.toLowerCase();
    }

    ProcessApplicationReference pa = Context.getCurrentProcessApplication();
    ProcessEngineConfigurationImpl config = Context.getProcessEngineConfiguration();

    ScriptEngine engine = null;
    if (config.isEnableFetchScriptEngineFromProcessApplication() && pa != null) {
      engine = getPaScriptEngine(language, pa);
    }

    if(engine == null) {
      engine = getGlobalScriptEngine(language);
    }

    return engine;
  }

  protected @Nullable ScriptEngine getPaScriptEngine(String language, ProcessApplicationReference pa) {
    try {
      ProcessApplicationInterface processApplication = pa.getProcessApplication();
      ProcessApplicationInterface rawObject = processApplication.getRawObject();

      if (rawObject instanceof AbstractProcessApplication abstractProcessApplication) {
        return abstractProcessApplication.getScriptEngineForName(language, enableScriptEngineCaching);
      }
      return null;
    }
    catch (ProcessApplicationUnavailableException e) {
      throw new ProcessEngineException("Process Application is unavailable.", e);
    }
  }

  protected ScriptEngine getGlobalScriptEngine(String language) {

    ScriptEngine scriptEngine = scriptEngineResolver.getScriptEngine(language, enableScriptEngineCaching);

    ensureNotNull("Can't find scripting engine for '%s'".formatted(language), "scriptEngine", scriptEngine);

    return scriptEngine;
  }

  /**
   * override to build a Spring-aware Scripting engine
   */
  public Bindings createBindings(ScriptEngine scriptEngine, @Nullable VariableScope variableScope) {
    if (!isCachableEngine(scriptEngine)) {
      return createBindingsForNonCachableEngine(scriptEngine, variableScope);
    }
    return requireNonNull(scriptBindingsFactory).createBindings(variableScope, scriptEngine.createBindings());
  }

  /**
   * Creates bindings for non-cachable script engines (e.g., GraalJS) by using the engine's
   * default ENGINE_SCOPE bindings directly, populated with resolver values.
   * <p>
   * This avoids wrapping the engine's bindings in {@link ScriptBindings}, which would cause
   * GraalJS to create additional polyglot Contexts during evaluation. GraalJS checks if
   * ENGINE_SCOPE bindings are {@code GraalJSBindings} and creates a new polyglot Context
   * when they are not. By using the engine's default bindings (which ARE GraalJSBindings),
   * the existing polyglot Context is reused, preventing a memory leak under sustained load.
   * </p>
   * <p>
   * <strong>Note:</strong> The {@code autoStoreScriptVariables} feature
   * ({@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setAutoStoreScriptVariables})
   * is not supported for non-cachable engines like GraalJS. GraalJS evaluates scripts inside
   * a native polyglot Context and does not write script-local variables back to the Java
   * bindings object.
   * Use explicit {@code execution.setVariable()} calls inside scripts to persist variables.
   * </p>
   */
  private Bindings createBindingsForNonCachableEngine(ScriptEngine scriptEngine, @Nullable VariableScope variableScope) {
    Bindings engineBindings = scriptEngine.getBindings(ScriptContext.ENGINE_SCOPE);
    for (ResolverFactory resolverFactory : requireNonNull(scriptBindingsFactory).getResolverFactories()) {
      Resolver resolver = resolverFactory.createResolver(variableScope);
      if (resolver != null) {
        for (String key : resolver.keySet()) {
          engineBindings.put(key, resolver.get(key));
        }
      }
    }
    return engineBindings;
  }

  /**
   * Checks if the given script engine is cachable ({@code THREADING} parameter is not {@code null}).
   * Non-cachable engines like GraalJS require special bindings handling to avoid
   * creating additional polyglot Contexts per evaluation. They do not support the {@code THREADING} parameter.
   */
  public static boolean isCachableEngine(ScriptEngine scriptEngine) {
    Object threading = scriptEngine.getFactory().getParameter("THREADING");
    return threading != null;
  }

  public @Nullable ScriptBindingsFactory getScriptBindingsFactory() {
    return scriptBindingsFactory;
  }

  public void setScriptBindingsFactory(@Nullable ScriptBindingsFactory scriptBindingsFactory) {
    this.scriptBindingsFactory = scriptBindingsFactory;
  }

  public void setScriptEngineResolver(ScriptEngineResolver scriptEngineResolver) {
    this.scriptEngineResolver = scriptEngineResolver;
  }
}
