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
package org.operaton.bpm.application.impl;

import java.util.HashMap;
import java.util.Map;

import org.operaton.bpm.application.AbstractProcessApplication;
import org.operaton.bpm.application.ProcessApplicationInfo;
import org.operaton.bpm.application.ProcessApplicationReference;

/**
 * Common base of the process applications for servlet containers. Extend
 * {@link JakartaServletProcessApplication} instead of this class: it listens to the lifecycle of the servlet
 * context and deploys and undeploys the process application together with the web application.
 *
 * <p>A subclass has to set {@link #servletContextName}, {@link #servletContextPath} and
 * {@link #processApplicationClassloader} from the servlet context before {@link #deploy()} is called. The
 * name of the process application defaults to the servlet context name, or to the context path without the
 * leading slash if the servlet context has no name. The context path is published as the property
 * {@link ProcessApplicationInfo#PROP_SERVLET_CONTEXT_PATH}.</p>
 */
public class AbstractServletProcessApplication extends AbstractProcessApplication {

  protected String servletContextName;
  protected String servletContextPath;

  protected ProcessApplicationReferenceImpl reference;

  protected ClassLoader processApplicationClassloader;


  @Override
  protected String autodetectProcessApplicationName() {
    String name = servletContextName != null && !servletContextName.isEmpty() ? servletContextName : servletContextPath;
    if(name.startsWith("/")) {
      name = name.substring(1);
    }
    return name;
  }

  @Override
  public ProcessApplicationReference getReference() {
     if(reference == null) {
       reference = new ProcessApplicationReferenceImpl(this);
     }
     return reference;
  }

  @Override
  public ClassLoader getProcessApplicationClassloader() {
    return processApplicationClassloader;
  }

  @Override
  public Map<String, String> getProperties() {
    Map<String, String> properties = new HashMap<>();

    // set the servlet context path as property
    properties.put(ProcessApplicationInfo.PROP_SERVLET_CONTEXT_PATH, servletContextPath);

    return properties;
  }

}
