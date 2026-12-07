"""图谱查询：在实体 ACL 内检索，并返回实体来源和关系路径。"""
from sqlalchemy import or_, String
from app.models.kg_entity import KgEntity
from app.models.kg_relation import KgRelation


class GraphQueryService:
    def __init__(self, db):
        self.db = db

    def _scope(self, query, ctx):
        query = query.filter(KgEntity.valid_to.is_(None), KgEntity.status == "active")
        if ctx.scope_type != "all":
            if not ctx.dept_id:
                return query.filter(KgEntity.id < 0)
            query = query.filter(or_(KgEntity.dept_id == ctx.dept_id,
                                     KgEntity.dept_id.is_(None)))
        return query

    def search(self, ctx, keyword: str, entity_type: str | None = None, limit: int = 20):
        q = self._scope(self.db.query(KgEntity), ctx)
        if entity_type:
            q = q.filter(KgEntity.entity_type == entity_type)
        keyword = (keyword or "").strip().lower()
        if keyword:
            like = f"%{keyword}%"
            q = q.filter(or_(KgEntity.name.like(like), KgEntity.aliases.cast(String).like(like)))
        rows = q.limit(min(max(limit, 1), 50)).all()
        results = []
        for entity in rows:
            relations = self.db.query(KgRelation).filter(KgRelation.valid_to.is_(None),
                or_(KgRelation.from_entity_id == entity.id, KgRelation.to_entity_id == entity.id)).limit(50).all()
            neighbor_ids = {r.from_entity_id for r in relations} | {r.to_entity_id for r in relations}
            neighbors = {e.id: e for e in self._scope(self.db.query(KgEntity), ctx)
                         .filter(KgEntity.id.in_(neighbor_ids)).all()} if neighbor_ids else {}
            paths = []
            for rel in relations:
                source = neighbors.get(rel.from_entity_id)
                target = neighbors.get(rel.to_entity_id)
                if source and target:
                    paths.append({"from": source.name, "relation": rel.relation_type,
                                  "to": target.name, "sourceTable": source.source_table,
                                  "sourceId": source.source_id})
            results.append({"id": entity.id, "type": entity.entity_type, "name": entity.name,
                            "sourceTable": entity.source_table, "sourceId": entity.source_id,
                            "paths": paths})
        return {"keyword": keyword, "total": len(results), "items": results}
