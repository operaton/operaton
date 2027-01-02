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
package org.operaton.bpm.engine.impl.scripting.env;

/**
 * Resolver for environment scripts.
 *
 * <p>An environment script is evaluated by the script engine before each script of the same language that the
 * engine executes. It typically provides imports or library functions to the script.</p>
 *
 * <p>The {@link ScriptingEnvironment} asks all resolvers, in the order of their registration, the first time a
 * script of a given language is executed. It compiles and caches the resolved scripts, so a resolver is usually
 * called only once per language. For scripts that run in the context of a process application, the environment
 * scripts are resolved and cached per process application, unless the engine property
 * {@code enableFetchScriptEngineFromProcessApplication} is {@code false}.</p>
 *
 * <p>Resolvers are registered by adding them to the list returned by
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#getEnvScriptResolvers()}, for example
 * in {@link org.operaton.bpm.engine.impl.cfg.ProcessEnginePlugin#postInit postInit} of a process engine plugin.
 * The engine creates the list during its initialization, so it is not available earlier. Alternatively the
 * complete list is set with the property {@code envScriptResolvers} before the engine is built.</p>
 *
 * <pre>{@code
 * public void postInit(ProcessEngineConfigurationImpl configuration) {
 *   configuration.getEnvScriptResolvers().add(language ->
 *       "javascript".equals(language) ? new String[] { "var taxRate = 0.19;" } : null);
 * }
 * }</pre>
 *
 * <p>A resolver may be called by several threads and must be thread-safe. An exception thrown by a resolver makes
 * the execution of the script fail.</p>
 *
 * <p>This interface is a supported extension point although it lives in an {@code impl} package.</p>
 *
 * @author Daniel Meyer
 *
 */
public interface ScriptEnvResolver {

  /**
   * Resolves a set of environment scripts for a given script language.
   *
   * <p>The engine first passes the language declared for the script, in lower case. If no resolver provides a
   * script for it, the engine asks again with the language name reported by the script engine, in lower case.</p>
   *
   * @param language the script language to resolve env scripts for.
   * @return an array of environment script sources or empty array if this
   * resolver does not provide any scripts for the given language. {@code null} is treated like an empty array
   */
  String[] resolve(String language);

}
