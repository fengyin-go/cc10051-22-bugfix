<template>
  <div class="modal-backdrop" data-testid="trial-modal" @click.self="$emit('close')">
    <form
      class="modal quality-modal"
      role="dialog"
      aria-modal="true"
      :aria-label="`阈值试检：${rule.规则名称}`"
      @submit.prevent="submitTrial"
    >
      <div class="modal-head">
        <h3>阈值试检：{{ rule.规则名称 }}</h3>
        <button class="btn ghost" type="button" data-testid="close-trial" @click="$emit('close')">关闭</button>
      </div>

      <section class="snapshot-grid" data-testid="trial-threshold-snapshot">
        <div>
          <span>阈值原输入</span>
          <strong data-testid="trial-original-threshold">{{ rule.阈值口径 || '（空）' }}</strong>
        </div>
        <div>
          <span>有效阈值</span>
          <strong data-testid="trial-effective-threshold">
            {{ rule.effective_threshold_text || rule.有效阈值 || thresholdPreview.effectiveText }}
          </strong>
        </div>
      </section>
      <p class="range-hint" data-testid="trial-range-hint">{{ QUALITY_RANGE_HINT }}</p>
      <p v-if="thresholdPreview.error" class="error-text" data-testid="trial-threshold-error">
        {{ thresholdPreview.error }}
      </p>

      <label class="create-field">
        <span>记录标识（可选）</span>
        <input v-model="recordLabel" data-testid="trial-record-label" placeholder="例如 R-095-1" />
      </label>
      <label class="create-field">
        <span>同一条记录的实际比例</span>
        <input
          v-model="actualValue"
          data-testid="trial-value"
          placeholder="输入 0.95 或 95%"
          inputmode="decimal"
        />
      </label>

      <div class="page-actions">
        <button class="btn primary" type="submit" data-testid="trial-submit" :disabled="loading">
          {{ loading ? '试检中…' : '试检' }}
        </button>
        <button
          v-if="result?.batch_id"
          class="btn"
          type="button"
          data-testid="trial-create-report"
          @click="createReport"
        >
          生成报告
        </button>
        <button
          v-if="createdReportId"
          class="btn primary"
          type="button"
          data-testid="trial-view-report"
          @click="$emit('navigate-report', createdReportId)"
        >
          查看报告 #{{ createdReportId }}
        </button>
      </div>

      <div v-if="error" class="error-text" data-testid="trial-request-error">{{ error }}</div>

      <section v-if="result" class="result-card" :data-hit="String(result.hit)" data-testid="trial-result">
        <h4>试检回显</h4>
        <dl>
          <div><dt>原输入</dt><dd data-testid="result-threshold-input">{{ result.threshold_input ?? result.阈值口径 ?? rule.阈值口径 }}</dd></div>
          <div><dt>有效阈值</dt><dd data-testid="result-effective-threshold">{{ result.effective_threshold != null ? Number(result.effective_threshold).toFixed(2) : '无效' }}</dd></div>
          <div><dt>实际值</dt><dd>{{ result.actual_input ?? actualValue }} → {{ result.actual_value ?? result.value ?? '无法解析' }}</dd></div>
          <div><dt>命中口径</dt><dd :class="hitClass">{{ hitLabel(result.hit) }}</dd></div>
          <div v-if="result.batch_no || result.check_batch_no"><dt>检查批次</dt><dd data-testid="result-batch-no">{{ result.batch_no || result.check_batch_no }}</dd></div>
        </dl>
        <p class="reason" data-testid="trial-reason">{{ result.reason || result.explanation || result.message }}</p>
      </section>
    </form>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

import { createReportFromBatch, trialQualityRule } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import { hitLabel, parseRate, QUALITY_RANGE_HINT } from '@/domain/quality'

const props = defineProps<{ rule: EntryRow }>()
defineEmits<{
  (e: 'close'): void
  (e: 'changed'): void
  (e: 'navigate-report', reportId: number): void
}>()

const actualValue = ref('0.95')
const recordLabel = ref('试检记录')
const loading = ref(false)
const error = ref('')
const result = ref<Record<string, any> | null>(null)
const createdReportId = ref<number | null>(null)

const thresholdPreview = computed(() => parseRate(props.rule['阈值口径']))
const hitClass = computed(() => {
  if (result.value?.hit === true) return 'hit-text'
  if (result.value?.hit === false) return 'pass-text'
  return 'invalid-text'
})

async function submitTrial() {
  loading.value = true
  error.value = ''
  createdReportId.value = null
  try {
    result.value = await trialQualityRule(Number(props.rule.id), {
      value: actualValue.value,
      record_label: recordLabel.value || '试检记录',
      persist: true,
    })
  } catch (e) {
    error.value = e instanceof Error ? e.message : '试检请求失败'
  } finally {
    loading.value = false
  }
}

async function createReport() {
  if (!result.value?.batch_id) return
  error.value = ''
  const response = await createReportFromBatch(Number(result.value.batch_id))
  if (!response.ok) {
    error.value = response.message || '报告生成失败'
    return
  }
  createdReportId.value = Number(response.report_id)
}
</script>

<style scoped>
.quality-modal { width: min(760px, 100%); }
.modal-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.modal-head h3 { margin: 0; }
.snapshot-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 12px 0; }
.snapshot-grid div { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 10px; }
.snapshot-grid span, .snapshot-grid strong { display: block; }
.snapshot-grid span { color: var(--muted); font-size: 12px; margin-bottom: 4px; }
.range-hint { font-size: 12px; color: #475467; background: #eff6ff; border: 1px solid #bfdbfe; padding: 8px 10px; border-radius: 6px; }
.result-card { margin-top: 14px; border: 1px solid var(--border); border-radius: 8px; padding: 12px; background: #fcfcfd; }
.result-card dl { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 16px; margin: 0; }
.result-card dt { font-size: 12px; color: var(--muted); }
.result-card dd { margin: 2px 0 0; font-size: 13px; }
.reason { margin-bottom: 0; line-height: 1.6; }
.hit-text { color: #b42318; font-weight: 700; }
.pass-text { color: #067647; font-weight: 700; }
.invalid-text { color: #b54708; font-weight: 700; }
</style>
