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
package org.operaton.bpm.application;

import java.util.Comparator;
import java.util.ServiceLoader;
import jakarta.el.ELResolver;

/**
 * SPI interface that allows providing a custom {@link ELResolver} implementation for the expressions the
 * process engine evaluates in the context of a process application.
 *
 * <p>Implementations of this interface are looked up through the Java SE {@link ServiceLoader} facilities.
 * If you want to provide a custom implementation in your application, place a file named
 * {@code META-INF/services/org.operaton.bpm.application.ProcessApplicationElResolver} inside your application
 * which contains the fully qualified class name of your implementation.</p>
 *
 * <p>The lookup is performed by {@link AbstractProcessApplication#initProcessApplicationElResolver()}, once
 * per process application, when the process engine first asks the process application for its resolver. The
 * resolvers of all implementations found are combined into one composite resolver, ordered by
 * {@link #getPrecedence()}. The {@code operaton-engine-spring} and {@code operaton-engine-cdi} modules
 * register an implementation that resolves Spring and CDI beans.</p>
 *
 * <p>Implementations need a public no-argument constructor. The following provides a resolver to the
 * process applications of one type only, where {@code InvoiceBeanResolver} stands for a custom
 * {@code ELResolver}:</p>
 *
 * <pre>{@code
 * public class InvoiceElResolver implements ProcessApplicationElResolver {
 *
 *   public Integer getPrecedence() {
 *     return 300;
 *   }
 *
 *   public ELResolver getElResolver(AbstractProcessApplication processApplication) {
 *     if (processApplication instanceof InvoiceApplication invoiceApplication) {
 *       return new InvoiceBeanResolver(invoiceApplication);
 *     }
 *     return null;
 *   }
 * }
 * }</pre>
 *
 * @author Daniel Meyer
 *
 */
public interface ProcessApplicationElResolver {

  // precedences for known providers
  /** Precedence of the resolver for Spring beans. */
  int SPRING_RESOLVER = 100;
  /** Precedence of the resolver for CDI beans. */
  int CDI_RESOLVER = 200;

  /**
   * Returns the precedence of the resolver provided by this implementation. In the composite resolver of the
   * process application, a resolver with a higher precedence is consulted before a resolver with a lower
   * precedence.
   *
   * @return the precedence, never {@code null}
   * @see #SPRING_RESOLVER
   * @see #CDI_RESOLVER
   */
  Integer getPrecedence();

  /**
   * Returns the resolver for the given process application. Invoked once per process application.
   *
   * @param processApplication the process application the resolver is created for
   * @return the resolver, or {@code null} if this implementation provides no resolver for the given process
   *         application, in which case it is skipped
   */
  ELResolver getElResolver(AbstractProcessApplication processApplication);

  /**
   * Comparator used for sorting providers by descending precedence.
   *
   * @see ProcessApplicationElResolver#getPrecedence()
   */
  class ProcessApplicationElResolverSorter implements Comparator<ProcessApplicationElResolver> {

    @Override
    public int compare(ProcessApplicationElResolver o1, ProcessApplicationElResolver o2) {
      return -1 * o1.getPrecedence().compareTo(o2.getPrecedence());
    }

  }

}
