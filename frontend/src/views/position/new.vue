<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">新建岗位</h2>
        <div class="t-xs t-tertiary">按四层结构描述岗位，保存后为草稿，需 HR 发布后才可发起匹配</div>
      </div>
      <div class="head-actions">
        <el-button @click="goBack">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="onSubmit">保存草稿</el-button>
      </div>
    </div>

    <el-form ref="formRef" :model="form" :rules="rules" label-width="120px" class="pos-form">
      <!-- 段 1：基本信息 -->
      <section class="card form-section">
        <div class="card-head"><span class="card-title">基本信息</span></div>
        <div class="card-body">
          <el-form-item label="岗位名称" prop="name">
            <el-input v-model="form.name" placeholder="如：后端技术专家" maxlength="128" show-word-limit />
          </el-form-item>
          <el-form-item label="所属部门" prop="deptId">
            <el-select v-model="form.deptId" placeholder="可留空（默认归属当前部门）" clearable filterable style="width: 320px">
              <el-option v-for="d in deptOptions" :key="d.id" :label="d.name" :value="d.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="职级" prop="level">
            <el-input v-model="form.level" placeholder="如：P7" style="width: 320px" />
          </el-form-item>
          <el-form-item label="岗位类别" prop="category">
            <el-select v-model="form.category" placeholder="请选择类别" style="width: 320px">
              <el-option v-for="c in CATEGORIES" :key="c.value" :label="c.label" :value="c.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="岗位说明 (JD)" prop="jdText">
            <el-input
              v-model="form.jdText"
              type="textarea"
              :rows="4"
              placeholder="粘贴或填写岗位职责与任职要求，用于人工阅读与后续匹配参考"
            />
          </el-form-item>
        </div>
      </section>

      <!-- 段 2：硬性门槛 -->
      <section class="card form-section">
        <div class="card-head">
          <span class="card-title">硬性门槛</span>
          <span class="t-xs t-tertiary">选填；未启用证书时，证书仅作加分项、不淘汰</span>
        </div>
        <div class="card-body">
          <el-form-item label="最低学历">
            <el-select v-model="hardGates.edu" placeholder="不限" clearable style="width: 320px">
              <el-option v-for="e in EDU_OPTIONS" :key="e" :label="e" :value="e" />
            </el-select>
          </el-form-item>
          <el-form-item label="最低工作年限">
            <el-input-number v-model="hardGates.workYears" :min="0" :max="50" :precision="0" controls-position="right" />
            <span class="t-xs t-tertiary field-hint">年</span>
          </el-form-item>
          <el-form-item label="专业要求">
            <el-input v-model="hardGates.major" placeholder="如：计算机相关" style="width: 320px" />
          </el-form-item>
          <el-form-item label="证书">
            <div class="cert-row">
              <el-switch v-model="hardGates.certsHardEnabled" active-text="硬性要求" inactive-text="加分项" />
              <el-select
                v-model="hardGates.certs"
                multiple
                filterable
                allow-create
                default-first-option
                placeholder="输入后回车添加证书"
                style="min-width: 300px; flex: 1"
              >
                <el-option v-for="c in CERT_SUGGESTIONS" :key="c" :label="c" :value="c" />
              </el-select>
            </div>
          </el-form-item>
        </div>
      </section>

      <!-- 段 3：能力要求（六维，至少 3 项） -->
      <section class="card form-section">
        <div class="card-head">
          <span class="card-title">能力要求</span>
          <span class="t-xs t-tertiary">至少启用 3 项；权重无需合计 100，系统按比例归一</span>
        </div>
        <div class="card-body">
          <el-form-item label="" prop="requirements">
            <div class="req-wrap">
              <table class="req-table">
                <thead>
                  <tr>
                    <th class="col-dim">能力维度</th>
                    <th>启用</th>
                    <th>最低分</th>
                    <th>期望分</th>
                    <th>权重</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="r in requirements" :key="r.dimCode" :class="{ off: !r.enabled }">
                    <td class="col-dim">{{ DIM_NAMES[r.dimCode] }}</td>
                    <td><el-switch v-model="r.enabled" @change="onReqToggle" /></td>
                    <td>
                      <el-input-number v-model="r.minScore" :min="0" :max="5" :precision="1" :step="0.5" :disabled="!r.enabled" controls-position="right" class="num-cell" />
                    </td>
                    <td>
                      <el-input-number v-model="r.expectScore" :min="0.5" :max="5" :precision="1" :step="0.5" :disabled="!r.enabled" controls-position="right" class="num-cell" />
                    </td>
                    <td>
                      <el-input-number v-model="r.weight" :min="1" :max="100" :precision="0" :disabled="!r.enabled" controls-position="right" class="num-cell" />
                    </td>
                  </tr>
                </tbody>
              </table>
              <div class="req-summary" :class="{ warn: enabledCount < 3 }">
                已启用 {{ enabledCount }} 项（至少 3 项） · 权重合计 {{ weightSum }}%
                <span v-if="weightSum !== 100 && enabledCount >= 3" class="t-xs t-tertiary">
                  ，将按比例归一
                </span>
              </div>
            </div>
          </el-form-item>
        </div>
      </section>

      <!-- 段 4：技能与偏好 -->
      <section class="card form-section">
        <div class="card-head"><span class="card-title">技能与偏好</span></div>
        <div class="card-body">
          <el-form-item label="技能标签">
            <el-select
              v-model="skillPrefs.skills"
              multiple
              filterable
              allow-create
              default-first-option
              placeholder="输入后回车添加技能"
              class="full-width"
            >
              <el-option v-for="s in SKILL_SUGGESTIONS" :key="s" :label="s" :value="s" />
            </el-select>
          </el-form-item>
          <el-form-item label="工作城市">
            <el-input v-model="skillPrefs.city" placeholder="如：深圳" style="width: 320px" />
          </el-form-item>
        </div>
      </section>

      <div class="form-footer">
        <el-button @click="goBack">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="onSubmit">保存草稿</el-button>
      </div>
    </el-form>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { createPosition, type PositionCreatePayload } from '@/api/match'
import { getDeptTree, type DeptNode } from '@/api/dept'

const router = useRouter()
const formRef = ref<FormInstance>()
const submitting = ref(false)

// 与后端 ability_service.DIM_NAMES / 契约 3.2 对齐的六维
const DIM_NAMES: Record<string, string> = {
  knowledge: '专业知识',
  analysis: '分析思维',
  communication: '沟通协作',
  experience: '实践经验',
  potential: '发展潜力',
  management: '管理能力',
}
const DIM_CODES = ['knowledge', 'analysis', 'communication', 'experience', 'potential', 'management']

// 与后端 VALID_CATEGORIES 对齐
const CATEGORIES = [
  { value: 'tech', label: '技术类' },
  { value: 'sales', label: '销售类' },
  { value: 'function', label: '职能类' },
  { value: 'management', label: '管理类' },
]
const EDU_OPTIONS = ['不限', '大专', '本科', '硕士', '博士']
const CERT_SUGGESTIONS = ['PMP', 'CPA', '软考高级', 'AWS 认证', '法律职业资格']
const SKILL_SUGGESTIONS = ['Java', 'Spring Cloud', 'Python', 'SQL', 'Vue', '数据分析', '项目管理']

interface ReqRow {
  dimCode: string
  enabled: boolean
  minScore: number | null
  expectScore: number
  weight: number
}

// 默认启用契约示例的 5 维，保证开箱即满足「至少 3 项」
const DEFAULT_REQS: Array<[string, number | null, number, number]> = [
  ['knowledge', 3.0, 4.0, 35],
  ['analysis', 2.5, 4.0, 20],
  ['communication', 2.5, 3.5, 20],
  ['experience', 3.0, 4.0, 15],
  ['potential', 3.0, 3.5, 10],
  ['management', null, 3.5, 10],
]
const requirements = ref<ReqRow[]>(
  DIM_CODES.map((code) => {
    const d = DEFAULT_REQS.find((r) => r[0] === code)
    return {
      dimCode: code,
      enabled: !!d && code !== 'management',
      minScore: d?.[1] ?? null,
      expectScore: d?.[2] ?? 3.5,
      weight: d?.[3] ?? 10,
    }
  })
)

const enabledCount = computed(() => requirements.value.filter((r) => r.enabled).length)
const weightSum = computed(() =>
  requirements.value.filter((r) => r.enabled).reduce((s, r) => s + (Number(r.weight) || 0), 0)
)

const form = reactive({
  name: '',
  deptId: null as string | null,
  level: '',
  category: '',
  jdText: '',
})
const hardGates = reactive({
  edu: null as string | null,
  workYears: null as number | null,
  major: '',
  certs: [] as string[],
  certsHardEnabled: false,
})
const skillPrefs = reactive({ skills: [] as string[], city: '' })

const deptOptions = ref<Array<{ id: string; name: string }>>([])
function flattenDepts(nodes: DeptNode[], prefix = ''): Array<{ id: string; name: string }> {
  const out: Array<{ id: string; name: string }> = []
  for (const n of nodes || []) {
    const label = prefix ? `${prefix} / ${n.name}` : n.name
    out.push({ id: n.id, name: label })
    if (n.children?.length) out.push(...flattenDepts(n.children, label))
  }
  return out
}
onMounted(async () => {
  try {
    const res = await getDeptTree(true)
    deptOptions.value = flattenDepts(res.data)
  } catch {
    deptOptions.value = []
  }
})

const rules: FormRules = {
  name: [{ required: true, message: '请输入岗位名称', trigger: 'blur' }],
  category: [{ required: true, message: '请选择岗位类别', trigger: 'change' }],
  // 能力要求至少 3 项：用自定义校验器，提交时统一触发
  requirements: [
    {
      validator: (_r, _v, cb) => (enabledCount.value >= 3 ? cb() : cb(new Error('至少启用 3 项能力要求'))),
      trigger: 'change',
    },
  ],
}
function onReqToggle() {
  formRef.value?.validateField('requirements').catch(() => {})
}

function goBack() {
  router.push('/match')
}

async function onSubmit() {
  const f = formRef.value
  if (!f) return
  try {
    await f.validate()
  } catch {
    ElMessage.warning('请先补全必填项与能力要求')
    return
  }
  const rows = requirements.value.filter((r) => r.enabled)
  if (rows.length < 3) {
    ElMessage.warning('至少启用 3 项能力要求')
    return
  }
  // 期望分与权重的合法性（与后端 schema 一致：expectScore>0<=5，weight>0）
  for (const r of rows) {
    if (!r.expectScore || r.expectScore <= 0 || r.expectScore > 5) {
      ElMessage.warning(`${DIM_NAMES[r.dimCode]} 的期望分需在 0.5–5 之间`)
      return
    }
    if (!r.weight || r.weight <= 0) {
      ElMessage.warning(`${DIM_NAMES[r.dimCode]} 的权重需大于 0`)
      return
    }
  }

  const payload: PositionCreatePayload = {
    name: form.name.trim(),
    category: form.category,
    requirements: rows.map((r) => ({
      dimCode: r.dimCode,
      minScore: r.minScore,
      expectScore: r.expectScore,
      weight: r.weight,
    })),
  }
  if (form.deptId) payload.deptId = form.deptId
  if (form.level.trim()) payload.level = form.level.trim()
  if (form.jdText.trim()) payload.jdText = form.jdText.trim()

  const hg = {
    edu: hardGates.edu || null,
    workYears: hardGates.workYears,
    major: hardGates.major.trim() || null,
    certs: hardGates.certs,
    certsHardEnabled: hardGates.certsHardEnabled,
  }
  if (hg.edu || hg.workYears != null || hg.major || hg.certs.length || hg.certsHardEnabled) {
    payload.hardGates = hg
  }
  const sp = { skills: skillPrefs.skills, city: skillPrefs.city.trim() || null }
  if (sp.skills.length || sp.city) payload.skillPrefs = sp

  submitting.value = true
  try {
    const res = await createPosition(payload)
    ElMessage.success(`岗位「${form.name.trim()}」已保存为草稿（ID ${res.data.id}），需 HR 发布后可匹配`)
    router.push('/match')
  } catch {
    /* 拦截器已提示 */
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.page { max-width: var(--page-max); }
.page-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-3);
  flex-wrap: wrap;
}
.head-actions { display: flex; gap: 8px; }

/* 画布流下卡片已去壳，这里只补分段间距与细线分区 */
.form-section { border-bottom: 1px solid var(--border-light); }
.form-section :deep(.card-body) { padding-top: 18px; padding-bottom: 22px; }
.form-section :deep(.card-head) { gap: 12px; }

.field-hint { margin-left: 8px; }
.cert-row { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; width: 100%; }
.full-width { width: 100%; }

.req-wrap { width: 100%; }
.req-table { width: 100%; border-collapse: collapse; font-size: var(--font-sm); }
.req-table th, .req-table td {
  padding: 10px 12px;
  text-align: left;
  border-bottom: 1px solid var(--border-light);
}
.req-table th { color: var(--text-tertiary); font-weight: 500; font-size: var(--font-xs); }
.req-table .col-dim { width: 160px; }
.req-table tr.off td { opacity: 0.5; }
.num-cell { width: 130px; }
.req-summary { padding-top: 12px; font-size: var(--font-xs); color: var(--text-secondary); }
.req-summary.warn { color: var(--color-danger, #e54545); }

.form-footer { display: flex; justify-content: flex-end; gap: 8px; padding: 18px 0 28px; }

@media (max-width: 700px) {
  .page-head { align-items: flex-start; }
  .req-table th, .req-table td { padding: 8px 6px; }
  .num-cell { width: 104px; }
}
</style>
