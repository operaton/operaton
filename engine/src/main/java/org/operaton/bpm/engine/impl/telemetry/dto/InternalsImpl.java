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

import java.util.Date;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

import com.google.gson.annotations.SerializedName;
import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.telemetry.Command;
import org.operaton.bpm.engine.telemetry.Internals;
import org.operaton.bpm.engine.telemetry.Metric;

public @NullMarked class InternalsImpl implements Internals {

  public static final String SERIALIZED_APPLICATION_SERVER = "application-server";
  public static final String SERIALIZED_OPERATON_INTEGRATION = "operaton-integration";
  public static final String SERIALIZED_LICENSE_KEY = "license-key";
  public static final String SERIALIZED_DATA_COLLECTION_START_DATE = "data-collection-start-date";

  protected @Nullable DatabaseImpl database;
  @SerializedName(SERIALIZED_APPLICATION_SERVER)
  protected @Nullable ApplicationServerImpl applicationServer;
  @SerializedName(SERIALIZED_OPERATON_INTEGRATION)
  protected @Nullable Set<String> operatonIntegration;
  @SerializedName(SERIALIZED_DATA_COLLECTION_START_DATE)
  protected @Nullable Date dataCollectionStartDate;
  protected @Nullable Map<String, Command> commands;
  protected @Nullable Map<String, Metric> metrics;
  protected @Nullable Set<String> webapps;

  protected @Nullable JdkImpl jdk;

  public InternalsImpl() {
    this(null, null, null);
  }

  public InternalsImpl(@Nullable DatabaseImpl database, @Nullable ApplicationServerImpl server, @Nullable JdkImpl jdk) {
    this.database = database;
    this.applicationServer = server;
    this.commands = new HashMap<>();
    this.jdk = jdk;
    this.operatonIntegration = new HashSet<>();
  }

  public InternalsImpl(InternalsImpl internals) {
    this(internals.database, internals.applicationServer, internals.jdk);
    this.operatonIntegration = internals.operatonIntegration == null ? null : new HashSet<>(internals.getOperatonIntegration());
    this.commands = new HashMap<>(internals.getCommands());
    this.metrics = internals.metrics == null ? null : new HashMap<>(internals.getMetrics());
    this.webapps = internals.webapps;
    this.dataCollectionStartDate = internals.dataCollectionStartDate;
  }

  @Override
  public @Nullable DatabaseImpl getDatabase() {
    return database;
  }

  public void setDatabase(@Nullable DatabaseImpl database) {
    this.database = database;
  }

  @Override
  public @Nullable ApplicationServerImpl getApplicationServer() {
    return applicationServer;
  }

  public void setApplicationServer(@Nullable ApplicationServerImpl applicationServer) {
    this.applicationServer = applicationServer;
  }

  @Override
  public @Nullable Date getDataCollectionStartDate() {
    return dataCollectionStartDate;
  }

  public void setDataCollectionStartDate(@Nullable Date dataCollectionStartDate) {
    this.dataCollectionStartDate = dataCollectionStartDate;
  }

  @Override
  public @Nullable Map<String, Command> getCommands() {
    return commands;
  }

  public void setCommands(@Nullable Map<String, Command> commands) {
    this.commands = commands;
  }

  public void putCommand(String commandName, int count) {
    if (commands == null) {
      commands = new HashMap<>();
    }

    commands.put(commandName, new CommandImpl(count));
  }

  @Override
  public @Nullable Map<String, Metric> getMetrics() {
    return metrics;
  }

  public void setMetrics(@Nullable Map<String, Metric> metrics) {
    this.metrics = metrics;
  }

  public void putMetric(String metricName, int count) {
    if (metrics == null) {
      metrics = new HashMap<>();
    }

    metrics.put(metricName, new MetricImpl(count));
  }

  public void mergeDynamicData(InternalsImpl other) {
    this.commands = other.commands;
    this.metrics = other.metrics;
  }

  @Override
  public @Nullable JdkImpl getJdk() {
    return jdk;
  }

  public void setJdk(@Nullable JdkImpl jdk) {
    this.jdk = jdk;
  }

  @Override
  public @Nullable Set<String> getOperatonIntegration() {
    return operatonIntegration;
  }

  public void setOperatonIntegration(@Nullable Set<String> operatonIntegration) {
    this.operatonIntegration = operatonIntegration;
  }

  @Override
  public @Nullable Set<String> getWebapps() {
    return webapps;
  }

  public void setWebapps(@Nullable Set<String> webapps) {
    this.webapps = webapps;
  }
}
