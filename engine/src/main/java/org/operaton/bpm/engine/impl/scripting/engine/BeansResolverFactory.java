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

import java.util.Set;

import org.operaton.bpm.engine.delegate.VariableScope;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;
import org.operaton.bpm.engine.impl.context.Context;


/**
 * @author Tom Baeyens
 */
public @NullMarked class BeansResolverFactory implements ResolverFactory, Resolver {

  @Override
  public Resolver createResolver(@Nullable VariableScope variableScope) {
    return this;
  }

  @Override
  public boolean containsKey(Object key) {
    return Context.getProcessEngineConfiguration().getBeans().containsKey(key);
  }

  @Override
  public @Nullable Object get(Object key) {
    return Context.getProcessEngineConfiguration().getBeans().get(key);
  }

  @Override
  public Set<String> keySet() {
    return (Set) Context.getProcessEngineConfiguration().getBeans().keySet();
  }
}
