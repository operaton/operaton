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

import java.util.Collections;
import java.util.Map;

import org.operaton.bpm.engine.IdentityService;

/**
 * Describes a rule of a {@link PasswordPolicy}. All rules attached to a
 * {@link PasswordPolicy} must be matched by passwords for engine-managed users
 * to be policy compliant.
 *
 * <p>A rule is evaluated as part of the policy that returns it from {@link PasswordPolicy#getRules()}. See
 * {@link PasswordPolicy} for the registration, for the situations in which rules are evaluated and for the
 * thread safety requirements. The engine only calls
 * {@link #execute(String, User)}, whose default implementation delegates to {@link #execute(String)}.</p>
 *
 * <p>The following rule rejects passwords that contain a space:</p>
 *
 * <pre>{@code
 * public class NoSpaceRule implements PasswordPolicyRule {
 *
 *   public String getPlaceholder() {
 *     return "PASSWORD_POLICY_NO_SPACE";
 *   }
 *
 *   public boolean execute(String candidatePassword) {
 *     return !candidatePassword.contains(" ");
 *   }
 * }
 * }</pre>
 *
 * @author Miklas Boskamp
 */
public interface PasswordPolicyRule {

  /**
   * Placeholder string that can be used to display a description of this rule.
   * The actual description text must be managed on the calling side.
   *
   * <p>The engine does not interpret the value. The REST API returns it together with the
   * {@link #getParameters() parameters} so that a client can look up a text for it. The built-in rules use
   * keys such as {@code PASSWORD_POLICY_LENGTH}.</p>
   *
   * @return the placeholder for the description text.
   */
  String getPlaceholder();

  /**
   * Additional parameter that can be used to display a meaningful description.
   *
   * <p>For example, the built-in length rule returns its minimum length under the key
   * {@code minLength}.</p>
   *
   * @return a map of parameters, empty by default
   */
  default Map<String, String> getParameters() {
    return Collections.emptyMap();
  }

  /**
   * Checks the given password against this rule.
   *
   * <p><strong>Heads-up:</strong> The return value is not respected when
   * {@link PasswordPolicyRule#execute(String, User)} is implemented.</p>
   *
   * @param candidatePassword
   *          which is checked against a password policy
   * @return {@code true} if the given password matches this rule.
   *         {@code false} if the given password is not compliant with this
   *         rule.
   */
  boolean execute(String candidatePassword);

  /**
   * Checks the given password and the user against this rule.
   *
   * @param candidatePassword
   *          which is checked against a password policy
   * @param user
   *          to be taken into account when checking the candidate password. Can be {@code null}
   *          when the password is checked without a user, as
   *          {@link IdentityService#checkPasswordAgainstPolicy(String)} does.
   * @return {@code true} if the given password matches this rule.
   *         {@code false} if the given password is not compliant with this
   *         rule.
   */
  default boolean execute(String candidatePassword, User user) {
    return execute(candidatePassword);
  }

}
