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

import java.io.Serial;
import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;


/**
 * Stores waypoints of a diagram edge.
 *
 * @author Falko Menge
 */
public @NullMarked class DiagramEdge extends DiagramElement {

  @Serial private static final long serialVersionUID = 1L;

  private @Nullable List<DiagramEdgeWaypoint> waypoints;

  public DiagramEdge() {
  }

  public DiagramEdge(@Nullable String id, @Nullable List<DiagramEdgeWaypoint> waypoints) {
    super(id);
    this.waypoints = waypoints;
  }

  @Override
  public boolean isNode() {
    return false;
  }

  @Override
  public boolean isEdge() {
    return true;
  }

  public @Nullable List<DiagramEdgeWaypoint> getWaypoints() {
    return waypoints;
  }

  public void setWaypoints(@Nullable List<DiagramEdgeWaypoint> waypoints) {
    this.waypoints = waypoints;
  }

}
