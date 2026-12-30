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

import java.util.Collections;

import org.operaton.bpm.dmn.engine.delegate.DmnDecisionTableEvaluationEvent;
import org.operaton.bpm.dmn.engine.delegate.DmnEvaluatedDecisionRule;
import org.operaton.bpm.dmn.engine.impl.delegate.DmnDecisionTableEvaluationEventImpl;
import org.operaton.bpm.model.dmn.HitPolicy;

/**
 * Hit policy {@code PRIORITY}: several rules may match, the result is the matching rule of the highest output
 * priority. If several matching rules share the highest priority, the first of them in rule order is the result.
 *
 * @see AbstractOutputPriorityHitPolicyHandler
 */
public class PriorityHitPolicyHandler extends AbstractOutputPriorityHitPolicyHandler {

  protected static final HitPolicyEntry HIT_POLICY = new HitPolicyEntry(HitPolicy.PRIORITY, null);

  @Override
  public HitPolicyEntry getHitPolicyEntry() {
    return HIT_POLICY;
  }

  @Override
  public DmnDecisionTableEvaluationEvent apply(DmnDecisionTableEvaluationEvent decisionTableEvaluationEvent) {
    if (!decisionTableEvaluationEvent.getMatchingRules().isEmpty()) {
      DmnEvaluatedDecisionRule highestPriorityRule = sortByOutputPriority(decisionTableEvaluationEvent).get(0);
      ((DmnDecisionTableEvaluationEventImpl) decisionTableEvaluationEvent)
        .setMatchingRules(Collections.singletonList(highestPriorityRule));
    }
    return decisionTableEvaluationEvent;
  }

  @Override
  public String toString() {
    return "PriorityHitPolicyHandler{}";
  }

}
