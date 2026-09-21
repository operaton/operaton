/*
 * Copyright 2026 the Operaton contributors.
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
package org.operaton.bpm.integrationtest.functional.cdi.beans;

import java.io.IOException;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.Callable;
import jakarta.inject.Inject;
import jakarta.servlet.annotation.WebServlet;
import jakarta.servlet.http.HttpServlet;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.operaton.bpm.engine.AuthorizationService;
import org.operaton.bpm.engine.CaseService;
import org.operaton.bpm.engine.DecisionService;
import org.operaton.bpm.engine.ExternalTaskService;
import org.operaton.bpm.engine.FilterService;
import org.operaton.bpm.engine.FormService;
import org.operaton.bpm.engine.HistoryService;
import org.operaton.bpm.engine.IdentityService;
import org.operaton.bpm.engine.ManagementService;
import org.operaton.bpm.engine.ProcessEngine;
import org.operaton.bpm.engine.RepositoryService;
import org.operaton.bpm.engine.RuntimeService;
import org.operaton.bpm.engine.TaskService;

/**
 * Injects every engine service exposed by the CDI producers of operaton-engine-cdi
 * and performs a cheap, side-effect free read call on each of them.
 * Responds with {@code engineServices=ok} if all services are usable, otherwise
 * with HTTP 500 and one line per service.
 */
@WebServlet(urlPatterns = "/engine-services-check")
public class EngineServicesInjectingServlet extends HttpServlet {

  private static final long serialVersionUID = 1L;

  @Inject
  private ProcessEngine processEngine;
  @Inject
  private RuntimeService runtimeService;
  @Inject
  private TaskService taskService;
  @Inject
  private RepositoryService repositoryService;
  @Inject
  private FormService formService;
  @Inject
  private HistoryService historyService;
  @Inject
  private IdentityService identityService;
  @Inject
  private ManagementService managementService;
  @Inject
  private AuthorizationService authorizationService;
  @Inject
  private FilterService filterService;
  @Inject
  private ExternalTaskService externalTaskService;
  @Inject
  private CaseService caseService;
  @Inject
  private DecisionService decisionService;

  @Override
  protected void doGet(HttpServletRequest req, HttpServletResponse resp) throws IOException {
    Map<String, Callable<Object>> probes = new LinkedHashMap<>();
    probes.put("processEngine", () -> processEngine.getName());
    probes.put("runtimeService", () -> runtimeService.createProcessInstanceQuery().count());
    probes.put("taskService", () -> taskService.createTaskQuery().count());
    probes.put("repositoryService", () -> repositoryService.createDeploymentQuery().count());
    probes.put("formService", () -> formService.getClass().getName());
    probes.put("historyService", () -> historyService.createHistoricProcessInstanceQuery().count());
    probes.put("identityService", () -> identityService.createUserQuery().count());
    probes.put("managementService", () -> managementService.createJobQuery().count());
    probes.put("authorizationService", () -> authorizationService.createAuthorizationQuery().count());
    probes.put("filterService", () -> filterService.createFilterQuery().count());
    probes.put("externalTaskService", () -> externalTaskService.createExternalTaskQuery().count());
    probes.put("caseService", () -> caseService.createCaseInstanceQuery().count());
    probes.put("decisionService", () -> decisionService.getClass().getName());

    StringBuilder details = new StringBuilder();
    boolean allOk = true;
    for (Map.Entry<String, Callable<Object>> probe : probes.entrySet()) {
      details.append(probe.getKey()).append('=');
      try {
        probe.getValue().call();
        details.append("ok");
      } catch (Exception e) {
        allOk = false;
        details.append("failed: ").append(e);
      }
      details.append(System.lineSeparator());
    }

    resp.setContentType("text/plain");
    if (allOk) {
      resp.getWriter().write("engineServices=ok");
    } else {
      resp.setStatus(HttpServletResponse.SC_INTERNAL_SERVER_ERROR);
      resp.getWriter().write(details.toString());
    }
  }
}
