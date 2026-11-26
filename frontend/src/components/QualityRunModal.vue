<template>
  <div class="modal-backdrop" data-testid="run-modal" @click.self="$emit('close')">
    <div
      class="modal run-modal"
      role="dialog"
      aria-modal="true"
      :aria-label="`执行轮分批检查：${rule.规则名称}`"
    >
      <div class="modal-head">
        <h3>同一执行轮分批检查：{{ rule.规则名称 }}</h3>
        <button class="btn ghost" type="button" data-testid="close-run" @click="$emit('close')">关闭</button>
      </div>
      <p class="hint">
        可先检查前半段，再修改阈值并继续同一 <code>run_id</code>。每批保存各自阈值快照；
        0.90 下的 0.95 不命中，0.97 下的 0.95 命中，报告按真实输出归并为 1 次命中并保留两组口径。
      </p>

      <div class="threshold-line">
        <label>
          <span>当前规则阈值原输入</span>
          <input v-model="thresholdInput" data-testid="run-threshold-input" placeholder="0.90 或 90%" />
        </label>
        <button class="btn" type="button" data-testid="save-run-threshold" :disabled="savingThreshold" @click="saveThreshold">
          保存阈值修订
        </button>
        <div class="threshold-echo" data-testid="run-threshold-echo">
          原输入：{{ thresholdInput || '（空）' }}；有效阈值：{{ thresholdPreview.effectiveText }}
          <div v-if="thresholdPreview.error" class="error-text">{{ thresholdPreview.error }}</div>
        </div>
      </div>

      <div class="run-grid">
        <label class="create-field">
          <span>前半段记录（每行“标识=比例”，也可只填比例）</span>
          <textarea v-model="firstHalf" data-testid="run-first-values" rows="5" placeholder="R1=0.95"></textarea>
        </label>
        <label class="create-field">
          <span>后半段记录（修订到 0.97 后再执行）</span>
          <textarea v-model="secondHalf" data-testid="run-second-values" rows="5" placeholder="R2=0.95"></textarea>
        </label>
      </div>

      <div class="page-actions">
        <button class="btn primary" type="button" data-testid="start-first-half" :disabled="busy" @click="startFirstHalf">
          开始执行轮并检查前半段
        </button>
        <button class="btn" type="button" data-testid="continue-second-half" :disabled="!runId || busy" @click="continueSecondHalf(false)">
          继续后半段（不生成报告）
        </button>
        <button class="btn primary" type="button" data-testid="finish-and-report" :disabled="!runId || busy" @click="continueSecondHalf(true)">
          完成后半段并生成报告
        </button>
        <button class="btn ghost" type="button" data-testid="fill-cross-threshold-demo" @click="fillDemo">
          填入两条 0.95 示例
        </button>
      </div>

      <p v-if="error" class="error-text" data-testid="run-error">{{ error }}</p>
      <p v-if="message" class="ok-text" data-testid="run-message">{{ message }}</p>

      <section v-if="run" class="run-detail" data-testid="run-detail">
        <h4>执行轮 {{ run.run_no }}（{{ run.status }}）</h4>
        <p>
          run_id=<strong data-testid="run-id">{{ run.id }}</strong>；
          共 {{ run.total }} 条，命中 <strong data-testid="run-hit-count">{{ run.hit_count }}</strong>，
          无效 {{ run.invalid_count }}；混合口径：{{ run.mixed_threshold ? '是' : '否' }}
        </p>

        <div v-for="group in run.caliber_groups || []" :key="group.key" class="caliber-group" data-testid="caliber-group">
          <h5>口径：原输入「{{ group.threshold_input }}」/ 有效 {{ formatRate(group.effective_threshold) }}</h5>
          <p>批次：{{ (group.batch_nos || []).join('、') }}；总数 {{ group.total }}；命中 {{ group.hits }}</p>
        </div>

        <table class="data-table item-table">
          <thead>
            <tr><th>记录</th><th>实际值</th><th>采用阈值</th><th>批次</th><th>命中</th><th>判定理由</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in run.items || []" :key="item.id" :data-testid="`run-item-${item.id}`">
              <td>{{ item.record_label }}</td>
              <td>{{ item.actual_input }} → {{ item.actual_value }}</td>
              <td>{{ item.threshold_input }} / {{ Number(item.effective_threshold).toFixed(2) }}</td>
              <td>{{ item.batch_no }}</td>
              <td :class="item.hit === true ? 'hit-text' : item.hit === false ? 'pass-text' : 'invalid-text'">
                {{ hitLabel(item.hit) }}
              </td>
              <td>{{ item.reason }}</td>
            </tr>
          </tbody>
        </table>

        <button
          v-if="reportId"
          class="btn primary report-link"
          type="button"
          data-testid="run-view-report"
          @click="$emit('navigate-report', reportId)"
        >
          查看本轮报告 #{{ reportId }}
        </button>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

import {
  continueQualityRun,
  createReportFromRun,
  startQualityRun,
  updateEntry,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import { formatRate, hitLabel, parseRate } from '@/domain/quality'

const props = defineProps<{ rule: EntryRow }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'changed'): void
  (e: 'navigate-report', reportId: number): void
}>()

const thresholdInput = ref(String(props.rule['阈值口径'] ?? '0.90'))
const firstHalf = ref('R1=0.95')
const secondHalf = ref('R2=0.95')
const runId = ref<number | null>(null)
const run = ref<Record<string, any> | null>(null)
const reportId = ref<number | null>(null)
const busy = ref(false)
const savingThreshold = ref(false)
const error = ref('')
const message = ref('')

const thresholdPreview = computed(() => parseRate(thresholdInput.value))

function parseValues(text: string) {
  return text.split('\n').map((line) => line.trim()).filter(Boolean).map((line, index) => {
    const match = line.match(/^([^=,，\t]+)[=,，\t](.+)$/)
    if (match) return { record_label: match[1].trim(), value: match[2].trim() }
    return { record_label: `记录-${index + 1}`, value: line }
  })
}

function fillDemo() {
  firstHalf.value = 'R-0.95-前半轮=0.95'
  secondHalf.value = 'R-0.95-后半轮=0.95'
  thresholdInput.value = '0.90'
  message.value = '已填入示例：先以 0.90 检查第一条，保存阈值为 0.97 后继续第二条。'
}

async function saveThreshold() {
  savingThreshold.value = true
  error.value = ''
  try {
    const response = await updateEntry('quality_rule', Number(props.rule.id), {
      阈值口径: thresholdInput.value,
    })
    emit('changed')
    if (!response.ok) {
      error.value = response.message || '阈值不合法'
    } else {
      message.value = `阈值已保存：${thresholdPreview.value.effectiveText}`
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : '阈值保存失败'
  } finally {
    savingThreshold.value = false
  }
}

async function startFirstHalf() {
  busy.value = true
  error.value = ''
  reportId.value = null
  try {
    const response = await startQualityRun(Number(props.rule.id), {
      values: parseValues(firstHalf.value),
      complete: false,
      source: 'ui_first_half',
    })
    if (!response.ok) throw new Error(response.message || '执行轮启动失败')
    const current = response.run || response
    run.value = current
    runId.value = Number(current.id)
    message.value = `执行轮 ${current.run_no} 已建立，前半段检查已保存。现在可把阈值改为 0.97。`
    emit('changed')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '执行轮启动失败'
  } finally {
    busy.value = false
  }
}

async function continueSecondHalf(generateReport: boolean) {
  if (runId.value === null) return
  busy.value = true
  error.value = ''
  try {
    const response = await continueQualityRun(runId.value, {
      values: parseValues(secondHalf.value),
      complete: true,
      source: 'ui_second_half',
    })
    if (!response.ok) throw new Error(response.message || '继续检查失败')
    run.value = response.run || response
    message.value = '后半段已按当前阈值保存，前半段阈值快照未被改写。'
    emit('changed')
    if (generateReport) {
      const reportResponse = await createReportFromRun(runId.value)
      if (!reportResponse.ok) throw new Error(reportResponse.message || '报告生成失败')
      reportId.value = Number(reportResponse.report_id)
      message.value = `报告 #${reportId.value} 已生成，只归并执行轮 ${runId.value} 的真实输出。`
      emit('changed')
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : '继续检查失败'
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.run-modal { width: min(980px, 100%); }
.modal-head { display: flex; justify-content: space-between; align-items: center; }
.modal-head h3 { margin: 0; }
.hint { font-size: 13px; color: #475467; background: #eff6ff; border: 1px solid #bfdbfe; padding: 8px 10px; border-radius: 6px; line-height: 1.6; }
.threshold-line { display: grid; grid-template-columns: minmax(260px, 1fr) auto; gap: 10px; align-items: end; margin: 12px 0; }
.threshold-line label span { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.threshold-line input, textarea { width: 100%; border: 1px solid var(--border); border-radius: 6px; padding: 8px; font: inherit; }
.threshold-echo { grid-column: 1 / -1; font-size: 13px; }
.run-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.run-detail { margin-top: 16px; }
.caliber-group { border-left: 3px solid var(--brand); background: #f8fafc; padding: 8px 10px; margin: 8px 0; border-radius: 4px; }
.caliber-group h5, .caliber-group p { margin: 2px 0; font-size: 13px; }
.item-table { margin-top: 8px; }
.item-table td { font-size: 12px; vertical-align: top; }
.hit-text { color: #b42318; font-weight: 700; }
.pass-text { color: #067647; font-weight: 700; }
.invalid-text { color: #b54708; font-weight: 700; }
.ok-text { color: #067647; }
.report-link { margin-top: 10px; }
</style>
