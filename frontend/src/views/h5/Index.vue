<script setup lang="ts">
/**
 * 候选人 H5 轻量页（RTM R-006 / R-007）
 * 三段式：① 链接验证（inviteToken + 手机号 + 验证码）
 *         ② 本人档案摘要 + 自助上传简历
 *         ③ 上传进度与结果
 * 仅做轻操作（验证/上传/查看），解析配置等重操作只在 PC（PRD §8.2）。
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  sendSmsCode,
  exchangeToken,
  getH5Profile,
  h5Upload,
  getH5UploadStatus,
  saveH5Token,
  loadH5Token,
  clearH5Token,
  type H5Profile,
  type H5UploadStatus,
} from '@/api/h5'

const route = useRoute()

// ---------- 状态 ----------
const step = ref<1 | 2 | 3>(1)
const loading = ref(false)
const errMsg = ref('')

// ① 验证
const inviteToken = computed(() => String(route.query.inviteToken || ''))
const phone = ref('')
const smsCode = ref('')
const candidateName = ref('')
const sendingCode = ref(false)
const countdown = ref(0)
const codeSent = ref(false)
const codeTimer = ref<ReturnType<typeof setInterval> | null>(null)
const phoneValid = computed(() => /^1[3-9]\d{9}$/.test(phone.value))
const canSendCode = computed(() => !!inviteToken.value && phoneValid.value && !sendingCode.value && countdown.value === 0)

watch(phone, () => {
  codeSent.value = false
  smsCode.value = ''
})

// ② 档案 + 上传
const profile = ref<H5Profile | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const pickedFiles = ref<File[]>([])

// ③ 进度
const uploadTasks = ref<H5UploadStatus[]>([])
const pollTimer = ref<ReturnType<typeof setInterval> | null>(null)

onMounted(async () => {
  // 已换过 token（2 小时内回来）直接进第二步
  if (loadH5Token()) {
    await tryLoadProfile()
  }
})

onUnmounted(() => {
  if (codeTimer.value) clearInterval(codeTimer.value)
})

function startCountdown(seconds: number) {
  countdown.value = seconds
  if (codeTimer.value) clearInterval(codeTimer.value)
  codeTimer.value = setInterval(() => {
    countdown.value -= 1
    if (countdown.value <= 0) {
      countdown.value = 0
      if (codeTimer.value) clearInterval(codeTimer.value)
      codeTimer.value = null
    }
  }, 1000)
}

async function requestSmsCode() {
  errMsg.value = ''
  if (!inviteToken.value) {
    errMsg.value = '链接缺少凭证参数（inviteToken），请使用 HR 发送的原始链接'
    return
  }
  if (!phoneValid.value) {
    errMsg.value = '请输入正确的手机号'
    return
  }
  sendingCode.value = true
  try {
    const res = await sendSmsCode({ inviteToken: inviteToken.value, phone: phone.value })
    codeSent.value = true
    startCountdown(res.data.resendAfter || 60)
  } catch (e: any) {
    errMsg.value = e.message || '验证码发送失败'
  } finally {
    sendingCode.value = false
  }
}

async function tryLoadProfile() {
  loading.value = true
  errMsg.value = ''
  try {
    const res = await getH5Profile()
    profile.value = res.data
    candidateName.value = res.data.name || ''
    step.value = 2
  } catch (e: any) {
    // token 过期/失效：清掉回到验证步，不提示吓人的文案
    clearH5Token()
    step.value = 1
    errMsg.value = e?.status === 401 ? '链接已失效，请重新打开 HR 发送的链接' : (e.message || '')
  } finally {
    loading.value = false
  }
}

async function submitVerify() {
  errMsg.value = ''
  if (!inviteToken.value) {
    errMsg.value = '链接缺少凭证参数（inviteToken），请使用 HR 发送的原始链接'
    return
  }
  if (!/^1[3-9]\d{9}$/.test(phone.value)) {
    errMsg.value = '请输入正确的手机号'
    return
  }
  if (!smsCode.value) {
    errMsg.value = '请输入验证码'
    return
  }
  loading.value = true
  try {
    const res = await exchangeToken({
      inviteToken: inviteToken.value,
      phone: phone.value,
      smsCode: smsCode.value,
    })
    saveH5Token(res.data.access_token)
    candidateName.value = res.data.name || ''
    await tryLoadProfile()
  } catch (e: any) {
    errMsg.value = e.message || '验证失败'
  } finally {
    loading.value = false
  }
}

function onPickFiles(e: Event) {
  const input = e.target as HTMLInputElement
  pickedFiles.value = Array.from(input.files || [])
}

async function submitUpload() {
  errMsg.value = ''
  if (!pickedFiles.value.length) {
    errMsg.value = '请先选择简历文件'
    return
  }
  loading.value = true
  try {
    const res = await h5Upload(pickedFiles.value)
    uploadTasks.value = res.data.tasks.map((t) => ({
      taskId: t.taskId,
      fileName: t.fileName,
      status: 'pending',
      progress: 0,
      reasonCode: null,
      errorMsg: null,
      confidence: null,
    }))
    step.value = 3
    startPolling()
  } catch (e: any) {
    errMsg.value = e.message || '上传失败'
  } finally {
    loading.value = false
    if (fileInput.value) fileInput.value.value = ''
    pickedFiles.value = []
  }
}

function startPolling() {
  stopPolling()
  pollTimer.value = setInterval(async () => {
    let allDone = true
    for (const t of uploadTasks.value) {
      if (t.progress === 1.0) continue
      try {
        const res = await getH5UploadStatus(t.taskId)
        Object.assign(t, res.data)
      } catch {
        // 轮询单次失败不打断，下个周期重试
      }
      if (t.progress !== 1.0) allDone = false
    }
    if (allDone) stopPolling()
  }, 1500)
}

function stopPolling() {
  if (pollTimer.value) {
    clearInterval(pollTimer.value)
    pollTimer.value = null
  }
}

const statusText: Record<string, string> = {
  pending: '排队中',
  parsing: '解析中',
  success: '解析成功',
  failed: '解析失败',
}

function backToProfile() {
  step.value = 2
  uploadTasks.value = []
  stopPolling()
}

function logout() {
  clearH5Token()
  profile.value = null
  step.value = 1
  phone.value = ''
  smsCode.value = ''
}
</script>

<template>
  <div class="h5-page">
    <header class="h5-head">
      <div class="h5-title">AI 数字化人才平台</div>
      <div class="h5-sub">候选人服务</div>
    </header>

    <main class="h5-body">
      <!-- ① 链接验证 -->
      <section v-if="step === 1" class="card">
        <h2 class="card-title">验证身份</h2>
        <p class="tip">请使用 HR 短信发送的链接打开本页，并填写链接对应手机号。</p>
        <label class="field">
          <span>手机号</span>
          <input v-model="phone" type="tel" maxlength="11" placeholder="HR 邀请时留的手机号" />
        </label>
        <label class="field">
          <span>验证码</span>
          <div class="code-row">
            <input v-model="smsCode" type="text" maxlength="6" placeholder="短信验证码" />
            <button
              type="button"
              class="code-btn"
              :disabled="!canSendCode"
              @click="requestSmsCode"
            >
              {{ sendingCode ? '发送中…' : countdown > 0 ? `${countdown}s 后重发` : '获取验证码' }}
            </button>
          </div>
        </label>
        <p v-if="codeSent" class="ok">验证码已发送，5 分钟内有效</p>
        <p v-if="errMsg" class="err">{{ errMsg }}</p>
        <button class="btn primary" :disabled="loading" @click="submitVerify">
          {{ loading ? '验证中…' : '验证并进入' }}
        </button>
        <p v-if="!inviteToken" class="warn">未检测到链接凭证（inviteToken），请从 HR 发送的链接进入。</p>
      </section>

      <!-- ② 档案摘要 + 上传 -->
      <section v-else-if="step === 2" class="card">
        <div class="profile-head">
          <h2 class="card-title">我的档案</h2>
          <button class="btn ghost sm" @click="logout">退出</button>
        </div>
        <p class="greet">{{ candidateName || '候选人' }}，欢迎回来</p>
        <dl class="kv" v-if="profile">
          <div><dt>手机号</dt><dd>{{ profile.phoneMasked || '-' }}</dd></div>
          <div><dt>最高学历</dt><dd>{{ profile.highestEdu || '待补录' }}</dd></div>
          <div><dt>最近公司</dt><dd>{{ profile.latestCompany || '待补录' }}</dd></div>
          <div><dt>最近职位</dt><dd>{{ profile.latestPosition || '待补录' }}</dd></div>
          <div><dt>城市</dt><dd>{{ profile.city || '待补录' }}</dd></div>
          <div>
            <dt>资料完整度</dt>
            <dd>{{ profile.completeness != null ? Math.round(profile.completeness * 100) + '%' : '-' }}</dd>
          </div>
        </dl>

        <h3 class="card-subtitle">上传简历（补充资料）</h3>
        <p class="tip">支持 pdf / docx / doc / jpg / png / txt / md，单个 ≤20MB，一次最多 3 个。解析后仅补充空缺字段，不会覆盖已有资料。</p>
        <label class="file-btn">
          <input ref="fileInput" type="file" multiple accept=".pdf,.docx,.doc,.jpg,.jpeg,.png,.txt,.md" @change="onPickFiles" />
          {{ pickedFiles.length ? `已选 ${pickedFiles.length} 个文件` : '选择文件' }}
        </label>
        <ul v-if="pickedFiles.length" class="file-list">
          <li v-for="f in pickedFiles" :key="f.name">{{ f.name }}</li>
        </ul>
        <p v-if="errMsg" class="err">{{ errMsg }}</p>
        <button class="btn primary" :disabled="loading || !pickedFiles.length" @click="submitUpload">
          {{ loading ? '上传中…' : '开始上传' }}
        </button>
      </section>

      <!-- ③ 上传进度 -->
      <section v-else class="card">
        <h2 class="card-title">上传结果</h2>
        <ul class="task-list">
          <li v-for="t in uploadTasks" :key="t.taskId" :class="['task', t.status]">
            <div class="task-name">{{ t.fileName }}</div>
            <div class="task-status">
              {{ statusText[t.status] || t.status }}
              <span v-if="t.status === 'failed' && t.reasonCode">（{{ t.reasonCode }}：{{ t.errorMsg }}）</span>
            </div>
            <div class="bar"><i :style="{ width: (t.progress * 100) + '%' }" /></div>
          </li>
        </ul>
        <p class="tip">解析成功后资料将自动补充到档案空缺字段。</p>
        <button class="btn primary" @click="backToProfile">返回档案</button>
      </section>
    </main>
  </div>
</template>

<style scoped>
/* H5 轻量页独立样式，不引入主布局设计系统依赖；375px 为基准视口 */
.h5-page {
  min-height: 100vh;
  background: #f5f7fb;
  display: flex;
  flex-direction: column;
}
.h5-head {
  background: #2563eb;
  color: #fff;
  padding: 18px 16px;
}
.h5-title { font-size: 17px; font-weight: 600; letter-spacing: -0.01em; }
.h5-sub { font-size: 12px; opacity: 0.85; margin-top: 2px; }
.h5-body { padding: 16px; display: flex; flex-direction: column; gap: 12px; }

.card {
  background: #fff;
  border-radius: 12px;
  padding: 18px 16px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
}
.card-title { font-size: 16px; font-weight: 600; color: #1f2937; margin: 0 0 4px; }
.card-subtitle { font-size: 14px; font-weight: 600; color: #1f2937; margin: 18px 0 6px; }
.profile-head { display: flex; justify-content: space-between; align-items: center; }
.greet { font-size: 13px; color: #6b7280; margin: 0 0 12px; }

.tip { font-size: 12px; color: #6b7280; line-height: 1.6; margin: 4px 0 12px; }
.warn { font-size: 12px; color: #b45309; margin: 8px 0 0; }
.err { font-size: 12px; color: #dc2626; margin: 8px 0; }

.field { display: block; margin-bottom: 12px; }
.field span { display: block; font-size: 12px; color: #4b5563; margin-bottom: 4px; }
.field input {
  width: 100%;
  box-sizing: border-box;
  height: 44px;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 0 12px;
  font-size: 15px;
}
.field input:focus { outline: 2px solid #2563eb; outline-offset: 1px; border-color: #2563eb; }
.code-row { display: flex; gap: 8px; }
.code-row input { flex: 1; min-width: 0; }
.code-btn {
  flex: 0 0 108px;
  height: 44px;
  border: 1px solid #2563eb;
  border-radius: 8px;
  background: #eff6ff;
  color: #2563eb;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}
.code-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.ok { font-size: 12px; color: #15803d; margin: 6px 0 0; }

.kv { margin: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 10px 12px; }
.kv dt { font-size: 11px; color: #9ca3af; }
.kv dd { font-size: 13px; color: #1f2937; margin: 2px 0 0; word-break: break-all; }

.btn {
  width: 100%;
  height: 44px;
  border: none;
  border-radius: 8px;
  font-size: 15px;
  font-weight: 500;
  cursor: pointer;
  margin-top: 8px;
}
.btn.primary { background: #2563eb; color: #fff; }
.btn.primary:active { transform: translateY(1px); }
.btn.primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn.ghost { background: transparent; color: #6b7280; }
.btn.sm { width: auto; height: 32px; font-size: 12px; padding: 0 10px; margin: 0; }

.file-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 44px;
  border: 1px dashed #93c5fd;
  border-radius: 8px;
  color: #2563eb;
  font-size: 14px;
  cursor: pointer;
  background: #eff6ff;
}
.file-btn input { display: none; }
.file-list { list-style: none; padding: 8px 0 0; margin: 0; font-size: 12px; color: #4b5563; }
.file-list li { padding: 2px 0; word-break: break-all; }

.task-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 12px; }
.task { border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px 12px; }
.task.success { border-color: #86efac; }
.task.failed { border-color: #fca5a5; }
.task-name { font-size: 13px; color: #1f2937; word-break: break-all; }
.task-status { font-size: 12px; color: #6b7280; margin: 4px 0 6px; }
.task.success .task-status { color: #16a34a; }
.task.failed .task-status { color: #dc2626; }
.bar { height: 4px; background: #e5e7eb; border-radius: 2px; overflow: hidden; }
.bar i { display: block; height: 100%; background: #2563eb; transition: width 0.4s; }
</style>
