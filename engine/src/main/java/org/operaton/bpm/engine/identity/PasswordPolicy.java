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
package org.operaton.bpm.engine.identity;

import java.util.List;

/**
 * Contains a list of rules that must be matched by passwords for engine-managed users.
 *
 * <p>Each rule is a {@link PasswordPolicyRule}. A password is compliant if it matches all of them.</p>
 *
 * <h2>Registration</h2>
 *
 * <p>Set a policy with
 * {@link org.operaton.bpm.engine.ProcessEngineConfiguration#setPasswordPolicy(PasswordPolicy) passwordPolicy}
 * and switch it on with
 * {@link org.operaton.bpm.engine.ProcessEngineConfiguration#setEnablePasswordPolicy(boolean)
 * enablePasswordPolicy}. A policy that is set but not enabled is ignored. If the password policy is enabled
 * and none is set, the engine uses
 * {@link org.operaton.bpm.engine.impl.identity.DefaultPasswordPolicyImpl}.</p>
 *
 * <pre>{@code
 * public class LengthPasswordPolicy implements PasswordPolicy {
 *
 *   public List<PasswordPolicyRule> getRules() {
 *     return List.of(new PasswordPolicyLengthRuleImpl(16));
 *   }
 * }
 *
 * processEngineConfiguration
 *   .setPasswordPolicy(new LengthPasswordPolicy())
 *   .setEnablePasswordPolicy(true);
 * }</pre>
 *
 * <h2>When it is invoked</h2>
 *
 * <p>The engine evaluates all rules of the policy in two situations:</p>
 *
 * <ul>
 *   <li>When the password policy is enabled and
 *   {@link org.operaton.bpm.engine.IdentityService#saveUser(User)} saves a user of the built-in user
 *   management with a new password. If a rule is violated, the user is not saved and the call fails with a
 *   {@link org.operaton.bpm.engine.ProcessEngineException}.</li>
 *   <li>When a caller asks for it with one of the {@code checkPasswordAgainstPolicy} methods of the
 *   {@link org.operaton.bpm.engine.IdentityService}. These report the violated and the fulfilled rules in a
 *   {@link PasswordPolicyResult}. The methods without a policy argument use the configured policy and fail
 *   if the password policy is not enabled.</li>
 * </ul>
 *
 * <h2>Implementor's contract</h2>
 *
 * <p>The engine keeps one policy instance and asks it for its rules on every check, from any thread. The
 * policy and its rules must therefore be thread-safe. An exception thrown by the policy or by a rule is not
 * caught and fails the call that triggered the check.</p>
 *
 * @author Miklas Boskamp
 */
public interface PasswordPolicy {

  /**
   * A list of rules that must be matched by user passwords.
   *
   * @return the rules, all of which are evaluated on every check, in the order of this list
   */
  List<PasswordPolicyRule> getRules();
}
