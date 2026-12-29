/*
 * Copyright 2025 the Operaton contributors.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at:
 *
 *     https://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package org.operaton.bpm.integrationtest;

import java.util.Map;
import java.util.function.Function;

import org.jboss.arquillian.container.spi.ContainerRegistry;
import org.jboss.arquillian.core.api.annotation.Observes;
import org.jboss.arquillian.core.spi.ServiceLoader;
import org.testcontainers.containers.JdbcDatabaseContainer;

import org.operaton.impl.test.utils.testcontainers.OperatonDb2ContainerProvider;
import org.operaton.impl.test.utils.testcontainers.OperatonMSSQLContainerProvider;
import org.operaton.impl.test.utils.testcontainers.OperatonMariaDBContainerProvider;
import org.operaton.impl.test.utils.testcontainers.OperatonMySqlContainerProvider;
import org.operaton.impl.test.utils.testcontainers.OperatonOracleContainerProvider;
import org.operaton.impl.test.utils.testcontainers.OperatonPostgreSQLContainerProvider;

/**
 * {@link org.jboss.arquillian.core.api.annotation.Observer} for Arquillian lifecycle events.
 * Observes {@link ContainerRegistry} event and facilitates the ability to start jdbc database
 * container before and provide connection information to Arquillian container.
 */
@SuppressWarnings("rawtypes")
public class ArquillianEventObserver {

  private static final String POSTGRES = "postgres";
  private static final String POSTGRES_VERSION = "14";

  private static final String SQLSERVER = "sqlserver";
  private static final String SQLSERVER_VERSION = "2022-latest";

  private static final String MARIADB = "mariadb";
  private static final String MARIADB_VERSION = "10.11";

  private static final String ORACLE = "oracle";
  private static final String ORACLE_VERSION = "21-faststart";

  private static final String DB2 = "db2";
  private static final String DB2_VERSION = "12.1.2.0";

  private static final String MYSQL = "mysql";
  private static final String MYSQL_VERSION = "8.4";

  private static final Map<String, String> DEFAULT_VERSIONS = Map.of(
          POSTGRES, POSTGRES_VERSION,
          SQLSERVER, SQLSERVER_VERSION,
          MARIADB, MARIADB_VERSION,
          ORACLE, ORACLE_VERSION,
          DB2, DB2_VERSION,
          MYSQL, MYSQL_VERSION
  );

  // Container instances are created on demand, so that only the requested database container is created
  private static final Map<String, Function<String, JdbcDatabaseContainer>> CONTAINER_FACTORIES = Map.of(
          POSTGRES, new OperatonPostgreSQLContainerProvider()::newInstance,
          SQLSERVER, new OperatonMSSQLContainerProvider()::newInstance,
          MARIADB, new OperatonMariaDBContainerProvider()::newInstance,
          ORACLE, new OperatonOracleContainerProvider()::newInstance,
          DB2, new OperatonDb2ContainerProvider()::newInstance,
          MYSQL, new OperatonMySqlContainerProvider()::newInstance
  );

  /**
   * Listens for the Arquillian ContainerRegistry event to start the appropriate jdbc database container
   * via testcontainers before the actual Arquillian container is started. Which database container is
   * started depends on two system properties:
   * <code>databaseType</code> selects the database, and the optional <code>databaseVersion</code> overrides
   * the default version of its container image.
   * These should be passed as VM arguments for local testing and are preconfigured in the appropriate
   * Maven profiles
   *
   * @param registry      arquillian container registry
   * @param serviceLoader arquillian server loader
   */
  public void onContainerRegistryEvent(@Observes ContainerRegistry registry, ServiceLoader serviceLoader) {
    var containerName = System.getProperty("databaseType");

      //Assume that there is only one container in the registry
      registry.getContainers().stream().findFirst().ifPresent(container -> {
        var jvmArguments = container.getContainerConfiguration().getContainerProperty("javaVmArguments");
        if (containerName != null && CONTAINER_FACTORIES.containsKey(containerName)) {
          var databaseVersion = System.getProperty("databaseVersion");
          var version = databaseVersion == null || databaseVersion.isBlank()
              ? DEFAULT_VERSIONS.get(containerName)
              : databaseVersion;
          JdbcDatabaseContainer dbContainer = CONTAINER_FACTORIES.get(containerName).apply(version);
          dbContainer.start();
          jvmArguments += " -Dengine-connection-url=" + dbContainer.getJdbcUrl();
          jvmArguments += " -Ddatabase.username=" + dbContainer.getUsername();
          jvmArguments += " -Ddatabase.password=" + dbContainer.getPassword();
        }

        if(Boolean.parseBoolean(System.getProperty("debugArquillianContainer"))) {
          jvmArguments += " -Xmx1024m -Xrunjdwp:transport=dt_socket,address=8787,server=y,suspend=y";
        }

        container.getContainerConfiguration().overrideProperty("javaVmArguments", jvmArguments);
      });
  }
}
