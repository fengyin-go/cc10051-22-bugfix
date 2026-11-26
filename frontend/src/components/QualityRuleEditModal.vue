<template>
  <div class="modal-backdrop" data-testid="edit-modal" @click.self="$emit('close')">
    <form
      class="modal quality-edit-modal"
      role="dialog"
      aria-modal="true"
      :aria-label="`编辑质量规则 #${rule.id}`"
      @submit.prevent="submit"
    >
      <h3>编辑质量规则 #{{ rule.id }}</h3>

      <label v-for="field in meta.fields" :key="field" class="create-field">
        <span>{{ field }}</span>
        <input
          v-model="form[field]"
          :data-testid="field === '阈值口径' ? 'edit-threshold-input' : `edit-${field}`"
          :placeholder="field === '阈值口径' ? '0.90 或 90%' : ''"
        />
        <small v-if="field === '阈值口径'" class="range-hint" data-testid="edit-threshold-range">
          {{ QUALITY_RANGE_HINT }}
        </small>
      </label>

      <section class="threshold-preview" data-testid="edit-threshold-preview">
        <div>
          <span>原输入</span>
          <strong data-testid="edit-threshold-original">{{ form['阈值口径'] || '（空）' }}</strong>
        </div>
        <div>
          <span>有效阈值</span>
          <strong data-testid="edit-threshold-effective" :class="preview.error ? 'invalid-text' : 'pass-text'">
            {{ preview.effectiveText }}
          </strong>
        </div>
      </section>
      <p v-if="preview.error" class="error-text" data-testid="edit-threshold-error">{{ preview.error }}</p>

      <section class="inline-trial" data-testid="edit-inline-trial">
        <label class="create-field">
          <span>用当前录入阈值试检同一条比例（可不保存规则）</span>
          <input v-model="trialValue" data-testid="edit-trial-value" placeholder="0.95" />
        </label>
        <button class="btn" type="button" data-testid="edit-trial-submit" :disabled="trialLoading" @click="trialDraft">
          {{ trialLoading ? '试检中…' : '试检' }}
        </button>
        <div v-if="trialResult" class="inline-result" :data-hit="String(trialResult.hit)" data-testid="edit-trial-result">
          <strong :class="hitClass(trialResult.hit)">{{ hitLabel(trialResult.hit) }}</strong>
          <p>{{ trialResult.reason || trialResult.message }}</p>
        </div>
      </section>

      <section v-if="history.length" class="history">
        <h4>阈值修订历史</h4>
        <ul>
          <li v-for="item in history" :key="item.version">
            v{{ item.version }}：原输入「{{ item.raw_threshold }}」→ 有效阈值
            {{ item.effective_threshold_text }}（{{ item.changed_at }}）
          </li>
        </ul>
      </section>

      <p v-if="error" class="error-text" data-testid="edit-request-error">{{ error }}</p>
      <div class="page-actions">
        <button class="btn" type="button" @click="$emit('close')">取消</button>
        <button class="btn primary" type="submit" data-testid="edit-submit" :disabled="saving">
          {{ saving ? '保存中…' : '保存修改' }}
        </button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'

import { trialQualityRule, updateEntry } from '@/api/backend-service'
import type { EntryRow, ModuleMeta } from '@/data/types'
import { hitLabel, parseRate, QUALITY_RANGE_HINT } from '@/domain/quality'

const props = defineProps<{ rule: EntryRow; meta: ModuleMeta }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'saved'): void }>()

const form = reactive<Record<string, string>>({})
for (const field of props.meta.fields) form[field] = String(props.rule[field] ?? '')
const saving = ref(false)
const error = ref('')
const trialValue = ref('0.95')
const trialLoading = ref(false)
const trialResult = ref<Record<string, any> | null>(null)
const preview = computed(() => parseRate(form['阈值口径']))
const history = computed<any[]>(() => {
  const raw = props.rule['阈值版本历史']
  return Array.isArray(raw) ? raw as unknown as any[] : []
})

function hitClass(hit: boolean | null | undefined) {
  if (hit === true) return 'hit-text'
  if (hit === false) return 'pass-text'
  return 'invalid-text'
}

async function trialDraft() {
  trialLoading.value = true
  trialResult.value = null
  try {
    trialResult.value = await trialQualityRule(Number(props.rule.id), {
      value: trialValue.value,
      threshold: form['阈值口径'],
      persist: false,
    })
  } finally {
    trialLoading.value = false
  }
}

async function submit() {
  if (preview.value.error) {
    error.value = preview.value.error
    return
  }
  saving.value = true
  error.value = ''
  try {
    const response = await updateEntry('quality_rule', Number(props.rule.id), { ...form })
    // 后端会持久化草稿态非法阈值并返回 ok=false + entry；此时仍刷新列表展示解释。
    await emit('saved')
    if (!response.ok) {
      error.value = response.message || '阈值校验未通过，已保留原输入但不能按达标启用'
      return
    }
    emit('close')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '保存失败'
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.quality-edit-modal { width: min(680px, 100%); }
.range-hint { display: block; color: #475467; line-height: 1.5; margin-top: 4px; }
.threshold-preview { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 12px 0; }
.threshold-preview div { border: 1px solid var(--border); background: #f8fafc; border-radius: 8px; padding: 10px; }
.threshold-preview span { display: block; color: var(--muted); font-size: 12px; }
.threshold-preview strong { display: block; margin-top: 4px; }
.history { border-top: 1px solid var(--border); padding-top: 10px; margin-top: 10px; }
.history h4 { margin: 0 0 6px; font-size: 14px; }
.history ul { margin: 0; padding-left: 18px; color: #475467; font-size: 12px; line-height: 1.7; }
.pass-text { color: #067647; }
.invalid-text { color: #b42318; }
.hit-text { color: #b42318; }
.inline-trial { border: 1px dashed var(--border); border-radius: 8px; padding: 10px; margin: 10px 0; }
.inline-trial .create-field { margin-bottom: 6px; }
.inline-result { margin-top: 8px; background: #f8fafc; border-radius: 6px; padding: 8px; }
.inline-result p { margin: 4px 0 0; font-size: 13px; line-height: 1.5; }
</style>
