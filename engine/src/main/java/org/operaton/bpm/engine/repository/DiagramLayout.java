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
import java.io.Serializable;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Map.Entry;

import org.jspecify.annotations.Nullable;


/**
 * Stores a two-dimensional graph layout: the positions and dimensions of the elements of a diagram.
 *
 * <p>A layout is returned by {@link org.operaton.bpm.engine.RepositoryService#getProcessDiagramLayout(String)}
 * for a process definition that is deployed with a BPMN 2.0 model and a diagram image. The engine reads the
 * bounds of the shapes from the diagram interchange information (BPMN DI) of the model and converts them to
 * pixel coordinates of the image, so that they can be used to highlight elements in the image. For the
 * conversion it maps the area covered by all shapes and edge waypoints of the model to the area of the image
 * that is not white.</p>
 *
 * <p>Such a layout contains:</p>
 * <ul>
 * <li>one {@link DiagramNode} for every {@code BPMNShape} that has bounds, with the id of the BPMN element the
 * shape belongs to (its {@code bpmnElement} attribute)</li>
 * <li>one {@code DiagramNode} with the id {@code "BPMNDiagram"} that holds the bounds of the whole diagram
 * within the image</li>
 * </ul>
 *
 * <p>It contains no {@link DiagramEdge}s: sequence flows and other edges of the model are not part of it.</p>
 *
 * @author Falko Menge
 */
public class DiagramLayout implements Serializable {

  @Serial private static final long serialVersionUID = 1L;

  private Map<String, DiagramElement> elements;

  public DiagramLayout(Map<String, DiagramElement> elements) {
    this.setElements(elements);
  }

  /**
   * Returns the node with the given id.
   *
   * @param id the id of a diagram element, for a process diagram the id of a BPMN element
   * @return the node, or {@code null} if this layout has no element with the given id or the element is an edge
   */
  public @Nullable DiagramNode getNode(String id) {
    DiagramElement element = getElements().get(id);
    if (element instanceof DiagramNode diagramNode) {
      return diagramNode;
    } else {
      return null;
    }
  }

  /**
   * Returns the edge with the given id.
   *
   * @param id the id of a diagram element
   * @return the edge, or {@code null} if this layout has no element with the given id or the element is a node
   */
  public @Nullable DiagramEdge getEdge(String id) {
    DiagramElement element = getElements().get(id);
    if (element instanceof DiagramEdge diagramEdge) {
      return diagramEdge;
    } else {
      return null;
    }
  }

  /** Returns all elements of this layout by their {@link DiagramElement#getId() id}. */
  public Map<String, DiagramElement> getElements() {
    return elements;
  }

  public void setElements(Map<String, DiagramElement> elements) {
    this.elements = elements;
  }

  /** Returns the nodes of this layout as a new list, in no defined order. */
  public List<DiagramNode> getNodes() {
    List<DiagramNode> nodes = new ArrayList<>();
    for (Entry<String, DiagramElement> entry : getElements().entrySet()) {
      DiagramElement element = entry.getValue();
      if (element instanceof DiagramNode diagramNode) {
        nodes.add(diagramNode);
      }
    }
    return nodes;
  }

}
