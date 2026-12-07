"""
数据模型包 - 集中导入，保证 relationship 字符串能解析
新增模型务必在此登记，否则 mapper 会报 "expression ... could not be located"
"""
# ---- M1 权限与账号 ----
from app.models.sys_dept import SysDept
from app.models.sys_user import SysUser
from app.models.sys_role import SysRole
from app.models.sys_user_role import SysUserRole
from app.models.auth_application import AuthApplication
from app.models.sys_permission import SysPermission
from app.models.sys_role_perm import SysRolePerm
from app.models.sys_data_scope import SysDataScope
from app.models.sys_file import SysFile
from app.models.sys_operation_log import SysOperationLog
from app.models.candidate_invite import CandidateInvite
from app.models.sms_message import SmsMessage
from app.models.sys_export_task import SysExportTask

# ---- M2 人才档案与画像 ----
from app.models.talent_profile import TalentProfile
from app.models.talent_work_exp import TalentWorkExp
from app.models.talent_edu import TalentEdu
from app.models.talent_skill import TalentSkill
from app.models.talent_tag_category import TalentTagCategory
from app.models.talent_tag import TalentTag
from app.models.talent_tag_rel import TalentTagRel
from app.models.talent_file import TalentFile
from app.models.talent_parse_task import TalentParseTask
from app.models.talent_duplicate_log import TalentDuplicateLog
from app.models.talent_change_log import TalentChangeLog

# ---- M4 数据决策问数 ----
from app.models.bi_metric import BiMetric
from app.models.bi_query_log import BiQueryLog
from app.models.bi_report_template import BiReportTemplate
from app.models.bi_report import BiReport

# ---- M5 测评 ----
from app.models.exam_question import ExamQuestion
from app.models.exam_question_option import ExamQuestionOption
from app.models.exam_paper import ExamPaper
from app.models.exam_task import ExamTask
from app.models.exam_answer import ExamAnswer
from app.models.exam_review import ExamReview
from app.models.exam_ability_score import ExamAbilityScore
from app.models.exam_rating import ExamRating

# ---- M6 岗位匹配与培训 ----
from app.models.position_model import PositionModel
from app.models.position_requirement import PositionRequirement
from app.models.match_result import MatchResult
from app.models.gap_record import GapRecord
from app.models.training_record import TrainingRecord

# ---- M8 智能工作台 ----
from app.models.todo_item import TodoItem
from app.models.notification import Notification
from app.models.notification_setting import NotificationSetting
# M8 跨模块只读依赖（M3/M7 未开发，先建模型供待办派生与全局搜索）
from app.models.kb_document import KbDocument
from app.models.kb_doc_version import KbDocVersion
from app.models.kb_chunk import KbChunk
from app.models.kb_qa_log import KbQALog
from app.models.kb_miss_question import KbMissQuestion
from app.models.orch_task import OrchTask
from app.models.orch_node import OrchNode

# ---- 受控 Agent / 长期记忆 / MySQL 关系图谱 ----
from app.models.agent_run import AgentRun
from app.models.agent_step import AgentStep
from app.models.agent_memory import AgentMemory
from app.models.agent_memory_source import AgentMemorySource
from app.models.kg_entity import KgEntity
from app.models.kg_relation import KgRelation
from app.models.kg_sync_log import KgSyncLog

__all__ = [
    # M1
    "SysDept", "SysUser", "SysRole", "SysUserRole", "SysPermission",
    "SysRolePerm", "SysDataScope", "SysFile", "SysOperationLog",
    "CandidateInvite", "SmsMessage", "SysExportTask",
    # M2
    "TalentProfile", "TalentWorkExp", "TalentEdu", "TalentSkill",
    "TalentTagCategory", "TalentTag", "TalentTagRel", "TalentFile",
    "TalentParseTask", "TalentDuplicateLog", "TalentChangeLog",
    # M4
    "BiMetric", "BiQueryLog", "BiReportTemplate", "BiReport",
    # M5
    "ExamQuestion", "ExamQuestionOption", "ExamPaper", "ExamTask",
    "ExamAnswer", "ExamReview", "ExamAbilityScore", "ExamRating",
    # M6
    "PositionModel", "PositionRequirement", "MatchResult", "GapRecord", "TrainingRecord",
    # M8
    "TodoItem", "Notification", "NotificationSetting",
    "KbDocument", "KbDocVersion", "KbChunk", "KbQALog",
    "KbMissQuestion", "OrchTask", "OrchNode",
    "AgentRun", "AgentStep", "AgentMemory", "AgentMemorySource",
    "KgEntity", "KgRelation", "KgSyncLog",
]
