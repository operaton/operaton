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
package org.operaton.bpm.engine.impl.bpmn.parser;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.delegate.Expression;

/**
 * A data association (Input or Output) between a source and a target
 */
public @NullMarked class DataAssociation {

  protected @Nullable String source;

  protected @Nullable Expression sourceExpression;

  protected @Nullable String target;

  protected @Nullable String variables;

  protected @Nullable Expression businessKeyExpression;

  protected DataAssociation(@Nullable String source, @Nullable String target) {
    this.source = source;
    this.target = target;
  }

  protected DataAssociation(@Nullable Expression sourceExpression, @Nullable String target) {
    this.sourceExpression = sourceExpression;
    this.target = target;
  }

  protected DataAssociation(@Nullable String variables) {
    this.variables = variables;
  }

  protected DataAssociation(@Nullable Expression businessKeyExpression) {
    this.businessKeyExpression = businessKeyExpression;
  }

  public @Nullable String getSource() {
    return source;
  }

  public @Nullable String getTarget() {
    return target;
  }


  public @Nullable Expression getSourceExpression() {
    return sourceExpression;
  }

  public @Nullable String getVariables() {
    return variables;
  }

  public @Nullable Expression getBusinessKeyExpression() {
    return businessKeyExpression;
  }
}
