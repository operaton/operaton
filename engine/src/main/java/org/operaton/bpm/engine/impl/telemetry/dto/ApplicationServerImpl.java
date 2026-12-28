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

import org.operaton.bpm.engine.telemetry.ApplicationServer;

import static org.operaton.bpm.engine.impl.util.ParseUtil.parseServerVendor;

public @NullMarked class ApplicationServerImpl implements ApplicationServer {

  protected @Nullable String vendor;
  protected @Nullable String version;

  public ApplicationServerImpl(@Nullable String vendor, @Nullable String version) {
    this.vendor = vendor;
    this.version = version;
  }

  public ApplicationServerImpl(String version) {
    this.vendor = parseServerVendor(version);
    this.version = version;
  }

  @Override
  public @Nullable String getVendor() {
    return vendor;
  }

  public void setVendor(@Nullable String vendor) {
    this.vendor = vendor;
  }

  @Override
  public @Nullable String getVersion() {
    return version;
  }

  public void setVersion(@Nullable String version) {
    this.version = version;
  }

}
