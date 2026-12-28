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
package org.operaton.connect.httpclient.impl;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Collection;
import java.util.function.BiConsumer;

import org.apache.hc.client5.http.config.RequestConfig.Builder;
import org.apache.hc.core5.http.HttpHost;
import org.apache.hc.core5.util.Timeout;

public enum RequestConfigOption {

  AUTHENTICATION_ENABLED("authentication-enabled",
      (builder, value) -> builder.setAuthenticationEnabled((boolean) value)),
  CIRCULAR_REDIRECTS_ALLOWED("circular-redirects-allowed",
      (builder, value) -> builder.setCircularRedirectsAllowed((boolean) value)),
  CONNECTION_TIMEOUT("connection-timeout",
      (builder, value) -> setConnectTimeout(builder, toTimeout(value))),
  CONNECTION_KEEP_ALIVE("connection-keep-alive",
      (builder, value) -> builder.setConnectionKeepAlive(toTimeout(value))),
  CONNECTION_REQUEST_TIMEOUT("connection-request-timeout",
      (builder, value) -> builder.setConnectionRequestTimeout(toTimeout(value))),
  CONTENT_COMPRESSION_ENABLED("content-compression-enabled",
      (builder, value) -> builder.setContentCompressionEnabled((boolean) value)),
  COOKIE_SPEC("cookie-spec",
      (builder, value) -> builder.setCookieSpec((String) value)),
  EXPECT_CONTINUE_ENABLED("expect-continue-enabled",
      (builder, value) -> builder.setExpectContinueEnabled((boolean) value)),
  HARD_CANCELLATION_ENABLED("hard-cancellation-enabled",
      (builder, value) -> builder.setHardCancellationEnabled((boolean) value)),
  MAX_REDIRECTS("max-redirects",
      (builder, value) -> builder.setMaxRedirects((int) value)),
  PROXY("proxy",
      (builder, value) -> builder.setProxy(toHttpHost(value))),
  PROXY_PREFERRED_AUTH_SCHEMES("proxy-preferred-auth-scheme",
      (builder, value) -> builder.setProxyPreferredAuthSchemes((Collection<String>) value)),
  REDIRECTS_ENABLED("redirects-enabled",
      (builder, value) -> builder.setRedirectsEnabled((boolean) value)),
  RESPONSE_TIMEOUT("response-timeout",
      (builder, value) -> builder.setResponseTimeout(toTimeout(value))),
  TARGET_PREFERRED_AUTH_SCHEMES("target-preferred-auth-schemes",
      (builder, value) -> builder.setTargetPreferredAuthSchemes((Collection<String>) value));

  private final String name;
  private final BiConsumer<Builder, Object> consumer;

  RequestConfigOption(String name, BiConsumer<Builder, Object> consumer) {
    this.name = name;
    this.consumer = consumer;
  }

  public String getName() {
    return name;
  }

  public void apply(Builder configBuilder, Object value) {
    this.consumer.accept(configBuilder, value);
  }

  /**
   * {@link Builder#setConnectTimeout(Timeout)} is deprecated in favor of
   * {@link org.apache.hc.client5.http.config.ConnectionConfig.Builder#setConnectTimeout(Timeout)}, which only
   * applies at the connection-manager level. Apache HttpClient 5 itself still honors a per-request connect
   * timeout set on {@link org.apache.hc.client5.http.config.RequestConfig} as an override of the connection
   * manager default (see {@code InternalExecRuntime#connectEndpoint}), so the deprecated setter is kept here,
   * suppressed, to preserve the existing per-request "connection-timeout" configuration option.
   */
  @SuppressWarnings("deprecation")
  private static Builder setConnectTimeout(Builder builder, Timeout timeout) {
    return builder.setConnectTimeout(timeout);
  }

  private static Timeout toTimeout(Object value) {
      if (value instanceof Timeout timeout) {
          return timeout;
      } else if (value instanceof Integer millis) {
          // Backward compatibility: convert integer milliseconds to Timeout
          if (millis > 0) {
              return Timeout.ofMilliseconds(millis);
          } else {
              return Timeout.DISABLED;
          }
      } else if (value instanceof String str) {
        return toTimeout(Integer.parseInt(str));
      } else {
          throw new IllegalArgumentException("Expected Timeout or Integer, got " + value.getClass().getSimpleName());
      }
  }

  private static HttpHost toHttpHost(Object value) {
      if (value instanceof HttpHost host) {
          return host;
      } else if (value instanceof String str) {
        try {
          return HttpHost.create(str);
        } catch (URISyntaxException e) {
          throw new IllegalArgumentException(str, e);
        }
      } else if (value instanceof URI uri) {
        return HttpHost.create(uri);
      } else {
          throw new IllegalArgumentException("Expected HttpHost or String, got " + value.getClass().getSimpleName());
      }
  }

}
