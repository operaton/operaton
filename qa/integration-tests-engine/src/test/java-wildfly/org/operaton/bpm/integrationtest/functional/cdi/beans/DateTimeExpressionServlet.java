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
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import jakarta.inject.Inject;
import jakarta.servlet.annotation.WebServlet;
import jakarta.servlet.http.HttpServlet;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.operaton.bpm.engine.ManagementService;
import org.operaton.bpm.engine.RuntimeService;
import org.operaton.bpm.engine.TaskService;
import org.operaton.bpm.engine.runtime.Job;
import org.operaton.bpm.engine.runtime.ProcessInstance;
import org.operaton.bpm.engine.task.Task;

/**
 * Starts a process whose user task and timer use {@code ${dateTime().plusWeeks(1).toDate()}}
 * and whose assignee is resolved from the CDI bean {@link AssigneeBean}.
 * <p>
 * Before the fix, the CDI resolver in the WildFly module threw when no BeanManager was found
 * via JNDI, which broke the whole EL resolver chain, so {@code dateTime()} could not be resolved.
 * Responds with {@code dateTimeExpression=ok} on success, otherwise with HTTP 500 and the problems found.
 */
@WebServlet(urlPatterns = "/datetime-expression-check")
public class DateTimeExpressionServlet extends HttpServlet {

  private static final long serialVersionUID = 1L;

  public static final String PROCESS_DEFINITION_KEY = "cdiDateTimeExpressionProcess";

  @Inject
  private RuntimeService runtimeService;
  @Inject
  private TaskService taskService;
  @Inject
  private ManagementService managementService;

  @Override
  protected void doGet(HttpServletRequest req, HttpServletResponse resp) throws IOException {
    List<String> problems = new ArrayList<>();
    Instant lowerBound = Instant.now().plus(Duration.ofDays(6));
    Instant upperBound = Instant.now().plus(Duration.ofDays(8));

    ProcessInstance processInstance = null;
    try {
      processInstance = runtimeService.startProcessInstanceByKey(PROCESS_DEFINITION_KEY);

      Task task = taskService.createTaskQuery().processInstanceId(processInstance.getId()).singleResult();
      if (task == null) {
        problems.add("no user task created");
      } else {
        checkDate("task due date", task.getDueDate(), lowerBound, upperBound, problems);
        if (!AssigneeBean.ASSIGNEE.equals(task.getAssignee())) {
          problems.add("task assignee: expected " + AssigneeBean.ASSIGNEE + " but was " + task.getAssignee());
        }
      }

      Job timer = managementService.createJobQuery().processInstanceId(processInstance.getId()).timers().singleResult();
      if (timer == null) {
        problems.add("no timer job created");
      } else {
        checkDate("timer due date", timer.getDuedate(), lowerBound, upperBound, problems);
      }
    } catch (Exception e) {
      problems.add("process execution failed: " + e);
    } finally {
      if (processInstance != null) {
        runtimeService.deleteProcessInstance(processInstance.getId(), "test cleanup");
      }
    }

    resp.setContentType("text/plain");
    if (problems.isEmpty()) {
      resp.getWriter().write("dateTimeExpression=ok");
    } else {
      resp.setStatus(HttpServletResponse.SC_INTERNAL_SERVER_ERROR);
      resp.getWriter().write(String.join(System.lineSeparator(), problems));
    }
  }

  private static void checkDate(String name, Date actual, Instant lowerBound, Instant upperBound, List<String> problems) {
    if (actual == null) {
      problems.add(name + " is null");
    } else if (actual.toInstant().isBefore(lowerBound) || actual.toInstant().isAfter(upperBound)) {
      problems.add(name + " " + actual.toInstant() + " is not about one week from now");
    }
  }
}
