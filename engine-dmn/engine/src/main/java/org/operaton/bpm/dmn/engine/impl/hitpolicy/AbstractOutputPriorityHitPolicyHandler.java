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
package org.operaton.bpm.dmn.engine.impl.hitpolicy;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;

import org.operaton.bpm.dmn.engine.DmnDecisionLogic;
import org.operaton.bpm.dmn.engine.delegate.DmnDecisionTableEvaluationEvent;
import org.operaton.bpm.dmn.engine.delegate.DmnEvaluatedDecisionRule;
import org.operaton.bpm.dmn.engine.delegate.DmnEvaluatedOutput;
import org.operaton.bpm.dmn.engine.impl.DmnDecisionTableImpl;
import org.operaton.bpm.dmn.engine.impl.DmnDecisionTableOutputImpl;
import org.operaton.bpm.dmn.engine.impl.spi.hitpolicy.DmnHitPolicyHandler;
import org.operaton.bpm.engine.variable.value.TypedValue;

/**
 * Base class of the hit policies that rank the matching rules by the priority of their output entries, which are
 * {@code PRIORITY} and {@code OUTPUT ORDER}.
 *
 * <p>The priority of an output entry is the position of its value in the output values of the output: the earlier
 * the value is listed, the higher the priority. A decision table with several outputs is ranked by its outputs from
 * left to right. Outputs without output values do not take part in the ranking, although their entries remain part
 * of the result.</p>
 *
 * <p>An output entry whose value is not among the output values, or that has no value at all, ranks below all listed
 * values. Rules of the same priority keep their rule order.</p>
 *
 * <p>A number is compared by its numeric value, so that {@code 1} and {@code 1.0} have the same priority. Every other
 * value is compared by its string representation.</p>
 */
public abstract class AbstractOutputPriorityHitPolicyHandler implements DmnHitPolicyHandler {

  /**
   * Ranks the matching rules of the evaluation by output priority.
   *
   * @param evaluationEvent the evaluation event of the decision table
   * @return a new list of the matching rules, the rule of the highest output priority first
   */
  protected List<DmnEvaluatedDecisionRule> sortByOutputPriority(DmnDecisionTableEvaluationEvent evaluationEvent) {
    List<DmnEvaluatedDecisionRule> matchingRules = evaluationEvent.getMatchingRules();
    List<DmnDecisionTableOutputImpl> prioritizedOutputs = getPrioritizedOutputs(evaluationEvent);

    Map<DmnEvaluatedDecisionRule, int[]> priorities = new IdentityHashMap<>();
    for (DmnEvaluatedDecisionRule matchingRule : matchingRules) {
      priorities.put(matchingRule, getPriorities(matchingRule, prioritizedOutputs));
    }

    List<DmnEvaluatedDecisionRule> sortedRules = new ArrayList<>(matchingRules);
    // the sort is stable, so rules of the same priority keep their rule order
    sortedRules.sort((rule1, rule2) -> Arrays.compare(priorities.get(rule1), priorities.get(rule2)));
    return sortedRules;
  }

  /**
   * @return the outputs of the evaluated decision table that define output values, in the order of the table
   */
  protected List<DmnDecisionTableOutputImpl> getPrioritizedOutputs(DmnDecisionTableEvaluationEvent evaluationEvent) {
    List<DmnDecisionTableOutputImpl> prioritizedOutputs = new ArrayList<>();

    DmnDecisionLogic decisionLogic = evaluationEvent.getDecisionTable().getDecisionLogic();
    if (decisionLogic instanceof DmnDecisionTableImpl decisionTable) {
      for (DmnDecisionTableOutputImpl output : decisionTable.getOutputs()) {
        if (!output.getOutputValues().isEmpty()) {
          prioritizedOutputs.add(output);
        }
      }
    }

    return prioritizedOutputs;
  }

  /**
   * @return the priority of the output entry of the rule for each of the given outputs, see
   *         {@link #getPriority(List, TypedValue)}
   */
  protected int[] getPriorities(DmnEvaluatedDecisionRule rule, List<DmnDecisionTableOutputImpl> prioritizedOutputs) {
    Map<String, DmnEvaluatedOutput> outputEntries = rule.getOutputEntries();

    int[] priorities = new int[prioritizedOutputs.size()];
    for (int i = 0; i < priorities.length; i++) {
      DmnDecisionTableOutputImpl output = prioritizedOutputs.get(i);
      // a blank output entry is not part of the evaluated rule
      DmnEvaluatedOutput outputEntry = outputEntries.get(output.getOutputName());
      priorities[i] = getPriority(output.getOutputValues(), outputEntry != null ? outputEntry.getValue() : null);
    }
    return priorities;
  }

  /**
   * @return the index of the first output value that the given value equals, which is the lower the higher the
   *         priority is, or the number of output values if the value equals none of them
   */
  protected int getPriority(List<String> outputValues, TypedValue value) {
    Object unpackedValue = value != null ? value.getValue() : null;
    if (unpackedValue != null) {
      for (int priority = 0; priority < outputValues.size(); priority++) {
        if (isEqual(outputValues.get(priority), unpackedValue)) {
          return priority;
        }
      }
    }
    return outputValues.size();
  }

  protected boolean isEqual(String outputValue, Object value) {
    if (value instanceof Number) {
      BigDecimal expectedNumber = toBigDecimal(outputValue);
      BigDecimal actualNumber = toBigDecimal(value.toString());
      if (expectedNumber != null && actualNumber != null) {
        return expectedNumber.compareTo(actualNumber) == 0;
      }
    }
    return outputValue.equals(value.toString());
  }

  protected BigDecimal toBigDecimal(String value) {
    try {
      return new BigDecimal(value.trim());
    } catch (NumberFormatException e) {
      return null;
    }
  }

}
