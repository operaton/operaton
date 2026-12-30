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
package org.operaton.bpm.engine.impl.digest;

/**
 * Strategy that creates the salt for the password of an engine-managed user.
 *
 * <p>The built-in, database-backed user management calls it each time a user with a new password is saved. It
 * stores the salt with the user and appends it to the plain text password before the password is hashed by
 * the {@link PasswordEncryptor}. When a password is verified, the stored salt is appended in the same way. An
 * identity provider that reads users from another system does not use it.</p>
 *
 * <p>Set an implementation with
 * {@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setSaltGenerator saltGenerator}. The
 * default is {@link Default16ByteSaltGenerator}. This is a supported extension point even though it lives in an
 * {@code impl} package.</p>
 *
 * <p>One instance serves all threads of an engine, so an implementation must be thread-safe. The call happens
 * inside the command that saves the user, and an exception fails that command. To create random salts of
 * another length, extend {@link Base64EncodedSaltGenerator}, which draws the bytes from a
 * {@link java.security.SecureRandom} and encodes them with Base64:</p>
 *
 * <pre>{@code
 * public class Default32ByteSaltGenerator extends Base64EncodedSaltGenerator {
 *
 *   protected Integer getSaltLengthInByte() {
 *     return 32;
 *   }
 * }
 *
 * processEngineConfiguration.setSaltGenerator(new Default32ByteSaltGenerator());
 * }</pre>
 */
public interface SaltGenerator {

  /**
   * Creates the salt for one password.
   *
   * @return the salt, which should differ from call to call. {@code null} is treated as an empty salt
   */
  String generateSalt();
}
