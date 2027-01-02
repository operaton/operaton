--
-- Copyright 2026 the Operaton contributors.
-- Licensed under the Apache License, Version 2.0 (the "License");
-- you may not use this file except in compliance with the License.
-- You may obtain a copy of the License at:
--
--     https://www.apache.org/licenses/LICENSE-2.0
--
-- Unless required by applicable law or agreed to in writing, software
-- distributed under the License is distributed on an "AS IS" BASIS,
-- WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
-- See the License for the specific language governing permissions and
-- limitations under the License.
--

insert into ACT_GE_SCHEMA_LOG
values ('1500', CURRENT_TIMESTAMP, '7.26.0');

-- https://github.com/operaton/operaton/issues/4404
-- MySQL 9.x cannot delete a root cause incident, which references itself in both CAUSE_INCIDENT_ID_
-- and ROOT_CAUSE_INCIDENT_ID_. Remove the second self-referencing foreign key; the index
-- ACT_IDX_INC_ROOTCAUSEINCID on ROOT_CAUSE_INCIDENT_ID_ remains.
alter table ACT_RU_INCIDENT
    drop foreign key ACT_FK_INC_RCAUSE;
