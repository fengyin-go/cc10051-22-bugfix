<template>
  <div class="modal-backdrop" data-testid="report-detail-modal" @click.self="$emit('close')">
    <div
      class="modal report-modal"
      role="dialog"
      aria-modal="true"
      :aria-label="`质量报告详情 #${reportId}`"
    >
      <div class="modal-head">
        <h3>质量报告详情 #{{ reportId }}</h3>
        <button class="btn ghost" type="button" data-testid="close-report-detail" @click="$emit('close')">关闭</button>
      </div>

      <p v-if="loading" data-testid="report-detail-loading">报告详情加载中…</p>
      <p v-if="error" class="error-text" data-testid="report-detail-error">{{ error }}</p>

      <template v-if="detail">
        <section class="summary-grid" data-testid="report-summary">
          <div><span>报告批次</span><strong data-testid="detail-report-batch">{{ detail.报告批次 }}</strong></div>
          <div><span>执行轮次</span><strong data-testid="detail-run-no">{{ detail.run_no || detail.执行轮次 || '未关联' }}</strong></div>
          <div><span>检查批次</span><strong data-testid="detail-batch-nos">{{ detail.检查批次 || (detail.check_batch_nos || []).join('、') || '未关联' }}</strong></div>
          <div><span>检查总数</span><strong>{{ detail.检查总数 }}</strong></div>
          <div><span>实际命中</span><strong class="hit-text" data-testid="detail-hit-count">{{ detail.命中数 }}</strong></div>
          <div><span>无效检查（不按达标计）</span><strong class="invalid-text" data-testid="detail-invalid-count">{{ detail.无效检查数 ?? detail.invalid_count_actual ?? 0 }}</strong></div>
          <div><span>达标数</span><strong class="pass-text" data-testid="detail-qualified-count">{{ detail.qualified_count ?? detail.score_detail?.qualified_count ?? '—' }}</strong></div>
          <div><span>评分结果/达标率</span><strong data-testid="detail-score">{{ detail.评分结果 }}</strong></div>
          <div><span>阈值原输入</span><strong data-testid="detail-threshold-input">{{ detail.阈值口径 || detail.threshold_input || '—' }}</strong></div>
          <div><span>实际生效口径</span><strong data-testid="detail-effective-threshold">{{ detail.有效阈值 || detail.threshold_snapshot?.effective_threshold_text || '—' }}</strong></div>
        </section>

        <p class="reproduce-note" data-testid="report-reproduce-note">
          {{ detail.归并说明 || detail.reproduction_note }}
        </p>
        <p class="adopted-note" data-testid="adopted-threshold-note">
          本轮采用阈值以各条真实规则输出保存的原输入、effective_threshold 和检查批次为准；
          最新规则后续修改不会覆盖原报告依据。
        </p>
        <p v-if="detail.detail_warning" class="warning-text" data-testid="report-detail-warning">
          {{ detail.detail_warning }}
        </p>
        <p v-if="recomputeMessage" class="ok-text" data-testid="recompute-message">{{ recomputeMessage }}</p>

        <div class="actions">
          <button class="btn primary" type="button" data-testid="recompute-report" :disabled="recomputing" @click="recompute">
            {{ recomputing ? '复算中…' : '按当时阈值重算' }}
          </button>
          <button v-if="detail.run_id" class="btn" type="button" data-testid="filter-all-batches" @click="activeBatchId = null">
            显示本轮全部批次
          </button>
        </div>

        <section v-if="(detail.caliber_groups || []).length" class="groups" data-testid="caliber-groups">
          <h4>口径分组（不把两种阈值伪造成同一结果）</h4>
          <article v-for="group in detail.caliber_groups" :key="group.key" class="group-card" data-testid="report-caliber-group">
            <header>
              <strong>原输入「{{ group.threshold_input }}」</strong>
              <span>有效阈值 {{ formatRate(group.effective_threshold) }}</span>
            </header>
            <p>批次：{{ (group.batch_nos || []).join('、') || '—' }}；检查 {{ group.total }}；命中 {{ group.hits }}；无效 {{ group.invalid_count }}</p>
          </article>
        </section>

        <section v-if="(detail.batches || []).length" class="batches" data-testid="report-batches">
          <h4>实际检查批次</h4>
          <div class="batch-buttons">
            <button
              v-for="batch in detail.batches"
              :key="batch.id"
              type="button"
              class="btn batch-button"
              :class="{ active: activeBatchId === batch.id }"
              :data-testid="`review-batch-${batch.id}`"
              @click="activeBatchId = batch.id"
            >
              {{ batch.batch_no }}｜{{ batch.有效阈值 }}｜命中 {{ batch.hit_count }}
            </button>
          </div>
        </section>

        <section class="items" data-testid="report-items">
          <h4>逐行规则输出与命中理由</h4>
          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr>
                  <th>记录</th><th>实际比例</th><th>原输入阈值</th><th>采用阈值</th>
                  <th>检查批次</th><th>是否命中</th><th>判定/复算解释</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in visibleItems" :key="item.id" :data-testid="`report-item-${item.id}`">
                  <td>{{ item.record_label || item.记录标识 }}</td>
                  <td>{{ item.actual_input ?? item.实际比例输入 }} → {{ item.actual_value ?? item.实际比例 }}</td>
                  <td data-testid="item-threshold-input">{{ item.threshold_input || item.阈值口径 }}</td>
                  <td data-testid="item-adopted-threshold">{{ Number(item.adopted_threshold ?? item.effective_threshold).toFixed(2) }}</td>
                  <td>
                    <button class="link" type="button" @click="activeBatchId = Number(item.batch_id)">
                      {{ item.batch_no }}
                    </button>
                  </td>
                  <td :class="hitClass(item.hit)" data-testid="item-hit">{{ hitLabel(item.hit) }}</td>
                  <td class="reason-cell" data-testid="item-reason">
                    {{ item.reason || item.判定说明 }}
                    <details v-if="item.original_reason || (item.revision_history || []).length">
                      <summary>原始判定与修订记录</summary>
                      <p>原始理由：{{ item.original_reason || item.原始判定理由 }}</p>
                      <p v-for="(rev, idx) in item.revision_history" :key="idx">
                        复算：{{ rev.previous_hit }} → {{ rev.recomputed_hit }}；{{ rev.recomputed_reason }}
                      </p>
                    </details>
                  </td>
                </tr>
                <tr v-if="!visibleItems.length">
                  <td colspan="7" class="empty-state">该报告未关联可复查的结构化规则输出。</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { getQualityReportDetail, recomputeQualityReport } from '@/api/backend-service'
import { formatRate, hitLabel } from '@/domain/quality'

const props = defineProps<{ reportId: number }>()
defineEmits<{ (e: 'close'): void; (e: 'recomputed'): void }>()

const detail = ref<Record<string, any> | null>(null)
const loading = ref(false)
const error = ref('')
const recomputing = ref(false)
const recomputeMessage = ref('')
const activeBatchId = ref<number | null>(null)

const visibleItems = computed<any[]>(() => {
  const items = detail.value?.items || []
  if (activeBatchId.value === null) return items
  return items.filter((item: any) => Number(item.batch_id) === activeBatchId.value)
})

function hitClass(hit: boolean | null | undefined) {
  if (hit === true) return 'hit-text'
  if (hit === false) return 'pass-text'
  return 'invalid-text'
}

async function load() {
  loading.value = true
  error.value = ''
  detail.value = null
  activeBatchId.value = null
  try {
    detail.value = await getQualityReportDetail(props.reportId)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '详情加载失败'
  } finally {
    loading.value = false
  }
}

async function recompute() {
  recomputing.value = true
  error.value = ''
  recomputeMessage.value = ''
  try {
    const response = await recomputeQualityReport(props.reportId)
    if (!response.ok) throw new Error(response.message || '重算失败')
    detail.value = response.report || await getQualityReportDetail(props.reportId)
    recomputeMessage.value = response.message || '已按当时阈值重算'
  } catch (e) {
    error.value = e instanceof Error ? e.message : '重算失败'
  } finally {
    recomputing.value = false
  }
}

watch(() => props.reportId, load, { immediate: true })
</script>

<style scoped>
.report-modal { width: min(1180px, 100%); }
.modal-head { display: flex; justify-content: space-between; align-items: center; }
.modal-head h3 { margin: 0; }
.summary-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin: 12px 0; }
.summary-grid div { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 10px; min-width: 0; }
.summary-grid span { display: block; color: var(--muted); font-size: 12px; }
.summary-grid strong { display: block; margin-top: 4px; overflow-wrap: anywhere; }
.reproduce-note { background: #ecfdf3; border: 1px solid #abefc6; color: #085d3a; border-radius: 6px; padding: 8px 10px; font-size: 13px; line-height: 1.6; }
.adopted-note { background: #eff6ff; border: 1px solid #bfdbfe; color: #1d4ed8; border-radius: 6px; padding: 8px 10px; font-size: 13px; line-height: 1.6; }
.warning-text { background: #fffaeb; border: 1px solid #fedf89; color: #93370d; border-radius: 6px; padding: 8px 10px; font-size: 13px; }
.actions { display: flex; gap: 8px; margin: 10px 0; }
.group-card { border: 1px solid var(--border); border-left: 3px solid var(--brand); border-radius: 6px; padding: 8px 10px; margin: 8px 0; background: #f8fafc; }
.group-card header { display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.group-card p { margin: 6px 0 0; font-size: 13px; }
.batch-buttons { display: flex; gap: 8px; flex-wrap: wrap; }
.batch-button.active { border-color: var(--brand); background: #eff6ff; color: var(--brand); font-weight: 700; }
.table-scroll { overflow-x: auto; }
.reason-cell { min-width: 280px; font-size: 12px; line-height: 1.5; }
.reason-cell details { margin-top: 4px; color: var(--muted); }
.hit-text { color: #b42318; font-weight: 700; }
.pass-text { color: #067647; font-weight: 700; }
.invalid-text { color: #b54708; font-weight: 700; }
.ok-text { color: #067647; }
</style>
