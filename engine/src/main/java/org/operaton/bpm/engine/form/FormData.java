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
package org.operaton.bpm.engine.form;

import java.util.List;

import org.jspecify.annotations.NullMarked;
import org.jspecify.annotations.Nullable;


/** Contains all metadata for displaying a form and serves as
 * base interface for {@link StartFormData} and {@link TaskFormData}
 *
 * @author Tom Baeyens
 * @author Michael Siebers
 * @author Daniel Meyer
 *
 */
public @NullMarked interface FormData {

  /** User-defined reference to a form. In the Operaton Tasklist application,
   * it is assumed that the form key specifies a resource in the deployment
   * which is the template for the form.  But users are free to
   * use this property differently.
   *
   * <p>
   * A form can be referenced either through a form key or through a {@link OperatonFormRef}.
   * </p>
   *
   */
  @Nullable String getFormKey();

  /**
   * User-defined reference to a form. A {@link OperatonFormRef} can specify any
   * Operaton Form deployed to the engine with any deployment. It is also possible
   * to specify a specific version of a deployed form.
   *
   * <p>
   * A form can be referenced either through a form key or through a {@link OperatonFormRef}.
   * </p>
   *
   */
  @Nullable OperatonFormRef getOperatonFormRef();

  /** The deployment id of the process definition to which this form is related
   *  */
  String getDeploymentId();

  /**
   * Properties containing the dynamic information that needs to be displayed in the form.
   * 
   * @deprecated since 1.0, form properties are deprecated. Use {@link #getFormFields()} instead,
   *             which provides a more flexible and type-safe form field API.
   */
  @Deprecated(since = "1.0")
  List<FormProperty> getFormProperties();

  /** returns the form fields which make up this form. */
  List<FormField> getFormFields();

}
