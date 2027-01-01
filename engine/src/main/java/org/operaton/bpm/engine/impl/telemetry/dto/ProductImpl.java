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
package org.operaton.bpm.engine.impl.telemetry.dto;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.telemetry.Product;

public @NullMarked class ProductImpl implements Product {

  protected @Nullable String name;
  protected @Nullable String version;
  protected @Nullable String edition;
  protected InternalsImpl internals;

  public ProductImpl(@Nullable String name, @Nullable String version, @Nullable String edition, InternalsImpl internals) {
    this.name = name;
    this.version = version;
    this.edition = edition;
    this.internals = internals;
  }

  public ProductImpl(ProductImpl other) {
    this(other.name, other.version, other.edition, new InternalsImpl(other.internals));
  }

  @Override
  public @Nullable String getName() {
    return name;
  }

  public void setName(@Nullable String name) {
    this.name = name;
  }

  @Override
  public @Nullable String getVersion() {
    return version;
  }

  public void setVersion(@Nullable String version) {
    this.version = version;
  }

  @Override
  public @Nullable String getEdition() {
    return edition;
  }

  public void setEdition(@Nullable String edition) {
    this.edition = edition;
  }

  @Override
  public InternalsImpl getInternals() {
    return internals;
  }

  public void setInternals(InternalsImpl internals) {
    this.internals = internals;
  }

}
