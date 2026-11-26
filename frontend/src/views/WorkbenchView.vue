<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <section v-if="meta.key === 'quality_result'" class="quality-toolbar" data-testid="run-report-bar">
      <label>
        <span>按执行轮 ID 归并真实规则输出</span>
        <input v-model="runReportIdInput" data-testid="run-report-id-input" placeholder="例如 1" />
      </label>
      <button class="btn primary" type="button" data-testid="generate-run-report" @click="generateRunReport">
        从执行轮生成质量报告
      </button>
      <span v-if="runReportMessage" class="toolbar-message" data-testid="run-report-message">{{ runReportMessage }}</span>
    </section>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th v-if="isQualityModule" data-testid="quality-context-column">口径与检查依据</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">
            <button
              v-if="meta.key === 'quality_result' && column === '报告批次'"
              type="button"
              class="link batch-link"
              :data-testid="`batch-link-${row.id}`"
              @click="openReportDetail(Number(row.id))"
            >
              {{ row[column] ?? '—' }}
            </button>
            <template v-else>{{ row[column] ?? '—' }}</template>
          </td>
          <td v-if="meta.key === 'quality_rule'" class="quality-context-cell" data-testid="rule-context">
            <div>原输入：<strong data-testid="row-threshold-original">{{ row['阈值口径'] || '（空）' }}</strong></div>
            <div>有效阈值：<strong :class="row.threshold_valid === false ? 'invalid-text' : ''" data-testid="row-effective-threshold">
              {{ row.effective_threshold_text || row['有效阈值'] || '待校验' }}
            </strong></div>
            <div v-if="row.threshold_error" class="error-text" data-testid="row-threshold-error">{{ row.threshold_error }}</div>
            <div v-else class="muted-text">90% 与 0.90 同口径；实际比例 ≥ 阈值为达标。</div>
          </td>
          <td v-else-if="meta.key === 'quality_result'" class="quality-context-cell" data-testid="result-context">
            <div>生效口径：<strong data-testid="row-report-threshold">{{ row['有效阈值'] || row.effective_threshold || '未保存快照' }}</strong></div>
            <div>执行轮：{{ row.run_no || row['执行轮次'] || '—' }}</div>
            <div>检查批次：<span data-testid="row-report-batch">{{ row['检查批次'] || row.check_batch_no || '未关联' }}</span></div>
            <div v-if="row.mixed_threshold" class="warning-text">混合阈值：请按批次/口径分组复查</div>
            <div v-if="row.reproducible === false" class="warning-text">缺结构化批次，不能逐行复算</div>
          </td>
          <td v-else-if="isQualityModule" class="quality-context-cell">—</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <template v-if="meta.key === 'quality_rule'">
              <button class="link" type="button" :data-testid="`edit-rule-${row.id}`" @click="editingRule = row">编辑</button>
              <button class="link" type="button" :data-testid="`trial-rule-${row.id}`" @click="trialingRule = row">试检</button>
              <button class="link" type="button" :data-testid="`run-rule-${row.id}`" @click="runningRule = row">执行轮检查</button>
            </template>
            <template v-if="meta.key === 'quality_result'">
              <button
                class="link"
                type="button"
                :data-testid="`detail-report-${row.id}`"
                @click="openReportDetail(Number(row.id))"
              >
                详情
              </button>
              <button
                class="link"
                type="button"
                :data-testid="`review-report-${row.id}`"
                @click="openReportDetail(Number(row.id))"
              >
                原批次复查
              </button>
            </template>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + (isQualityModule ? 3 : 2)" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form
        class="modal"
        role="dialog"
        aria-modal="true"
        :aria-label="`登记${meta.entity}`"
        @submit.prevent="submitCreate"
      >
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input
            v-model="createValues[field]"
            :data-testid="`create-${field}`"
            :placeholder="field === '阈值口径' ? '0.90 或 90%；留空将标记为无效口径' : ''"
            :required="field !== '阈值口径'"
          />
          <small v-if="meta.key === 'quality_rule' && field === '阈值口径'" class="threshold-hint" data-testid="create-threshold-hint">
            {{ QUALITY_RANGE_HINT }}
            <span :class="createThresholdPreview.error ? 'error-text' : 'pass-text'" data-testid="create-threshold-preview">
              原输入：{{ createValues[field] || '（空）' }}；有效阈值：{{ createThresholdPreview.effectiveText }}
            </span>
          </small>
        </label>
        <p v-if="createFormError" class="error-text" data-testid="create-form-error">{{ createFormError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <QualityRuleEditModal
      v-if="editingRule"
      :rule="editingRule"
      :meta="meta"
      @close="editingRule = null"
      @saved="handleQualitySaved"
    />
    <QualityTrialModal
      v-if="trialingRule"
      :rule="trialingRule"
      @close="trialingRule = null"
      @changed="reload"
      @navigate-report="navigateToReport"
    />
    <QualityRunModal
      v-if="runningRule"
      :rule="runningRule"
      @close="runningRule = null"
      @changed="reload"
      @navigate-report="navigateToReport"
    />
    <QualityReportDetailModal
      v-if="detailReportId !== null"
      :report-id="detailReportId"
      @close="closeReportDetail"
      @recomputed="reload"
    />

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  createEntry,
  createReportFromRun,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import QualityReportDetailModal from '@/components/QualityReportDetailModal.vue'
import QualityRuleEditModal from '@/components/QualityRuleEditModal.vue'
import QualityRunModal from '@/components/QualityRunModal.vue'
import QualityTrialModal from '@/components/QualityTrialModal.vue'
import type { EntryRow } from '@/data/types'
import { parseRate, QUALITY_RANGE_HINT } from '@/domain/quality'

const props = defineProps<{ moduleKey: string }>()
const route = useRoute()
const router = useRouter()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const createFormError = ref('')
const editingRule = ref<EntryRow | null>(null)
const trialingRule = ref<EntryRow | null>(null)
const runningRule = ref<EntryRow | null>(null)
const detailReportId = ref<number | null>(null)
const runReportIdInput = ref('')
const runReportMessage = ref('')

const isQualityModule = computed(() => meta.key === 'quality_rule' || meta.key === 'quality_result')
const createThresholdPreview = computed(() =>
  parseRate(createValues.value['阈值口径'] ?? '', '阈值口径'),
)

const stats = computed(() => {
  if (meta.key === 'quality_rule') {
    return [
      { label: meta.metrics[0], value: total.value },
      { label: meta.metrics[1], value: rows.value.filter((row) => row.status === '已启用').length },
      {
        label: meta.metrics[2],
        value: rows.value.reduce((sum, row) => sum + Number(row['今日命中'] || 0), 0),
      },
    ]
  }
  return [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
]
})
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

function openReportDetail(id: number) {
  detailReportId.value = id
  if (route.query.report !== String(id)) {
    void router.replace({ query: { ...route.query, report: String(id) } })
  }
}

async function navigateToReport(reportId: number) {
  editingRule.value = null
  trialingRule.value = null
  runningRule.value = null
  if (meta.key === 'quality_result') {
    openReportDetail(reportId)
    await reload()
  } else {
    await router.push({ path: '/quality_result', query: { report: String(reportId) } })
  }
}

async function generateRunReport() {
  const runId = Number(runReportIdInput.value)
  if (!runId) {
    runReportMessage.value = '请填写有效的执行轮 ID'
    return
  }
  runReportMessage.value = '正在归并同一执行轮的真实规则输出…'
  try {
    const response = await createReportFromRun(runId)
    if (!response.ok) throw new Error(response.message || '报告生成失败')
    runReportMessage.value = `已生成报告 #${response.report_id}`
    await reload()
    openReportDetail(Number(response.report_id))
  } catch (error) {
    runReportMessage.value = error instanceof Error ? error.message : '报告生成失败'
  }
}

async function handleQualitySaved() {
  await reload()
}

function applyReportQuery() {
  const report = Number(route.query.report)
  if (meta.key === 'quality_result' && Number.isFinite(report) && report > 0) {
    detailReportId.value = report
  } else if (meta.key === 'quality_result') {
    detailReportId.value = null
  }
}

function closeReportDetail() {
  detailReportId.value = null
  if (route.query.report) {
    void router.replace({ path: '/quality_result' })
  }
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  createFormError.value = ''
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  if (meta.key === 'quality_rule' && createThresholdPreview.value.error) {
    createFormError.value = createThresholdPreview.value.error
    return
  }
  creating.value = true
  createFormError.value = ''
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) {
      await reload()
      throw new Error(result.message)
    }
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(async () => {
  applyReportQuery()
  await reload()
})

watch(
  () => [props.moduleKey, route.query.report],
  () => {
    if (props.moduleKey === 'quality_result') applyReportQuery()
    else detailReportId.value = null
  },
)
</script>
