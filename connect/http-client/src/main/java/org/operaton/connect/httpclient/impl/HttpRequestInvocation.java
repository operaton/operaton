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

import java.util.List;

import org.apache.hc.client5.http.classic.HttpClient;
import org.apache.hc.core5.http.ContentType;
import org.apache.hc.core5.http.HttpEntity;
import org.apache.hc.core5.http.io.entity.ByteArrayEntity;
import org.apache.hc.core5.http.io.entity.EntityUtils;
import org.apache.hc.core5.http.message.BasicClassicHttpRequest;

import org.operaton.connect.impl.AbstractRequestInvocation;
import org.operaton.connect.spi.ConnectorRequest;
import org.operaton.connect.spi.ConnectorRequestInterceptor;

public class HttpRequestInvocation extends AbstractRequestInvocation<BasicClassicHttpRequest> {

  protected HttpClient client;

  public HttpRequestInvocation(BasicClassicHttpRequest target,
                               ConnectorRequest<?> request,
                               List<ConnectorRequestInterceptor> interceptorChain,
                               HttpClient client) {
    super(target, request, interceptorChain);
    this.client = client;
  }

  @Override
  public Object invokeTarget() throws Exception {
    return client.execute(target, response -> {
      // Buffer the response entity so it remains readable after the connection is closed.
      // HttpClient 5 closes the underlying stream once this handler returns.
      HttpEntity entity = response.getEntity();
      if (entity != null) {
        response.setEntity(new ByteArrayEntity(
            EntityUtils.toByteArray(entity, Integer.MAX_VALUE),
            ContentType.parseLenient(entity.getContentType())));
      }
      return response;
    });
  }

}
