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
package org.operaton.bpm.engine.impl.history.event;

import org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;

/**
 * Provider of the host name that identifies the node a process engine runs on.
 *
 * <p>The engine writes the host name to the historic job log, see
 * {@link org.operaton.bpm.engine.history.HistoricJobLog#getHostname()}, and uses it as the reporter id of its
 * metrics. It calls the provider once while the engine configuration is initialized, and only if no host name is
 * set with the property {@code hostname}. An exception thrown by the provider makes the engine startup fail.</p>
 *
 * <p>The provider is registered with
 * {@link ProcessEngineConfigurationImpl#setHostnameProvider(HostnameProvider)} (property {@code hostnameProvider}).
 * If none is configured, the engine uses {@link SimpleIpBasedProvider}. It returns the IP address of the local
 * host and the name of the process engine, separated by {@code $}.</p>
 *
 * <p>This interface replaces the deprecated {@link org.operaton.bpm.engine.impl.metrics.MetricsReporterIdProvider
 * MetricsReporterIdProvider},
 * which the engine ignores as soon as a host name or a custom {@code HostnameProvider} is configured.</p>
 *
 * <p>This interface is a supported extension point although it lives in an {@code impl} package.</p>
 */
public interface HostnameProvider {

  /**
   * Provides a {@code String} that identifies the host of the given process engine.
   *
   * @param processEngineConfiguration of the process engine that will run on the current host. Its initialization
   * is not finished when this method is called
   * @return a String identifying the current host
   */
  String getHostname(ProcessEngineConfigurationImpl processEngineConfiguration);
}
