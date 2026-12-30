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
package org.operaton.bpm.dmn.engine.impl.transform;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;

import static org.assertj.core.api.Assertions.assertThat;

class DmnDecisionTableOutputTransformHandlerTest {

  DmnDecisionTableOutputTransformHandler handler = new DmnDecisionTableOutputTransformHandler();

  @Test
  void shouldParseStringLiteralsWithoutQuotes() {
    assertThat(handler.parseOutputValues("\"Decline\",\"Refer\",\"Accept\""))
      .containsExactly("Decline", "Refer", "Accept");
  }

  @Test
  void shouldIgnoreWhitespaceAroundLiterals() {
    assertThat(handler.parseOutputValues("  \"Decline\" ,\n  \"Refer\",\t\"Accept\"\n"))
      .containsExactly("Decline", "Refer", "Accept");
  }

  @Test
  void shouldKeepWhitespaceInsideOfStringLiteral() {
    assertThat(handler.parseOutputValues("\" manual review \", \"\""))
      .containsExactly(" manual review ", "");
  }

  @Test
  void shouldNotSplitStringLiteralAtComma() {
    assertThat(handler.parseOutputValues("\"Refer, manual review\", \"Accept\""))
      .containsExactly("Refer, manual review", "Accept");
  }

  @Test
  void shouldResolveEscapedQuoteAndBackslashOfStringLiteral() {
    // the text of the output values is: "a \"quoted\", value", "C:\\temp", "tab\tstop"
    assertThat(handler.parseOutputValues("\"a \\\"quoted\\\", value\", \"C:\\\\temp\", \"tab\\tstop\""))
      .containsExactly("a \"quoted\", value", "C:\\temp", "tab\\tstop");
  }

  @Test
  void shouldCloseStringLiteralBehindEscapedBackslash() {
    // the text of the output values is: "a\\\"b", "c\\", "d"
    assertThat(handler.parseOutputValues("\"a\\\\\\\"b\", \"c\\\\\", \"d\""))
      .containsExactly("a\\\"b", "c\\", "d");
  }

  @Test
  void shouldKeepOtherLiteralsAsWritten() {
    assertThat(handler.parseOutputValues("1, 2.5, -3, true, low"))
      .containsExactly("1", "2.5", "-3", "true", "low");
  }

  @Test
  void shouldNotSplitNestedExpressionAtComma() {
    String dateAndTime = "date and time(date(\"2026-01-01\"), time(\"10:00:00\"))";

    assertThat(handler.parseOutputValues(dateAndTime + ", [1, 2], {a: 1, b: 2}, 3"))
      .containsExactly(dateAndTime, "[1, 2]", "{a: 1, b: 2}", "3");
  }

  @Test
  void shouldSplitBehindUnbalancedClosingBracket() {
    assertThat(handler.parseOutputValues("1), 2, (3, 4"))
      .containsExactly("1)", "2", "(3, 4");
  }

  @Test
  void shouldKeepExpressionOfStringLiteralsAsWritten() {
    assertThat(handler.parseOutputValues("\"a\" + \"b\", \"c\""))
      .containsExactly("\"a\" + \"b\"", "c");
  }

  @Test
  void shouldKeepUnterminatedStringLiteralAsWritten() {
    assertThat(handler.parseOutputValues("\"Accept\", \"Refer, manual review"))
      .containsExactly("Accept", "\"Refer, manual review");
    // the last quote is escaped: "Accept", "Refer\"
    assertThat(handler.parseOutputValues("\"Accept\", \"Refer\\\""))
      .containsExactly("Accept", "\"Refer\\\"");
  }

  @ParameterizedTest
  @NullAndEmptySource
  @ValueSource(strings = {" ", ",", " , ,\n "})
  void shouldParseNoOutputValues(String text) {
    assertThat(handler.parseOutputValues(text)).isEmpty();
  }

}
