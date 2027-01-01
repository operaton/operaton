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
package org.operaton.bpm.engine.impl.db.entitymanager.operation;

import java.util.Set;

import org.jspecify.annotations.NonNull;
import org.jspecify.annotations.NullUnmarked;
import org.jspecify.annotations.Nullable;

import org.operaton.bpm.engine.impl.db.DbEntity;
import org.operaton.bpm.engine.impl.util.ClassNameUtil;

/**
 * An operation on a single DbEntity
 *
 * @author Daniel Meyer
 *
 */
public @NullUnmarked class DbEntityOperation extends DbOperation {

  /**
   * The entity the operation is performed on.
   */
  protected DbEntity entity;

  protected @Nullable Set<String> flushRelevantEntityReferences;

  protected @Nullable DbOperation dependentOperation;

  @Override
  public void recycle() {
    entity = null;
    super.recycle();
  }

  public DbEntity getEntity() {
    return entity;
  }

  public void setEntity(@NonNull DbEntity dbEntity) {
    this.entityType = dbEntity.getClass();
    this.entity = dbEntity;
  }

  public void setFlushRelevantEntityReferences(@Nullable Set<String> flushRelevantEntityReferences) {
    this.flushRelevantEntityReferences = flushRelevantEntityReferences;
  }

  public @Nullable Set<String> getFlushRelevantEntityReferences() {
    return flushRelevantEntityReferences;
  }

  @Override
  public String toString() {
    return "%s %s[%s]".formatted(operationType, ClassNameUtil.getClassNameWithoutPackage(entity), entity.getId());
  }

  public void setDependency(DbOperation owner) {
    dependentOperation = owner;
  }

  public @Nullable DbOperation getDependentOperation() {
    return dependentOperation;
  }

  @Override
  public int hashCode() {
    final int prime = 31;
    int result = 1;
    result = prime * result + (entity == null ? 0 : entity.hashCode());
    return prime * result + (operationType == null ? 0 : operationType.hashCode());
  }

  @Override
  public boolean equals(@Nullable Object obj) {
    if (this == obj) {
      return true;
    }
    if (obj == null) {
      return false;
    }
    if (getClass() != obj.getClass()) {
      return false;
    }
    DbEntityOperation other = (DbEntityOperation) obj;
    if (entity == null) {
      if (other.entity != null) {
        return false;
      }
    } else if (!entity.equals(other.entity)) {
      return false;
    }
    return operationType == other.operationType;
  }

}
