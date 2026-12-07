"""从业务表派生 MySQL 关系图谱。全量重建在事务内完成，失败回滚，不改业务主表。"""
from sqlalchemy import func
from app.models.kg_entity import KgEntity
from app.models.kg_relation import KgRelation
from app.models.kg_sync_log import KgSyncLog
from app.models.talent_profile import TalentProfile
from app.models.talent_skill import TalentSkill
from app.models.position_model import PositionModel
from app.models.training_record import TrainingRecord
from app.models.exam_ability_score import ExamAbilityScore


class GraphSyncService:
    def __init__(self, db):
        self.db = db
        self.entities = {}
        self.relation_keys = set()

    @staticmethod
    def _biz_id(value):
        # 技能/能力维度使用名称主键；转换为稳定的正整数以兼容 BIGINT 字段。
        import hashlib
        if isinstance(value, int):
            return value
        return int(hashlib.md5(str(value).strip().lower().encode("utf-8")).hexdigest()[:15], 16)

    def entity(self, entity_type, biz_id, name, source_table, source_id, dept_id=None, props=None):
        biz_id = self._biz_id(biz_id)
        key = (entity_type, biz_id)
        if key in self.entities:
            return self.entities[key]
        row = self.db.query(KgEntity).filter(KgEntity.entity_type == entity_type,
            KgEntity.biz_id == biz_id).first()
        if row is None:
            row = KgEntity(entity_type=entity_type, biz_id=biz_id, name=str(name)[:256],
                source_table=source_table, source_id=int(source_id), tenant_id=1)
            self.db.add(row)
            self.db.flush()
        else:
            row.name, row.dept_id, row.properties = str(name)[:256], dept_id, props or {}
            row.status, row.valid_to = "active", None
        row.dept_id = dept_id
        self.entities[key] = row
        return row

    def relation(self, source, rel, target, source_id):
        key = (source.id, rel, target.id, int(source_id))
        if key in self.relation_keys:
            return
        row = self.db.query(KgRelation).filter(KgRelation.from_entity_id == source.id,
            KgRelation.relation_type == rel, KgRelation.to_entity_id == target.id,
            KgRelation.source_id == int(source_id)).first()
        if row is None:
            self.db.add(KgRelation(from_entity_id=source.id, relation_type=rel,
                to_entity_id=target.id, source_type="rule", source_id=int(source_id),
                confidence=1.0, review_status="approved"))
        else:
            row.valid_to = None
        self.relation_keys.add(key)

    def sync(self):
        # 逻辑删除派生层，保留审计；再按最新业务数据重建有效实体与关系。
        self.db.query(KgRelation).update({KgRelation.valid_to: func.now()})
        self.db.query(KgEntity).update({KgEntity.valid_to: func.now(), KgEntity.status: "stale"})
        profiles = self.db.query(TalentProfile).filter(TalentProfile.deleted_at.is_(None),
            TalentProfile.status != "merged").all()
        for p in profiles:
            kind = "employee" if p.subject_type == "employee" else "candidate"
            person = self.entity(kind, p.id, p.name, "talent_profile", p.id, p.dept_id,
                                 {"status": p.status, "highestEdu": p.highest_edu})
            for s in self.db.query(TalentSkill).filter(TalentSkill.profile_id == p.id,
                    TalentSkill.deleted_at.is_(None)).all():
                skill_name = (s.skill_name or "").strip().lower()
                if not skill_name:
                    continue
                skill = self.entity("skill", skill_name, skill_name, "talent_skill", s.id)
                self.relation(person, "HAS_SKILL", skill, s.id)
            for t in self.db.query(TrainingRecord).filter(TrainingRecord.profile_id == p.id).all():
                training = self.entity("training", t.id, t.name, "training_record", t.id, p.dept_id)
                self.relation(person, "ATTENDED_TRAINING", training, t.id)
                if t.dim_code:
                    dim = self.entity("ability", t.dim_code, t.dim_code, "training_record", t.id)
                    self.relation(training, "TRAINING_IMPROVES", dim, t.id)
            for a in self.db.query(ExamAbilityScore).filter(ExamAbilityScore.profile_id == p.id).all():
                dim = self.entity("ability", a.dim_code, a.dim_code, "exam_ability_score", a.id)
                self.relation(person, "HAS_ABILITY", dim, a.id)
        for p in self.db.query(PositionModel).filter(PositionModel.deleted_at.is_(None)).all():
            pos = self.entity("position", p.id, p.name, "position_model", p.id, p.dept_id)
            for skill_name in ((p.skill_prefs or {}).get("skills") or []):
                if not isinstance(skill_name, str) or not skill_name.strip():
                    continue
                normalized = skill_name.strip().lower()
                skill = self.entity("skill", normalized, normalized, "position_model", p.id)
                self.relation(pos, "REQUIRES_SKILL", skill, p.id)
        self.db.flush()
        entity_count = self.db.query(KgEntity).filter(KgEntity.valid_to.is_(None)).count()
        relation_count = self.db.query(KgRelation).filter(KgRelation.valid_to.is_(None)).count()
        self.db.add(KgSyncLog(mode="full", status="success", entity_count=entity_count,
                              relation_count=relation_count, message="规则全量重建完成"))
        self.db.commit()
        return {"entityCount": entity_count, "relationCount": relation_count}
