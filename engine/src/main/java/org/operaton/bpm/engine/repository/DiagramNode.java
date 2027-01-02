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

/**
 * Stores position and dimensions of a diagram node.
 *
 * <p>In the {@link DiagramLayout} of a process diagram, a node is the bounding box of a BPMN shape in the
 * diagram image: {@link #getX() x} and {@link #getY() y} are the pixel coordinates of its upper left corner,
 * counted from the upper left corner of the image, and width and height are given in pixels. All four values
 * are rounded to whole pixels.</p>
 *
 * @author Falko Menge
 */
public class DiagramNode extends DiagramElement {

  @Serial private static final long serialVersionUID = 1L;

  private Double x;
  private Double y;
  private Double width;
  private Double height;

  public DiagramNode() {
    super();
  }

  public DiagramNode(String id) {
    super(id);
  }

  public DiagramNode(String id, Double x, Double y, Double width, Double height) {
    super(id);
    this.x = x;
    this.y = y;
    this.width = width;
    this.height = height;
  }

  public Double getX() {
    return x;
  }

  public void setX(Double x) {
    this.x = x;
  }

  public Double getY() {
    return y;
  }

  public void setY(Double y) {
    this.y = y;
  }

  public Double getWidth() {
    return width;
  }

  public void setWidth(Double width) {
    this.width = width;
  }

  public Double getHeight() {
    return height;
  }

  public void setHeight(Double height) {
    this.height = height;
  }

  @Override
  public String toString() {
    return "%s, x=%s, y=%s, width=%s, height=%s".formatted(super.toString(), getX(), getY(), getWidth(), getHeight());
  }

  @Override
  public boolean isNode() {
    return true;
  }

  @Override
  public boolean isEdge() {
    return false;
  }

}
