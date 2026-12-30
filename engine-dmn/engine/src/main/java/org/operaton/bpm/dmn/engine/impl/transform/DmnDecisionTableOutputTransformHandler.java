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
package org.operaton.bpm.dmn.engine.impl.transform;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;

import org.operaton.bpm.dmn.engine.impl.DmnDecisionTableOutputImpl;
import org.operaton.bpm.dmn.engine.impl.spi.transform.DmnElementTransformContext;
import org.operaton.bpm.dmn.engine.impl.spi.transform.DmnElementTransformHandler;
import org.operaton.bpm.dmn.engine.impl.spi.type.DmnDataTypeTransformer;
import org.operaton.bpm.dmn.engine.impl.spi.type.DmnTypeDefinition;
import org.operaton.bpm.dmn.engine.impl.type.DefaultTypeDefinition;
import org.operaton.bpm.dmn.engine.impl.type.DmnTypeDefinitionImpl;
import org.operaton.bpm.model.dmn.instance.Output;
import org.operaton.bpm.model.dmn.instance.OutputValues;

public class DmnDecisionTableOutputTransformHandler implements DmnElementTransformHandler<Output, DmnDecisionTableOutputImpl> {

  /** A backslash together with the quote or the backslash that it escapes. */
  protected static final Pattern ESCAPE_SEQUENCE = Pattern.compile("\\\\([\"\\\\])");

  @Override
  public DmnDecisionTableOutputImpl handleElement(DmnElementTransformContext context, Output output) {
    return createFromOutput(context, output);
  }

  protected DmnDecisionTableOutputImpl createFromOutput(DmnElementTransformContext context, Output output) {
    DmnDecisionTableOutputImpl decisionTableOutput = createDmnElement(context, output);

    decisionTableOutput.setId(output.getId());
    decisionTableOutput.setName(output.getLabel());
    decisionTableOutput.setOutputName(output.getName());
    decisionTableOutput.setTypeDefinition(getTypeDefinition(context, output));
    decisionTableOutput.setOutputValues(getOutputValues(output));

    return decisionTableOutput;
  }

  @SuppressWarnings("unused")
  protected DmnDecisionTableOutputImpl createDmnElement(DmnElementTransformContext context, Output output) {
    return new DmnDecisionTableOutputImpl();
  }

  protected DmnTypeDefinition getTypeDefinition(DmnElementTransformContext context, Output output) {
    String typeRef = output.getTypeRef();
    if (typeRef != null) {
      DmnDataTypeTransformer transformer = context.getDataTypeTransformerRegistry().getTransformer(typeRef);
      return new DmnTypeDefinitionImpl(typeRef, transformer);
    }
    else {
      return new DefaultTypeDefinition();
    }
  }

  protected List<String> getOutputValues(Output output) {
    OutputValues outputValues = output.getOutputValues();
    if (outputValues == null || outputValues.getText() == null) {
      return new ArrayList<>();
    }
    return parseOutputValues(outputValues.getText().getTextContent());
  }

  /**
   * Splits the text of an output values element, for example {@code "Decline", "Refer", "Accept"}, into its
   * literals. A comma separates two literals unless it is part of a string literal or enclosed in parentheses,
   * brackets or braces, so that a value such as {@code "Refer, manual review"} stays in one piece.
   *
   * @param text the text of the output values element, may be {@code null}
   * @return the literals in the order of the text, string literals without their quotes
   */
  protected List<String> parseOutputValues(String text) {
    List<String> outputValues = new ArrayList<>();
    if (text == null) {
      return outputValues;
    }

    int literalStart = 0;
    int nestingLevel = 0;
    int index = 0;
    while (index < text.length()) {
      char character = text.charAt(index);
      if (character == '"') {
        // a comma inside of a string literal does not separate, so continue behind the string literal
        index = indexOfClosingQuote(text, index);
      } else if (character == ',' && nestingLevel == 0) {
        addOutputValue(outputValues, text.substring(literalStart, index));
        literalStart = index + 1;
      } else {
        nestingLevel = Math.max(0, nestingLevel + getNestingChange(character));
      }
      index++;
    }
    addOutputValue(outputValues, text.substring(literalStart));

    return outputValues;
  }

  /**
   * @return the index of the quote that closes the string literal starting at the given index, or the length of the
   *         text if the string literal is not closed
   */
  protected int indexOfClosingQuote(String text, int openingQuoteIndex) {
    boolean escaped = false;
    for (int index = openingQuoteIndex + 1; index < text.length(); index++) {
      char character = text.charAt(index);
      if (escaped) {
        // an escaped character never closes the string literal
        escaped = false;
      } else if (character == '\\') {
        escaped = true;
      } else if (character == '"') {
        return index;
      }
    }
    return text.length();
  }

  protected int getNestingChange(char character) {
    return switch (character) {
      case '(', '[', '{' -> 1;
      case ')', ']', '}' -> -1;
      default -> 0;
    };
  }

  protected void addOutputValue(List<String> outputValues, String literal) {
    String trimmedLiteral = literal.trim();
    if (!trimmedLiteral.isEmpty()) {
      outputValues.add(unquote(trimmedLiteral));
    }
  }

  /**
   * Removes the quotes of a string literal and resolves the escape sequences {@code \"} and {@code \\}.
   *
   * @param literal the trimmed literal
   * @return the content of the literal if it is a single string literal, otherwise the literal unchanged, which
   *         includes an expression of several string literals such as {@code "a" + "b"}
   */
  protected String unquote(String literal) {
    int lastIndex = literal.length() - 1;
    if (lastIndex < 1 || literal.charAt(0) != '"' || indexOfClosingQuote(literal, 0) != lastIndex) {
      return literal;
    }
    return ESCAPE_SEQUENCE.matcher(literal.substring(1, lastIndex)).replaceAll("$1");
  }

}
