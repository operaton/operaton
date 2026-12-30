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
 * Strategy that hashes the passwords of engine-managed users and verifies a password against a stored hash.
 *
 * <p>This interface provides the API to customize the encryption of passwords. It is used by
 * the built-in, database-backed user management only. An identity provider that reads users from another
 * system, such as the LDAP plugin, does not call it. This is a supported extension point even though it lives
 * in an {@code impl} package.</p>
 *
 * <h2>When it is invoked</h2>
 *
 * <p>The engine calls {@link #encrypt(String)} when a user with a new password is saved, and
 * {@link #check(String, String)} when a password is verified through
 * {@link org.operaton.bpm.engine.IdentityService#checkPassword(String, String)}. Both calls happen inside a
 * command. The password handed to an encryptor is already salted: the engine appends the salt of the user,
 * created by the {@link SaltGenerator}, to the plain text.</p>
 *
 * <p>The engine stores the result of {@code encrypt} with the prefix {@code {name}}, where the name is
 * the {@link #hashAlgorithmName()} of the encryptor. For example, a password hashed by the default
 * {@link Sha512HashDigest} starts with {@code {SHA-512}}. On verification the prefix selects the
 * encryptor whose {@code check} method is called.</p>
 *
 * <h2>Registration</h2>
 *
 * <ul>
 *   <li>{@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setPasswordEncryptor
 *   passwordEncryptor} is the encryptor for new passwords. The default is {@code Sha512HashDigest}.</li>
 *   <li>{@link org.operaton.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl#setCustomPasswordChecker
 *   customPasswordChecker} is a list of additional encryptors that only verify passwords. Use it to keep
 *   passwords valid that were hashed with an algorithm that is no longer the default one.
 *   {@link ShaHashDigest} and {@code Sha512HashDigest} are always available for verification.</li>
 * </ul>
 *
 * <p>Both properties are read once, when the engine is built and creates its {@link PasswordManager}. Startup
 * fails with a {@link PasswordEncryptionException} if a custom password checker uses an algorithm name that is
 * already taken by a built-in encryptor or by another custom password checker.</p>
 *
 * <h2>Implementor's contract</h2>
 *
 * <ul>
 *   <li>One instance serves all threads of an engine. It must be thread-safe.</li>
 *   <li>Exceptions are not caught. They fail the command that saves the user or checks the password.</li>
 *   <li>For an algorithm supported by {@link java.security.MessageDigest}, extend
 *   {@link Base64EncodedHashDigest} and return the algorithm name. It hashes the password and encodes the
 *   hash with Base64.</li>
 * </ul>
 *
 * <pre>{@code
 * public class Sha256HashDigest extends Base64EncodedHashDigest implements PasswordEncryptor {
 *
 *   public String hashAlgorithmName() {
 *     return "SHA-256";
 *   }
 * }
 *
 * processEngineConfiguration.setPasswordEncryptor(new Sha256HashDigest());
 * }</pre>
 *
 * @author Daniel Meyer
 * @author nico.rehwaldt
 */
public interface PasswordEncryptor {

  /**
   * Encrypts the given password.
   *
   * @param password the plain text password with the salt of the user appended
   * @return the encrypted password hash as a string, without the algorithm prefix, which the engine adds
   */
  String encrypt(String password);

  /**
   * Returns true if the given plain text equals to the encrypted password.
   *
   * @param password the plain text password with the salt of the user appended
   * @param encrypted the stored hash, without the algorithm prefix
   */
  boolean check(String password, String encrypted);

  /**
   * In order to distinguish which algorithm was used to hash the
   * password, it needs a unique id. In particular, this is needed
   * for {@link #check}.
   *
   * <p>The name becomes part of every stored password and selects the encryptor on verification. It must
   * not contain a closing curly brace, which ends the prefix.</p>
   *
   * @return the name of the algorithm
   */
  String hashAlgorithmName();
}
