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
package org.operaton.bpm.engine.repository;

/**
 * Classification of the binary data that the engine stores, by the part of the engine the data belongs to.
 *
 * <p>The engine stores binary data such as deployment resources, serialized variable values and exception
 * stack traces as byte arrays and records the {@link #getValue() value} of a resource type with each of them.
 * The built-in types are the constants of {@link ResourceTypes}.</p>
 */
public interface ResourceType {
  /** Returns the name of this resource type. */
  String getName();

  /** Returns the unique numeric value of this resource type, which is the value stored with a byte array. */
  Integer getValue();
}
