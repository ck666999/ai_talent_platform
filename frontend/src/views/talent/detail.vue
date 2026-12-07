<template>
  <div class="page">
    <div class="back">
      <el-button link @click="router.back()">
        <el-icon><ArrowLeft /></el-icon>返回
      </el-button>
    </div>

    <div v-if="loading" class="card card-body">
      <div class="skeleton" style="height: 28px; width: 200px"></div>
      <div class="skeleton" style="height: 14px; width: 320px; margin-top: 12px"></div>
    </div>

    <div v-else-if="!p" class="card">
      <div class="empty-block">
        <el-icon :size="26"><WarningFilled /></el-icon>
        <div>档案不存在，或你没有查看权限</div>
        <div class="t-xs">无权限的档案按「不存在」返回，避免泄露存在性</div>
      </div>
    </div>

    <template v-else>
      <!-- 头部 -->
      <div class="card head-card">
        <div class="head-left">
          <div class="avatar">{{ p.name?.slice(0, 1) }}</div>
          <div>
            <div class="name-line">
              <span class="name">{{ p.name }}</span>
              <el-tag size="small" effect="light" :type="statusType(p.status)">
                {{ STATUS[p.status] || p.status }}
              </el-tag>
              <el-tag size="small" effect="plain" type="info">
                {{ p.subjectType === 'employee' ? '员工' : '候选人' }}
              </el-tag>
              <el-button
                v-if="canWrite"
                size="small"
                plain
                @click="openEditDialog"
              >
                编辑档案
              </el-button>
              <el-button
                v-if="canInvite"
                size="small"
                type="primary"
                plain
                @click="openInviteDialog"
              >
                发送 H5 邀请
              </el-button>
              <el-button
                v-if="canConvertToEmployee"
                size="small"
                type="warning"
                plain
                :loading="converting"
                @click="onConvertToEmployee"
              >
                转员工
              </el-button>
            </div>
            <div class="sub t-sm t-tertiary">
              {{ p.work?.latestCompany || '—' }} · {{ p.work?.latestPosition || '—' }}
              <template v-if="p.work?.workYears"> · {{ p.work.workYears }} 年经验</template>
            </div>
          </div>
        </div>
        <div class="head-right">
          <div class="metric">
            <div class="metric-label">完整度</div>
            <div class="metric-value num">{{ pct(p.completeness) }}</div>
          </div>
          <div class="metric">
            <div class="metric-label">解析置信</div>
            <div class="metric-value num">{{ pct(p.parseConfidence) }}</div>
          </div>
          <div class="metric">
            <div class="metric-label">数据时效</div>
            <div class="metric-value num">{{ p.dataAsOf?.slice(0, 10) || '—' }}</div>
          </div>
        </div>
      </div>

      <!-- 档案确认：列出所有低置信字段，可就地改正并逐项确认 / 全部确认 -->
      <div v-if="confRows.length" class="card confirm-card">
        <div class="card-head confirm-head">
          <div class="confirm-head-left">
            <span class="card-title">档案确认</span>
            <span class="t-xs t-tertiary">
              共 {{ confRows.length }} 个字段置信度低于 {{ CONF_THRESHOLD }}，按可信度从低到高排列
            </span>
          </div>
          <el-tag size="small" effect="light" :type="statusType(p.status)">
            {{ STATUS[p.status] || p.status }}
          </el-tag>
        </div>
        <div class="card-body">
          <el-alert
            v-if="p.status === 'pending_confirm'"
            type="warning"
            :closable="false"
            show-icon
            title="档案当前为「待确认」。确认任一字段后，系统会按 L2 关键字段完整度重算状态：齐全转「正常」，缺失转「待补全」。"
            class="confirm-alert"
          />
          <div class="conf-table">
            <div class="conf-tr conf-th">
              <span>字段</span><span>置信度</span><span>当前值（可改正）</span><span>操作</span>
            </div>
            <div v-for="f in confRows" :key="f.key" class="conf-tr">
              <span class="conf-name">
                {{ f.label }}
                <span class="t-xs t-tertiary conf-key">{{ f.key }}</span>
              </span>
              <span class="conf-score">
                <span class="conf-bar"><i :style="{ width: Math.round(f.conf * 100) + '%' }" /></span>
                <b class="num" :class="{ 'conf-low': f.conf < 0.7 }">{{ (f.conf * 100).toFixed(0) }}%</b>
              </span>
              <span class="conf-value">
                <el-input
                  v-model="f.draft"
                  size="small"
                  :disabled="!canWrite || !f.editable"
                  :placeholder="f.editable ? '可在此改正后确认' : '仅确认，不回写'"
                />
                <span v-if="!f.editable" class="t-xs t-tertiary conf-hint">
                  {{ f.displayOnly ? '脱敏/只读字段，不会回写' : '无写权限时仅可查看' }}
                </span>
              </span>
              <span class="conf-action">
                <el-button
                  v-if="canWrite"
                  size="small"
                  type="primary"
                  plain
                  :loading="confirmingKey === f.key"
                  :disabled="!!confirmingKey || confirmingAll || acceptingHigh"
                  @click="confirmOne(f)"
                >确认</el-button>
                <span v-else class="t-xs t-tertiary">无写权限</span>
              </span>
            </div>
          </div>
          <div class="confirm-footer">
            <span class="t-xs t-tertiary">
              「确认」把字段标记为已核对；改动过的行会同时保存新值。留空提交不会清空原值。
            </span>
            <div class="confirm-btns">
              <el-button
                v-if="canWrite"
                size="small"
                :loading="acceptingHigh"
                :disabled="!!confirmingKey || confirmingAll"
                @click="acceptHighConfidence"
              >仅接受 ≥0.9</el-button>
              <el-button
                v-if="canWrite"
                size="small"
                type="primary"
                :loading="confirmingAll"
                :disabled="!!confirmingKey || acceptingHigh"
                @click="confirmAll"
              >全部确认</el-button>
            </div>
          </div>
        </div>
      </div>

      <div class="cols">
        <div class="col">
          <!-- 基本信息 -->
          <div class="card">
            <div class="card-head"><span class="card-title">基本信息</span></div>
            <div class="card-body">
              <dl class="kv">
                <div><dt>性别</dt><dd>{{ p.basic?.gender || '—' }}</dd></div>
                <div><dt>出生年月</dt><dd>{{ p.basic?.birthMonth || '—' }}</dd></div>
                <div>
                  <dt>手机</dt>
                  <dd>
                    <span v-if="p.basic?.phone">{{ p.basic.phone }}</span>
                    <span v-else-if="p.basic?.phoneMasked" class="t-tertiary">
                      {{ p.basic.phoneMasked }} <span class="t-xs">（脱敏）</span>
                    </span>
                    <span v-else class="t-tertiary">无权限查看</span>
                  </dd>
                </div>
                <div>
                  <dt>邮箱</dt>
                  <dd>
                    <span v-if="p.basic?.email">{{ p.basic.email }}</span>
                    <span v-else-if="p.basic?.emailMasked" class="t-tertiary">{{ p.basic.emailMasked }}</span>
                    <span v-else class="t-tertiary">无权限查看</span>
                  </dd>
                </div>
                <div v-if="p.basic?.idCard"><dt>身份证</dt><dd>{{ p.basic.idCard }}</dd></div>
                <div><dt>城市</dt><dd>{{ p.basic?.city || '—' }}</dd></div>
                <div>
                  <dt>住址</dt>
                  <dd>
                    {{ p.address?.city || '—' }} {{ p.address?.district || '' }}
                    <span v-if="p.address?.detail"> · {{ p.address.detail }}</span>
                  </dd>
                </div>
              </dl>
            </div>
          </div>

          <!-- 教育 -->
          <div class="card">
            <div class="card-head"><span class="card-title">教育背景</span></div>
            <div class="card-body">
              <div class="edu-top">
                <span class="t-bold">{{ p.education?.highestEdu || '—' }}</span>
                <span class="t-sm t-secondary">{{ p.education?.major || '' }}</span>
                <span class="t-xs t-tertiary">{{ p.education?.gradMonth || '' }}</span>
              </div>
              <ul class="timeline">
                <li v-for="(e, i) in p.education?.schools || []" :key="i">
                  <div class="tl-title">{{ e.school }}</div>
                  <div class="t-xs t-tertiary">
                    {{ e.major }} · {{ e.degree }} · {{ e.startMonth }} ~ {{ e.endMonth }}
                  </div>
                </li>
              </ul>
              <div v-if="!(p.education?.schools || []).length" class="t-sm t-tertiary">无教育经历记录</div>
            </div>
          </div>

          <!-- 工作经历 -->
          <div class="card">
            <div class="card-head"><span class="card-title">工作经历</span></div>
            <div class="card-body">
              <ul class="timeline">
                <li v-for="(w, i) in p.work?.experiences || []" :key="i">
                  <div class="tl-title">
                    {{ w.company }}
                    <el-tag v-if="w.isCurrent" size="small" type="success" effect="light">在职</el-tag>
                  </div>
                  <div class="t-xs t-tertiary">
                    {{ w.position }} · {{ w.startMonth }} ~ {{ w.isCurrent ? '至今' : w.endMonth }}
                  </div>
                  <div v-if="w.description" class="tl-desc t-sm t-secondary">{{ w.description }}</div>
                </li>
              </ul>
              <div v-if="!(p.work?.experiences || []).length" class="t-sm t-tertiary">无工作经历记录</div>
            </div>
          </div>
        </div>

        <div class="col narrow">
          <!-- 期望 -->
          <div class="card">
            <div class="card-head"><span class="card-title">求职期望</span></div>
            <div class="card-body">
              <dl class="kv">
                <div><dt>期望岗位</dt><dd>{{ p.expectation?.position || '—' }}</dd></div>
                <div><dt>期望城市</dt><dd>{{ p.expectation?.city || '—' }}</dd></div>
                <div>
                  <dt>期望薪资</dt>
                  <dd>
                    <span v-if="p.expectation?.salaryMin">
                      {{ p.expectation.salaryMin }} ~ {{ p.expectation.salaryMax }}
                    </span>
                    <span v-else class="t-tertiary">无权限查看</span>
                  </dd>
                </div>
                <div v-if="p.expectation?.currentSalary">
                  <dt>当前薪资</dt>
                  <dd>{{ p.expectation.currentSalary }}</dd>
                </div>
                <div><dt>到岗时间</dt><dd>{{ p.expectation?.availableDate || '—' }}</dd></div>
              </dl>
            </div>
          </div>

          <!-- 标签 -->
          <div class="card">
            <div class="card-head"><span class="card-title">标签</span></div>
            <div class="card-body">
              <div v-if="(p.tags || []).length" class="tags">
                <el-tag v-for="(t, i) in p.tags" :key="i" size="small" effect="light">
                  {{ tagName(t) }}
                </el-tag>
              </div>
              <div v-else class="t-sm t-tertiary">暂无标签</div>
            </div>
          </div>

          <!-- 字段置信度 -->
          <div class="card">
            <div class="card-head"><span class="card-title">字段置信度</span></div>
            <div class="card-body">
              <div v-for="(v, k) in p.fieldConfidence || {}" :key="k" class="conf-row">
                <span class="conf-key t-xs">{{ k }}</span>
                <div class="conf-track">
                  <div
                    class="conf-fill"
                    :class="{ low: Number(v) < CONF_THRESHOLD }"
                    :style="{ width: Math.min(100, Number(v) * 100) + '%' }"
                  />
                </div>
                <span class="conf-val t-xs num">{{ (v * 100).toFixed(0) }}</span>
              </div>
              <div v-if="!Object.keys(p.fieldConfidence || {}).length" class="t-sm t-tertiary">
                暂无字段级置信度
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 档案问答：只答档案内事实，带引用 -->
      <div class="card qa-card">
        <div class="card-head">
          <span class="card-title">档案问答</span>
          <span class="t-xs t-tertiary">仅回答本档案内已记录的事实，不支持跨档案比较与评价性判断</span>
        </div>
        <div class="card-body">
          <div class="qa-input">
            <el-input
              v-model="qaQuestion"
              placeholder="例如：他有什么项目经验 / 现居哪个城市"
              maxlength="200"
              :disabled="qaLoading"
              @keyup.enter="askQa"
            />
            <el-button type="primary" :loading="qaLoading" :disabled="!qaQuestion.trim()" @click="askQa">
              提问
            </el-button>
          </div>

          <div v-if="qaList.length" class="qa-list">
            <div v-for="(item, i) in qaList" :key="i" class="qa-item" :class="{ refused: item.refused }">
              <div class="qa-q">
                <span class="qa-role">问</span>
                <span>{{ item.question }}</span>
              </div>
              <div class="qa-a">
                <span class="qa-role ans">答</span>
                <div class="qa-a-body">
                  <div>{{ item.answer }}</div>
                  <div v-if="item.refused && item.reasonLabel && item.reasonLabel !== item.answer" class="t-xs t-tertiary qa-reason">
                    {{ item.reasonLabel }}
                  </div>
                  <div v-else-if="item.citations.length" class="qa-cites">
                    <el-tag v-for="(c, ci) in item.citations" :key="ci" size="small" effect="plain" type="info">
                      引用：{{ c.section }} · {{ c.snippet.slice(0, 24) }}{{ c.snippet.length > 24 ? '…' : '' }}
                    </el-tag>
                  </div>
                  <div v-if="item.confidence !== null" class="t-xs t-tertiary">
                    置信度 {{ (item.confidence * 100).toFixed(0) }}%
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 变更历史 -->
      <div class="card chg-card">
        <div class="card-head">
          <span class="card-title">变更历史</span>
          <span class="t-xs t-tertiary">共 {{ historyTotal }} 条变更记录</span>
        </div>
        <div class="card-body">
          <div v-if="historyList.length" class="chg-list">
            <div v-for="(h, i) in historyList" :key="i" class="chg-item">
              <div class="chg-field">
                <span class="chg-name">{{ h.fieldName }}</span>
                <el-tag size="small" effect="light" :type="sourceType(h.source)">
                  {{ SOURCE[h.source] || h.source || '未知' }}
                </el-tag>
              </div>
              <div class="chg-values">
                <span class="chg-old">{{ h.oldValue ?? '（空）' }}</span>
                <el-icon class="chg-arrow"><ArrowRight /></el-icon>
                <span class="chg-new">{{ h.newValue ?? '（空）' }}</span>
              </div>
              <div class="t-xs t-tertiary chg-meta">
                {{ h.changedAt?.slice(0, 19).replace('T', ' ') || '—' }}
                <template v-if="h.changedBy"> · 操作人 #{{ h.changedBy }}</template>
              </div>
            </div>
          </div>
          <div v-else class="t-sm t-tertiary">暂无变更记录</div>
          <div v-if="historyList.length < historyTotal" class="chg-more">
            <el-button size="small" link :loading="historyLoading" @click="loadHistory(true)">
              加载更多（{{ historyTotal - historyList.length }} 条）
            </el-button>
          </div>
        </div>
      </div>
    </template>

    <!-- 编辑档案弹窗（契约 2.6，乐观锁） -->
    <el-dialog v-model="editVisible" title="编辑档案" width="760px" :close-on-click-modal="false">
      <div class="edit-tip t-sm t-secondary">
        仅修改有变化的字段；带 <span class="req-star">*</span> 的为完整度 L2 关键字段，补齐后「待补全」会自动转为「正常」。
        手机号 / 邮箱 / 薪资若无权限查看明文，请保持留空（留空不修改原值）。
      </div>
      <el-form label-width="96px" size="small">
        <el-divider content-position="left">基本信息</el-divider>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="学历" :class="{ 'l2-missing': !editForm.highestEdu }">
              <el-select v-model="editForm.highestEdu" placeholder="请选择" clearable filterable allow-create>
                <el-option v-for="e in EDU_OPTIONS" :key="e" :label="e" :value="e" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="专业">
              <el-input v-model="editForm.major" placeholder="如：计算机科学与技术" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="毕业月份">
              <el-date-picker
                v-model="editForm.gradMonth"
                type="month"
                value-format="YYYY-MM"
                format="YYYY-MM"
                placeholder="选择月份"
                clearable
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="城市">
              <el-input v-model="editForm.city" placeholder="现居城市" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="手机号">
              <el-input v-model="editForm.phone" placeholder="留空不修改" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="邮箱">
              <el-input v-model="editForm.email" placeholder="留空不修改" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="性别">
              <el-select v-model="editForm.gender" placeholder="请选择" clearable>
                <el-option label="男" value="男" />
                <el-option label="女" value="女" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="出生年月">
              <el-date-picker
                v-model="editForm.birthMonth"
                type="month"
                value-format="YYYY-MM"
                format="YYYY-MM"
                placeholder="选择月份"
                clearable
              />
            </el-form-item>
          </el-col>
        </el-row>

        <el-divider content-position="left">工作背景</el-divider>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="最近公司" :class="{ 'l2-missing': !editForm.latestCompany }">
              <el-input v-model="editForm.latestCompany" placeholder="L2 关键字段" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="最近岗位" :class="{ 'l2-missing': !editForm.latestPosition }">
              <el-input v-model="editForm.latestPosition" placeholder="L2 关键字段" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="工作年限" :class="{ 'l2-missing': editForm.workYears === '' }">
              <el-input-number
                v-model="workYearsModel"
                :min="0"
                :max="60"
                :step="1"
                :precision="0"
                controls-position="right"
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="行业">
              <el-input v-model="editForm.industry" placeholder="如：互联网" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-divider content-position="left">求职期望</el-divider>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="期望岗位">
              <el-input v-model="editForm.position" placeholder="期望岗位" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="期望城市">
              <el-input v-model="editForm.expectCity" placeholder="期望城市" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="期望薪资">
              <el-input-number
                v-model="salaryMinModel"
                :min="0"
                :step="1000"
                :precision="2"
                controls-position="right"
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="最高薪资">
              <el-input-number
                v-model="salaryMaxModel"
                :min="0"
                :step="1000"
                :precision="2"
                controls-position="right"
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="到岗时间">
              <el-date-picker
                v-model="editForm.availableDate"
                type="date"
                value-format="YYYY-MM-DD"
                format="YYYY-MM-DD"
                placeholder="选择日期"
                clearable
              />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="editSaving" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>

    <!-- H5 邀请弹窗（契约 2.15） -->
    <el-dialog v-model="inviteVisible" title="发送 H5 邀请链接" width="520px" :close-on-click-modal="false">
      <!-- 第一步：选择用途并确认 -->
      <template v-if="!inviteResult">
        <el-alert
          type="info"
          :closable="false"
          show-icon
          title="链接为一次性使用：候选人用手机号 + 验证码兑换后即失效；重发会立即作废所有旧链接。"
          style="margin-bottom: 14px"
        />
        <div class="invite-form-row">
          <span class="invite-label">邀请用途</span>
          <el-radio-group v-model="invitePurpose">
            <el-radio value="fill_profile">补全档案信息</el-radio>
            <el-radio value="upload_resume">上传简历文件</el-radio>
          </el-radio-group>
        </div>
        <div class="invite-form-row">
          <span class="invite-label">绑定手机</span>
          <span>{{ p?.basic?.phone || p?.basic?.phoneMasked || '（缺手机号，无法发送）' }}</span>
        </div>
        <div class="invite-form-row">
          <span class="invite-label">有效期</span>
          <span>7 天（过期自动失效）</span>
        </div>
      </template>

      <!-- 第二步：展示一次性链接（明文只出现这一次） -->
      <template v-else>
        <el-alert
          type="warning"
          :closable="false"
          show-icon
          title="请立即复制并发送给候选人：明文链接仅本次显示，关闭弹窗后任何接口都无法再次查询。"
          style="margin-bottom: 14px"
        />
        <div class="invite-link-row">
          <el-input :model-value="inviteResult.inviteUrl" readonly />
          <el-button type="primary" @click="copyInviteUrl">复制链接</el-button>
        </div>
        <dl class="kv invite-meta">
          <div><dt>候选人</dt><dd>{{ inviteResult.name }}（{{ inviteResult.phone }}）</dd></div>
          <div><dt>用途</dt><dd>{{ PURPOSE[inviteResult.purpose] || inviteResult.purpose }}</dd></div>
          <div><dt>有效期至</dt><dd>{{ inviteResult.expiresAt.slice(0, 19).replace('T', ' ') }}</dd></div>
        </dl>
      </template>

      <template #footer>
        <template v-if="!inviteResult">
          <el-button @click="inviteVisible = false">取消</el-button>
          <el-button type="primary" :loading="inviting" :disabled="!profilePhone" @click="submitInvite">
            {{ inviting ? '生成中…' : '生成邀请链接' }}
          </el-button>
        </template>
        <template v-else>
          <el-button type="primary" @click="closeInviteDialog">我已保存，关闭</el-button>
        </template>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, ArrowRight } from '@element-plus/icons-vue'
import { askTalentQa, confirmFields, convertToEmployee, createInvite, getTalent, getTalentHistory, updateProfile } from '@/api/talent'
import type { InviteCreateData, TalentUpdatePayload } from '@/api/talent'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const STATUS: Record<string, string> = {
  pending_parse: '待解析',
  parsing: '解析中',
  pending_confirm: '待确认',
  active: '正常',
  incomplete: '待补全',
  expired: '已过期',
  merged: '已合并',
  failed: '解析失败',
}

const p = ref<Record<string, any> | null>(null)
const loading = ref(true)

const canWrite = computed(() => userStore.hasPerm('talent:write'))

// 低置信阈值：与后端 import_service.LOW_CONFIDENCE_THRESHOLD(0.8)、
// todo_service.LOW_CONF 保持一致。历史前端用 0.7，导致 [0.7, 0.8) 的档案
// 卡在「待确认」却不显示确认入口（方案 B 已统一为 0.8）。
const CONF_THRESHOLD = 0.8

// fieldConfidence 的内部键 → 中文名 + 详情取值路径。
// readOnly：后端 confirm_fields 的 WRITABLE_FIELDS 不含该键，改动不会回写；
// displayPath：无明文权限时详情只给脱敏值，此时禁止编辑，避免把脱敏串写进档案。
interface ConfFieldMeta {
  label: string
  path: string[]
  displayPath?: string[]
  readOnly?: boolean
}
const CONF_FIELDS: Record<string, ConfFieldMeta> = {
  name: { label: '姓名', path: ['name'], readOnly: true },
  phone: { label: '手机号', path: ['basic', 'phone'], displayPath: ['basic', 'phoneMasked'] },
  email: { label: '邮箱', path: ['basic', 'email'], displayPath: ['basic', 'emailMasked'] },
  city: { label: '城市', path: ['basic', 'city'] },
  gender: { label: '性别', path: ['basic', 'gender'] },
  birth_month: { label: '出生年月', path: ['basic', 'birthMonth'] },
  highest_edu: { label: '最高学历', path: ['education', 'highestEdu'] },
  major: { label: '专业', path: ['education', 'major'] },
  grad_month: { label: '毕业月份', path: ['education', 'gradMonth'] },
  work_years: { label: '工作年限', path: ['work', 'workYears'] },
  latest_company: { label: '当前公司', path: ['work', 'latestCompany'] },
  latest_position: { label: '当前职位', path: ['work', 'latestPosition'] },
  industry: { label: '行业', path: ['work', 'industry'] },
  expect_position: { label: '期望岗位', path: ['expectation', 'position'] },
  expect_city: { label: '期望城市', path: ['expectation', 'city'], readOnly: true },
  expect_salary_min: { label: '期望薪资下限', path: ['expectation', 'salaryMin'] },
  expect_salary_max: { label: '期望薪资上限', path: ['expectation', 'salaryMax'] },
  available_date: { label: '到岗时间', path: ['expectation', 'availableDate'] },
  address_city: { label: '住址城市', path: ['address', 'city'], readOnly: true },
  address_district: { label: '住址区县', path: ['address', 'district'], readOnly: true },
  current_salary: { label: '当前薪资', path: ['expectation', 'currentSalary'], readOnly: true },
}

interface ConfRow {
  key: string
  label: string
  conf: number
  original: string
  draft: string
  editable: boolean
  displayOnly: boolean
}
const confRows = ref<ConfRow[]>([])
const confirmingKey = ref('')
const confirmingAll = ref(false)
const acceptingHigh = ref(false)

// ============================================================
// 编辑档案（契约 2.6）
// diff 策略：只提交发生变化的字段，避免脱敏占位值覆盖真实值
// ============================================================
const EDU_OPTIONS = ['博士', '硕士', '本科', '大专', '高中', '中专', '初中']

// 表单字段 -> { 分组, 后端字段名, 详情取值路径 }
type EditGroup = 'basic' | 'expectation' | 'work'
const EDIT_FIELDS: Record<string, { group: EditGroup; key: string; path: string[] }> = {
  highestEdu: { group: 'basic', key: 'highestEdu', path: ['education', 'highestEdu'] },
  major: { group: 'basic', key: 'major', path: ['education', 'major'] },
  gradMonth: { group: 'basic', key: 'gradMonth', path: ['education', 'gradMonth'] },
  city: { group: 'basic', key: 'city', path: ['basic', 'city'] },
  phone: { group: 'basic', key: 'phone', path: ['basic', 'phone'] },
  email: { group: 'basic', key: 'email', path: ['basic', 'email'] },
  gender: { group: 'basic', key: 'gender', path: ['basic', 'gender'] },
  birthMonth: { group: 'basic', key: 'birthMonth', path: ['basic', 'birthMonth'] },
  latestCompany: { group: 'work', key: 'latestCompany', path: ['work', 'latestCompany'] },
  latestPosition: { group: 'work', key: 'latestPosition', path: ['work', 'latestPosition'] },
  workYears: { group: 'work', key: 'workYears', path: ['work', 'workYears'] },
  industry: { group: 'work', key: 'industry', path: ['work', 'industry'] },
  position: { group: 'expectation', key: 'position', path: ['expectation', 'position'] },
  expectCity: { group: 'expectation', key: 'city', path: ['expectation', 'city'] },
  salaryMin: { group: 'expectation', key: 'salaryMin', path: ['expectation', 'salaryMin'] },
  salaryMax: { group: 'expectation', key: 'salaryMax', path: ['expectation', 'salaryMax'] },
  availableDate: { group: 'expectation', key: 'availableDate', path: ['expectation', 'availableDate'] },
}

const editVisible = ref(false)
const editSaving = ref(false)
const editForm = ref<Record<string, string>>({})
const editInitial = ref<Record<string, string>>({})

// 数字控件用 number v-model，表单仍以字符串保存，保持提交契约不变（留空 = 不修改）
function numericModel(name: string) {
  return computed({
    get: (): number | undefined => {
      const raw = editForm.value[name]
      return raw === '' || raw === null || raw === undefined ? undefined : Number(raw)
    },
    set: (v: number | undefined | null) => {
      editForm.value[name] = v === undefined || v === null ? '' : String(v)
    },
  })
}
const workYearsModel = numericModel('workYears')
const salaryMinModel = numericModel('salaryMin')
const salaryMaxModel = numericModel('salaryMax')

function formValue(obj: any, path: string[]): string {
  let cur = obj
  for (const k of path) cur = cur?.[k]
  return cur === null || cur === undefined ? '' : String(cur)
}

function openEditDialog() {
  if (!p.value) return
  const form: Record<string, string> = {}
  for (const name of Object.keys(EDIT_FIELDS)) {
    form[name] = formValue(p.value, EDIT_FIELDS[name].path)
  }
  editForm.value = { ...form }
  editInitial.value = { ...form }
  editVisible.value = true
}

async function saveEdit() {
  if (!p.value || editSaving.value) return
  // 只收集变化字段；脱敏占位（phoneMasked/emailMasked）未回填明文，不会被提交
  const payload: TalentUpdatePayload = { version: Number(p.value.version) || 0 }
  let changed = 0
  for (const [name, meta] of Object.entries(EDIT_FIELDS)) {
    const now = String(editForm.value[name] ?? '').trim()
    const before = editInitial.value[name] ?? ''
    if (now === before) continue
    const group = payload[meta.group] || (payload[meta.group] = {} as any)
    ;(group as Record<string, string>)[meta.key] = now === '' ? ('' as string) : now
    changed += 1
  }
  if (!changed) {
    ElMessage.info('没有需要保存的变更')
    return
  }
  editSaving.value = true
  try {
    await updateProfile(route.params.id as string, payload)
    ElMessage.success('档案已更新')
    editVisible.value = false
    await load()
    await loadHistory()
  } catch (e: any) {
    const code = e?.response?.data?.code ?? e?.code
    if (code === 40904) {
      ElMessage.warning('数据已被他人修改，请关闭弹窗刷新后重试')
    }
    /* 其余错误由拦截器提示 */
  } finally {
    editSaving.value = false
  }
}

function buildConfRows() {
  const fc = p.value?.fieldConfidence || {}
  const rows: ConfRow[] = []
  for (const [key, raw] of Object.entries(fc)) {
    const conf = Number(raw)
    if (!Number.isFinite(conf) || conf >= CONF_THRESHOLD) continue
    const meta = CONF_FIELDS[key] || { label: key, path: [], readOnly: true }
    let display = meta.path.length ? formValue(p.value, meta.path) : ''
    let editable = !meta.readOnly && meta.path.length > 0 && !!p.value
    let displayOnly = false
    if (!display && meta.displayPath) {
      // 详情只返回脱敏值（无明文权限）：只读展示，确认时不回写
      display = formValue(p.value, meta.displayPath)
      editable = false
      displayOnly = true
    }
    rows.push({
      key, label: meta.label, conf,
      original: display, draft: display, editable, displayOnly,
    })
  }
  // 最不可信的排在最前面，便于优先核对
  rows.sort((a, b) => a.conf - b.conf)
  confRows.value = rows
}

// 逐项确认：只提交该项。用户改过值才带 value；未改则只传 name，
// 后端会把该字段标为已核对但不写值（value=None 不再清空字段）。
async function confirmOne(f: ConfRow) {
  if (!p.value || confirmingKey.value || confirmingAll.value || acceptingHigh.value) return
  const changed = f.editable && f.draft.trim() !== f.original.trim()
  const payload = {
    fields: [changed ? { name: f.key, value: f.draft.trim() } : { name: f.key }],
  }
  confirmingKey.value = f.key
  try {
    const res = await confirmFields(route.params.id as string, payload)
    const d = res.data || {}
    ElMessage.success(
      `「${f.label}」已确认${changed ? '并保存新值' : ''}，当前状态：${STATUS[d.status] || d.status}`
    )
    await load()
    await loadHistory()
  } catch {
    /* 拦截器已提示 */
  } finally {
    confirmingKey.value = ''
  }
}

// 全部确认：改动过的行带值提交，其余靠 acceptAllAbove=0 一律标记为已核对
async function confirmAll() {
  if (!p.value || confirmingAll.value) return
  const changed = confRows.value
    .filter((f) => f.editable && f.draft.trim() !== f.original.trim())
    .map((f) => ({ name: f.key, value: f.draft.trim() }))
  const count = confRows.value.length
  confirmingAll.value = true
  try {
    const res = await confirmFields(route.params.id as string, {
      fields: changed,
      acceptAllAbove: 0,
    })
    const d = res.data || {}
    ElMessage.success(`已确认 ${count} 个字段，当前状态：${STATUS[d.status] || d.status}`)
    await load()
    await loadHistory()
  } catch {
    /* 拦截器已提示 */
  } finally {
    confirmingAll.value = false
  }
}

const statusType = (s: string) => {
  if (s === 'active') return 'success'
  if (s === 'incomplete' || s === 'pending_confirm') return 'warning'
  if (s === 'failed') return 'danger'
  return 'info'
}

const pct = (v: number | null) => (v === null || v === undefined ? '—' : `${(v * 100).toFixed(0)}%`)

const tagName = (t: any) => (typeof t === 'string' ? t : t?.name || t?.code || '—')

async function load() {
  loading.value = true
  try {
    const res = await getTalent(route.params.id as string)
    p.value = res.data
    buildConfRows()
  } catch {
    p.value = null
    confRows.value = []
  } finally {
    loading.value = false
  }
}

async function acceptHighConfidence() {
  if (acceptingHigh.value) return
  acceptingHigh.value = true
  try {
    await confirmFields(route.params.id as string, { acceptAllAbove: 0.9 })
    ElMessage.success('已接受置信度 ≥0.9 的字段，剩余低置信字段仍需人工核对')
    await load()
    await loadHistory()
  } catch {
    /* 拦截器已提示 */
  } finally {
    acceptingHigh.value = false
  }
}

// ============================================================
// 档案问答（契约 2.14）
// ============================================================
interface QaEntry {
  question: string
  answer: string
  refused: boolean
  reasonLabel: string
  citations: any[]
  confidence: number | null
}

const qaQuestion = ref('')
const qaLoading = ref(false)
const qaList = ref<QaEntry[]>([])

const REFUSED_LABEL: Record<string, string> = {
  not_supported_cross_profile: '不支持跨档案比较',
  not_evaluative: '不做评价性判断',
  not_in_profile: '档案内未找到该信息',
}

async function askQa() {
  const question = qaQuestion.value.trim()
  if (!question || qaLoading.value) return
  qaLoading.value = true
  try {
    const res = await askTalentQa(route.params.id as string, question)
    const d = res.data
    qaList.value.unshift({
      question,
      answer: d.answer,
      refused: !!d.refused,
      reasonLabel: REFUSED_LABEL[d.reason || ''] || '',
      citations: d.citations || [],
      confidence: d.confidence ?? null,
    })
    qaQuestion.value = ''
  } catch (e: any) {
    // 契约：拒答 → HTTP 200 + code 60002，拦截器 reject。
    // 视为拒答结果展示，文案取后端 message（区分跨档案/评价性/未找到）
    const msg = e?.message || '档案内未找到该信息。'
    qaList.value.unshift({
      question,
      answer: msg,
      refused: true,
      reasonLabel: msg,
      citations: [],
      confidence: null,
    })
    qaQuestion.value = ''
  } finally {
    qaLoading.value = false
  }
}

// ============================================================
// 变更历史（契约 2.12）
// ============================================================
const SOURCE: Record<string, string> = {
  manual: '人工修改',
  parse: '解析回填',
  tag_rule: '标签规则',
  tag_model: '标签模型',
  merge: '档案合并',
}

const sourceType = (s: string | null) => {
  if (s === 'manual') return 'primary'
  if (s === 'parse') return 'warning'
  return 'info'
}

const historyList = ref<any[]>([])
const historyTotal = ref(0)
const historyPage = ref(1)
const historyLoading = ref(false)

async function loadHistory(more = false) {
  if (historyLoading.value) return
  historyLoading.value = true
  try {
    if (!more) {
      historyPage.value = 1
      historyList.value = []
    }
    const res = await getTalentHistory(route.params.id as string, {
      page: historyPage.value,
      pageSize: 10,
    })
    historyList.value.push(...res.data.list)
    historyTotal.value = res.data.total
    historyPage.value += 1
  } catch {
    /* 拦截器已提示 */
  } finally {
    historyLoading.value = false
  }
}

// ============================================================
// H5 邀请（契约 2.15）：仅候选人 + talent:write；明文链接只显示一次
// ============================================================
const PURPOSE: Record<string, string> = {
  fill_profile: '补全档案信息',
  upload_resume: '上传简历文件',
}

const inviteVisible = ref(false)
const invitePurpose = ref('fill_profile')
const inviting = ref(false)
const inviteResult = ref<InviteCreateData | null>(null)

const canInvite = computed(() => canWrite.value && p.value?.subjectType === 'candidate')
const profilePhone = computed(() => !!(p.value?.basic?.phone || p.value?.basic?.phoneMasked))

function openInviteDialog() {
  inviteResult.value = null
  invitePurpose.value = 'fill_profile'
  inviteVisible.value = true
}

async function submitInvite() {
  inviting.value = true
  try {
    const res = await createInvite(route.params.id as string, invitePurpose.value)
    inviteResult.value = res.data
  } catch {
    /* 拦截器已提示（如缺手机号、仅候选人等） */
  } finally {
    inviting.value = false
  }
}

async function copyInviteUrl() {
  try {
    await navigator.clipboard.writeText(inviteResult.value!.inviteUrl)
    ElMessage.success('链接已复制')
  } catch {
    ElMessage.warning('复制失败，请手动选中输入框内容复制')
  }
}

function closeInviteDialog() {
  inviteVisible.value = false
  inviteResult.value = null
}

// ============================================================
// 候选人转员工（显式确认，单向）：仅改档案类型，不自动建账号/分配角色
// 按钮仅对「有写权限 + 候选人」可见；后端再校验一次权限与类型
// ============================================================
const converting = ref(false)
const canConvertToEmployee = computed(
  () => canWrite.value && p.value?.subjectType === 'candidate'
)

async function onConvertToEmployee() {
  if (!p.value || converting.value) return
  try {
    await ElMessageBox.confirm(
      `确认将「${p.value.name}」从候选人转为员工？\n\n` +
        '• 仅变更档案类型，不会自动创建用户账号或分配角色\n' +
        '• 转换后该档案会计入在岗统计，并纳入员工数据范围\n' +
        '• 此操作为单向，转换后不可在页面转回候选人',
      '转员工确认',
      { type: 'warning', confirmButtonText: '确认转员工', cancelButtonText: '取消' }
    )
  } catch {
    return // 用户取消，拦截器不提示
  }
  converting.value = true
  try {
    const res = await convertToEmployee(route.params.id as string)
    ElMessage.success(res.data.alreadyEmployee ? '该档案已是员工' : '已转为员工')
    await load()
    await loadHistory()
  } catch {
    /* 拦截器已提示 */
  } finally {
    converting.value = false
  }
}

onMounted(() => {
  load()
  loadHistory()
})
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.back {
  margin-bottom: 8px;
}
.head-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 18px;
  margin-bottom: 12px;
}
.head-left {
  display: flex;
  align-items: center;
  gap: 14px;
}
.avatar {
  width: 46px;
  height: 46px;
  border-radius: 50%;
  background: var(--color-primary-light);
  color: var(--color-primary);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  font-weight: 600;
}
.name-line {
  display: flex;
  align-items: center;
  gap: 8px;
}
.name {
  font-size: 18px;
  font-weight: 600;
  color: var(--text-primary);
}
.sub {
  margin-top: 4px;
}
.head-right {
  display: flex;
  gap: 26px;
}
.metric {
  text-align: right;
}
.metric-label {
  font-size: 11px;
  color: var(--text-tertiary);
}
.metric-value {
  font-size: 16px;
  font-weight: 600;
  color: var(--text-primary);
}

/* 档案确认卡片（方案 B）：低置信字段逐项核对 / 全部确认 */
.confirm-card {
  margin-bottom: 12px;
}
.confirm-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.confirm-head-left {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}
.confirm-alert {
  margin-bottom: 12px;
}
.conf-table {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  overflow: hidden;
}
.conf-tr {
  display: grid;
  grid-template-columns: 132px 116px minmax(0, 1fr) 80px;
  align-items: center;
  gap: 12px;
  padding: 9px 12px;
  border-bottom: 1px solid var(--border-light);
  font-size: var(--font-sm);
}
.conf-tr:last-child {
  border-bottom: none;
}
.conf-th {
  background: var(--bg-fill);
  color: var(--text-tertiary);
  font-size: var(--font-xs);
  padding-top: 7px;
  padding-bottom: 7px;
}
.conf-name {
  display: flex;
  flex-direction: column;
  line-height: 1.35;
  color: var(--text-primary);
  font-weight: 500;
}
.conf-key {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.conf-score {
  display: flex;
  align-items: center;
  gap: 8px;
}
.conf-bar {
  flex: 1;
  height: 6px;
  background: var(--border-light);
  border-radius: 999px;
  overflow: hidden;
}
.conf-bar > i {
  display: block;
  height: 100%;
  background: var(--color-warning);
}
.conf-score b {
  flex: 0 0 34px;
  text-align: right;
  font-weight: 500;
  color: var(--text-secondary);
}
.conf-score b.conf-low {
  color: var(--color-warning);
}
.conf-value {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.conf-hint {
  line-height: 1.3;
}
.conf-action {
  text-align: right;
}
.conf-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 12px;
  flex-wrap: wrap;
}
.confirm-btns {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
}

@media (max-width: 768px) {
  .conf-tr {
    grid-template-columns: 100px 84px minmax(0, 1fr) 64px;
    gap: 8px;
    padding: 9px 8px;
  }
  .conf-footer {
    flex-direction: column;
    align-items: flex-start;
  }
}

.cols {
  display: grid;
  grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}
@media (max-width: 1000px) {
  .cols {
    grid-template-columns: 1fr;
  }
}
.col {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.kv {
  margin: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 20px;
}
.kv > div {
  display: flex;
  gap: 8px;
  font-size: var(--font-sm);
}
.kv dt {
  flex: 0 0 68px;
  color: var(--text-tertiary);
}
.kv dd {
  margin: 0;
  color: var(--text-primary);
  word-break: break-all;
}

.edu-top {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 10px;
}
.timeline {
  list-style: none;
  margin: 0;
  padding: 0;
}
.timeline li {
  padding: 8px 0 8px 14px;
  border-left: 2px solid var(--border-light);
  position: relative;
}
.timeline li::before {
  content: '';
  position: absolute;
  left: -4px;
  top: 14px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-primary-border);
}
.tl-title {
  font-size: var(--font-sm);
  font-weight: 600;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  gap: 6px;
}
.tl-desc {
  margin-top: 4px;
  line-height: 1.6;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.conf-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 0;
}
.conf-key {
  width: 108px;
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.conf-track {
  flex: 1;
  height: 6px;
  background: var(--border-light);
  border-radius: 999px;
  overflow: hidden;
}
.conf-fill {
  height: 100%;
  background: var(--color-primary);
}
.conf-fill.low {
  background: var(--color-warning);
}
.conf-val {
  width: 28px;
  text-align: right;
  color: var(--text-tertiary);
}

/* 档案问答 */
.qa-card {
  margin-top: 12px;
}
.qa-card .card-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.qa-input {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.qa-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.qa-item {
  padding: 10px 12px;
  background: #fafbfc;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
}
.qa-item.refused {
  background: var(--color-warning-light, #fffbeb);
  border-color: #fde68a;
}
.qa-q,
.qa-a {
  display: flex;
  gap: 8px;
  font-size: var(--font-sm);
  line-height: 1.6;
}
.qa-a {
  margin-top: 6px;
}
.qa-role {
  flex: 0 0 20px;
  height: 20px;
  border-radius: 4px;
  background: var(--color-primary);
  color: #fff;
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.qa-role.ans {
  background: #64748b;
}
.qa-a-body {
  flex: 1;
  min-width: 0;
  color: var(--text-primary);
}
.qa-reason {
  margin-top: 2px;
}
.qa-cites {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}

/* 变更历史 */
.chg-card {
  margin-top: 12px;
}
.chg-list {
  display: flex;
  flex-direction: column;
}
.chg-item {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 10px 4px;
  border-bottom: 1px solid var(--border-light);
  flex-wrap: wrap;
}
.chg-item:last-child {
  border-bottom: none;
}
.chg-field {
  flex: 0 0 180px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.chg-name {
  font-size: var(--font-sm);
  font-weight: 600;
  color: var(--text-primary);
}
.chg-values {
  flex: 1;
  min-width: 220px;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--font-sm);
}
.chg-old {
  color: var(--text-tertiary);
  text-decoration: line-through;
  word-break: break-all;
}
.chg-new {
  color: var(--text-primary);
  word-break: break-all;
}
.chg-arrow {
  flex: 0 0 auto;
  color: var(--text-tertiary);
}
.chg-meta {
  flex-basis: 100%;
}
.chg-more {
  text-align: center;
  padding-top: 8px;
}

/* H5 邀请弹窗 */
.invite-form-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 6px 0;
  font-size: var(--font-sm);
}
.invite-label {
  flex: 0 0 68px;
  color: var(--text-tertiary);
}
.invite-link-row {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.invite-meta {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.invite-meta > div {
  display: flex;
  gap: 8px;
  font-size: var(--font-sm);
}
.invite-meta dt {
  flex: 0 0 68px;
  color: var(--text-tertiary);
}
.invite-meta dd {
  margin: 0;
  color: var(--text-primary);
}

/* 编辑弹窗：L2 关键字段缺失时高亮提示 */
.edit-tip {
  line-height: 1.7;
  margin-bottom: 4px;
}
.req-star {
  color: var(--danger, #f56c6c);
  font-weight: 700;
}
:deep(.l2-missing .el-form-item__label)::after {
  content: ' 待补全';
  color: var(--warning, #e6a23c);
  font-size: var(--font-xs);
}
:deep(.l2-missing .el-input__wrapper),
:deep(.l2-missing .el-select__wrapper) {
  box-shadow: 0 0 0 1px var(--warning, #e6a23c) inset;
}
:deep(.el-input-number),
:deep(.el-date-editor) {
  width: 100%;
}

@media (max-width: 768px) {
  /* 页头纵向堆叠：标题与操作按钮并排会互相挤压 */
  .page-head,
  .page-header {
    align-items: flex-start;
    flex-direction: column;
    gap: var(--space-2);
  }
  .page-actions {
    width: 100%;
    justify-content: flex-end;
  }
}
</style>
