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
package org.operaton.bpm.engine.impl.cmmn.model;

import java.io.Serial;
import java.io.Serializable;

import org.jspecify.annotations.NonNull;
import org.jspecify.annotations.NullUnmarked;

/**
 *
 * @author Deivarayan Azhagappan
 *
 */

public @NullUnmarked class CmmnVariableOnPartDeclaration implements Serializable {

  @Serial private static final long serialVersionUID = 1L;

  protected String variableEvent;
  protected String variableName;

  public String getVariableEvent() {
    return variableEvent;
  }

  public void setVariableEvent(@NonNull String variableEvent) {
    this.variableEvent = variableEvent;
  }

  public String getVariableName() {
    return variableName;
  }

  public void setVariableName(@NonNull String variableName) {
    this.variableName = variableName;
  }

}
