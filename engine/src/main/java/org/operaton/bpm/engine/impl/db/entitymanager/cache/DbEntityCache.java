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
package org.operaton.bpm.engine.impl.db.entitymanager.cache;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.jspecify.annotations.NullMarked;
import org.operaton.bpm.engine.ProcessEngineException;

import org.jspecify.annotations.Nullable;
import org.operaton.bpm.engine.impl.ProcessEngineLogger;
import org.operaton.bpm.engine.impl.db.DbEntity;
import org.operaton.bpm.engine.impl.db.EnginePersistenceLogger;

import static org.operaton.bpm.engine.impl.db.entitymanager.cache.DbEntityState.DELETED_MERGED;
import static org.operaton.bpm.engine.impl.db.entitymanager.cache.DbEntityState.DELETED_PERSISTENT;
import static org.operaton.bpm.engine.impl.db.entitymanager.cache.DbEntityState.DELETED_TRANSIENT;
import static org.operaton.bpm.engine.impl.db.entitymanager.cache.DbEntityState.MERGED;
import static org.operaton.bpm.engine.impl.db.entitymanager.cache.DbEntityState.PERSISTENT;
import static org.operaton.bpm.engine.impl.db.entitymanager.cache.DbEntityState.TRANSIENT;


/**
 * A simple first level cache for {@link DbEntity Entities}.
 *
 * @author Daniel Meyer
 *
 */
public @NullMarked class DbEntityCache {

  protected static final EnginePersistenceLogger LOG = ProcessEngineLogger.PERSISTENCE_LOGGER;

  /**
   * The cache itself: maps entity types (classes) to maps indexed by id (primary key).
   *
   * <p>
   * The motivation for indexing by type (class) is
   * </p>
   *
   * <p>
   * a) multiple entities of different types could have the same value as primary key. In the
   *    process engine, TaskEntity and HistoricTaskEntity have the same id value.
   * </p>
   *
   * <p>
   * b) performance (?)
   * </p>
   */
  protected Map<Class<?>, Map<String, CachedDbEntity>> cachedEntites = new HashMap<>();

  protected DbEntityCacheKeyMapping cacheKeyMapping;

  public DbEntityCache() {
    this.cacheKeyMapping = DbEntityCacheKeyMapping.emptyMapping();
  }

  public DbEntityCache(DbEntityCacheKeyMapping cacheKeyMapping) {
    this.cacheKeyMapping = cacheKeyMapping;
  }

  /**
   * get an object from the cache
   *
   * @param type the type of the object
   * @param id the id of the object
   * @return the object or 'null' if the object is not in the cache
   * @throws ProcessEngineException if an object for the given id can be found but is of the wrong type.
   */
  @SuppressWarnings("unchecked")
  public <T extends DbEntity> @Nullable T get(Class<T> type, @Nullable String id) {
    Class<?> cacheKey = cacheKeyMapping.getEntityCacheKey(type);
    CachedDbEntity cachedDbEntity = getCachedEntity(cacheKey, id);
    if(cachedDbEntity != null) {
      DbEntity dbEntity = cachedDbEntity.getEntity();
      if (!type.isAssignableFrom(dbEntity.getClass())) {
        throw LOG.entityCacheLookupException(type, id, dbEntity.getClass(), null);
      }
      try {
        return (T) dbEntity;
      } catch(ClassCastException e) {
        throw LOG.entityCacheLookupException(type, id, dbEntity.getClass(), e);
      }
    } else {
      return null;
    }
  }

  @SuppressWarnings("unchecked")
  public <T extends DbEntity> List<T> getEntitiesByType(Class<T> type) {
    Class<?> cacheKey = cacheKeyMapping.getEntityCacheKey(type);
    Map<String, CachedDbEntity> entities = cachedEntites.get(cacheKey);
    List<T> result = new ArrayList<>();
    if(entities == null) {
      return Collections.emptyList();
    } else {
      for (CachedDbEntity cachedEntity : entities.values()) {
        if (type != cacheKey) {
          // if the cacheKey of this type differs from the actual type,
          // not all cached entities with the key should be returned.
          // Then we only add those entities whose type matches the argument type.
          if (type.isAssignableFrom(cachedEntity.getClass())) {
            result.add((T) cachedEntity.getEntity());
          }
        } else {
          result.add((T) cachedEntity.getEntity());
        }

      }
      return result;
    }
  }

  /**
   * Looks up an entity in the cache.
   *
   * @param type the type of the object
   * @param id the id of the CachedEntity to lookup
   * @return the cached entity or {@code null} if the entity does not exist.
   */
  public @Nullable CachedDbEntity getCachedEntity(Class<?> type, @Nullable String id) {
    Class<?> cacheKey = cacheKeyMapping.getEntityCacheKey(type);
    Map<String, CachedDbEntity> entitiesByType = cachedEntites.get(cacheKey);
    if(entitiesByType != null) {
      return entitiesByType.get(id);
    } else {
      return null;
    }
  }

  /**
   * Looks up an entity in the cache.
   * @param dbEntity the entity for which the CachedEntity should be looked up
   * @return the cached entity or {@code null} if the entity does not exist.
   */
  public @Nullable CachedDbEntity getCachedEntity(DbEntity dbEntity) {
    return getCachedEntity(dbEntity.getClass(), dbEntity.getId());
  }

  /**
   * Put a new, {@link DbEntityState#TRANSIENT} object into the cache.
   *
   * @param e the object to put into the cache
   */
  public void putTransient(DbEntity e) {
    CachedDbEntity cachedDbEntity = new CachedDbEntity();
    cachedDbEntity.setEntity(e);
    cachedDbEntity.setEntityState(TRANSIENT);
    putInternal(cachedDbEntity);
  }

  /**
   * Put a {@link DbEntityState#PERSISTENT} object into the cache.
   *
   * @param e the object to put into the cache
   */
  public void putPersistent(DbEntity e) {
    CachedDbEntity cachedDbEntity = new CachedDbEntity();
    cachedDbEntity.setEntity(e);
    cachedDbEntity.setEntityState(PERSISTENT);
    cachedDbEntity.determineEntityReferences();
    cachedDbEntity.makeCopy();

    putInternal(cachedDbEntity);
  }

  /**
   * Put a {@link DbEntityState#MERGED} object into the cache.
   *
   * @param e the object to put into the cache
   */
  public void putMerged(DbEntity e) {
    CachedDbEntity cachedDbEntity = new CachedDbEntity();
    cachedDbEntity.setEntity(e);
    cachedDbEntity.setEntityState(MERGED);
    cachedDbEntity.determineEntityReferences();
    // no copy required

    putInternal(cachedDbEntity);
  }

  protected void putInternal(CachedDbEntity entityToAdd) {
    Class<? extends DbEntity> type = entityToAdd.getEntity().getClass();
    Class<?> cacheKey = cacheKeyMapping.getEntityCacheKey(type);
    Map<String, CachedDbEntity> map = cachedEntites.computeIfAbsent(cacheKey, k -> new HashMap<>());

    // check whether this object is already present in the cache
    CachedDbEntity existingCachedEntity = map.get(entityToAdd.getEntity().getId());
    if (existingCachedEntity == null) {
      // no such entity exists -> put it into the cache
      map.put(entityToAdd.getEntity().getId(), entityToAdd);
    } else {
      // the same entity is already cached
      handleDuplicateEntityPut(entityToAdd, existingCachedEntity, map);
    }
  }

  private void handleDuplicateEntityPut(CachedDbEntity entityToAdd, CachedDbEntity existingCachedEntity, Map<String, CachedDbEntity> map) {
    switch (entityToAdd.getEntityState()) {
      case TRANSIENT:
        handleTransientEntityPut(entityToAdd, existingCachedEntity);
        break;
      case PERSISTENT:
        handlePersistentEntityPut(entityToAdd, existingCachedEntity, map);
        break;
      case MERGED:
        handleMergedEntityPut(entityToAdd, existingCachedEntity, map);
        break;
      default:
        // deletes are always added
        map.put(entityToAdd.getEntity().getId(), entityToAdd);
        break;
    }
  }

  private void handleTransientEntityPut(CachedDbEntity entityToAdd, CachedDbEntity existingCachedEntity) {
    // cannot put TRANSIENT entity if entity with same id already exists in cache.
    if (existingCachedEntity.getEntityState() == TRANSIENT) {
      throw LOG.entityCacheDuplicateEntryException("TRANSIENT", entityToAdd.getEntity().getId(),
          entityToAdd.getEntity().getClass(), existingCachedEntity.getEntityState());
    } else {
      throw LOG.alreadyMarkedEntityInEntityCacheException(entityToAdd.getEntity().getId(),
          entityToAdd.getEntity().getClass(), existingCachedEntity.getEntityState());
    }
  }

  private void handlePersistentEntityPut(CachedDbEntity entityToAdd, CachedDbEntity existingCachedEntity, Map<String, CachedDbEntity> map) {
    if (existingCachedEntity.getEntityState() == PERSISTENT) {
      // use new entity state, replacing the existing one.
      map.put(entityToAdd.getEntity().getId(), entityToAdd);
      return;
    }
    if (existingCachedEntity.getEntityState() == DELETED_PERSISTENT
        || existingCachedEntity.getEntityState() == DELETED_MERGED) {
      // ignore put -> this is already marked to be deleted
      return;
    }

    // otherwise fail:
    throw LOG.entityCacheDuplicateEntryException("PERSISTENT", entityToAdd.getEntity().getId(),
        entityToAdd.getEntity().getClass(), existingCachedEntity.getEntityState());
  }

  private void handleMergedEntityPut(CachedDbEntity entityToAdd, CachedDbEntity existingCachedEntity, Map<String, CachedDbEntity> map) {
    if (existingCachedEntity.getEntityState() == PERSISTENT
        || existingCachedEntity.getEntityState() == MERGED) {
      // use new entity state, replacing the existing one.
      map.put(entityToAdd.getEntity().getId(), entityToAdd);
      return;
    }
    if (existingCachedEntity.getEntityState() == DELETED_PERSISTENT
        || existingCachedEntity.getEntityState() == DELETED_MERGED) {
      // ignore put -> this is already marked to be deleted
      return;
    }

    // otherwise fail:
    throw LOG.entityCacheDuplicateEntryException("MERGED", entityToAdd.getEntity().getId(),
        entityToAdd.getEntity().getClass(), existingCachedEntity.getEntityState());
  }

  /**
   * Remove an entity from the cache
   * @param e the entity to remove
   * @return true if the entity was present in the cache and removed, false otherwise
   */
  public boolean remove(DbEntity e) {
    Class<?> cacheKey = cacheKeyMapping.getEntityCacheKey(e.getClass());
    Map<String, CachedDbEntity> typeMap = cachedEntites.get(cacheKey);
    if(typeMap != null) {
      return typeMap.remove(e.getId()) != null;
    } else {
      return false;
    }
  }

  /**
   * @param cachedDbEntity the cached entity to remove
   */
  public void remove(CachedDbEntity cachedDbEntity) {
    remove(cachedDbEntity.getEntity());
  }

  /**
   * Allows checking whether the provided entity is present in the cache
   *
   * @param dbEntity the entity to check
   * @return true if the the provided entity is present in the cache
   */
  public boolean contains(DbEntity dbEntity) {
    return getCachedEntity(dbEntity) != null;
  }

  /**
   * Allows checking whether the provided entity is present in the cache
   * and is {@link DbEntityState#PERSISTENT}.
   *
   * @param dbEntity the entity to check
   * @return true if the provided entity is present in the cache and is
   * {@link DbEntityState#PERSISTENT}.
   */
  public boolean isPersistent(DbEntity dbEntity) {
    CachedDbEntity cachedDbEntity = getCachedEntity(dbEntity);
    if(cachedDbEntity == null) {
      return false;
    } else {
      return cachedDbEntity.getEntityState() == PERSISTENT;
    }
  }

  /**
   * Allows checking whether the provided entity is present in the cache
   * and is marked to be deleted.
   *
   * @param dbEntity the entity to check
   * @return true if the provided entity is present in the cache and is
   * marked to be deleted
   */
  public boolean isDeleted(DbEntity dbEntity) {
    CachedDbEntity cachedDbEntity = getCachedEntity(dbEntity);
    if(cachedDbEntity == null) {
      return false;
    } else {
      return cachedDbEntity.getEntityState() == DELETED_MERGED
          || cachedDbEntity.getEntityState() == DELETED_PERSISTENT
          || cachedDbEntity.getEntityState() == DELETED_TRANSIENT;
    }
  }

  /**
   * Allows checking whether the provided entity is present in the cache
   * and is {@link DbEntityState#TRANSIENT}.
   *
   * @param dbEntity the entity to check
   * @return true if the provided entity is present in the cache and is
   * {@link DbEntityState#TRANSIENT}.
   */
  public boolean isTransient(DbEntity dbEntity) {
    CachedDbEntity cachedDbEntity = getCachedEntity(dbEntity);
    if(cachedDbEntity == null) {
      return false;
    } else {
      return cachedDbEntity.getEntityState() == TRANSIENT;
    }
  }

  public List<CachedDbEntity> getCachedEntities() {
    List<CachedDbEntity> result = new ArrayList<>();
    for (Map<String, CachedDbEntity> typeCache : cachedEntites.values()) {
      result.addAll(typeCache.values());
    }
    return result;
  }

  /**
   * Sets an object to a deleted state. It will not be removed from the cache but
   * transition to one of the DELETED states, depending on it's current state.
   *
   * @param dbEntity the object to mark deleted.
   */
  public void setDeleted(DbEntity dbEntity) {
    CachedDbEntity cachedEntity = getCachedEntity(dbEntity);
    if(cachedEntity != null) {
      if(cachedEntity.getEntityState() == TRANSIENT) {
        cachedEntity.setEntityState(DELETED_TRANSIENT);

      } else if(cachedEntity.getEntityState() == PERSISTENT){
        cachedEntity.setEntityState(DELETED_PERSISTENT);

      } else if(cachedEntity.getEntityState() == MERGED){
        cachedEntity.setEntityState(DELETED_MERGED);
      }
    } else {
      // put a deleted merged into the cache
      CachedDbEntity cachedDbEntity = new CachedDbEntity();
      cachedDbEntity.setEntity(dbEntity);
      cachedDbEntity.setEntityState(DELETED_MERGED);
      putInternal(cachedDbEntity);

    }
  }

  public void undoDelete(DbEntity dbEntity) {
    CachedDbEntity cachedEntity = getCachedEntity(dbEntity);
    if (cachedEntity == null) {
      return;
    }
    if (cachedEntity.getEntityState() == DbEntityState.DELETED_TRANSIENT) {
      cachedEntity.setEntityState(DbEntityState.TRANSIENT);
    }
    else {
      cachedEntity.setEntityState(DbEntityState.MERGED);
    }
  }

}
