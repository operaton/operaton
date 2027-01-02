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
package org.operaton.bpm.engine;

import org.jspecify.annotations.NullMarked;

/**
 * Factory for the instances of delegate classes that a process or case model references by class name.
 * This SPI hides differences between CDI, Spring and other containers.
 *
 * <p>The engine asks the factory for an instance each time it invokes such a delegate, for example for these
 * declarations:</p>
 *
 * <pre>{@code
 * <operaton:taskListener event="create" class="org.example.MyListener" />
 * <serviceTask id="chargeCard" operaton:class="org.example.MyJavaDelegate" />
 * }</pre>
 *
 * <p>After the factory has returned an instance, the engine injects the fields declared in the model
 * ({@code operaton:field}) into it. An implementation that returns a shared instance, such as a singleton bean,
 * exposes that instance to these injections.</p>
 *
 * <p>The factory is registered with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setArtifactFactory(ArtifactFactory)}
 * (property {@code artifactFactory}). The following implementations exist:</p>
 * <ul>
 *   <li>{@link org.operaton.bpm.engine.impl.DefaultArtifactFactory DefaultArtifactFactory} is the default. It creates a
 *   new instance
 *   with the no-argument constructor of the class.</li>
 *   <li>{@code SpringArtifactFactory} returns the bean of the given type from the Spring application context.
 *   {@code SpringProcessEngineConfiguration} uses it if no other factory is configured.</li>
 *   <li>{@code CdiArtifactFactory} utilizes the BeanManager to resolve the Contextual Instances.
 *   {@code CdiStandaloneProcessEngineConfiguration} uses it.</li>
 * </ul>
 *
 * <p>The Spring and CDI implementations fall back to the default implementation if the container has no bean of
 * the given type.</p>
 *
 * <p>A process engine uses one factory instance in all its threads, so an implementation must be thread-safe.</p>
 *
 * @author <a href="mailto:struberg@yahoo.de">Mark Struberg</a>
 */
@NullMarked
public interface ArtifactFactory {
  /**
   * Returns an instance of the given class.
   *
   * <p>Invoked inside the command that executes the delegate. If an implementation throws an exception, the engine
   * wraps it in a {@link ProcessEngineException} and the command fails.</p>
   *
   * @param clazz the delegate class that the model references
   * @return the instance to invoke, either newly created or managed by the container
   */
  <T> T getArtifact(Class<T> clazz);

}
