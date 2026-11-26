/** 质量阈值的前端即时校验；后端仍会做最终归一化和审计快照。 */

export const QUALITY_RANGE_HINT =
  '接受的数值范围：0–1 的小数（如 0.90）或 0%–100% 的百分数（如 90%），包含边界；字段为空或不合法时不能按达标计。'

export type RateParseResult = {
  ratio: number | null
  error: string
  effectiveText: string
}

export function parseRate(raw: unknown, fieldName = '阈值口径'): RateParseResult {
  if (raw === null || raw === undefined || String(raw).trim() === '') {
    return {
      ratio: null,
      error: `${fieldName}为空：请填写 0.90 或 90%；空阈值不能按达标计。`,
      effectiveText: '无效阈值',
    }
  }

  if (typeof raw === 'number' && Number.isFinite(raw)) {
    if (raw >= 0 && raw <= 1) return success(raw)
    if (raw > 1 && raw <= 100) return success(raw / 100)
    return failure(`${fieldName}超出范围：有效范围为 0–1 或 0%–100%。`)
  }

  const text = String(raw).trim().replace('％', '%').replace('，', '.')
  const isPercent = text.endsWith('%')
  const numberText = isPercent ? text.slice(0, -1).trim() : text
  const value = Number(numberText)
  if (!Number.isFinite(value)) {
    return failure(`${fieldName}不合法：原值「${text}」无法解析，请填写 0.90 或 90%。`)
  }
  if (isPercent) {
    if (value < 0 || value > 100) return failure(`${fieldName}超出范围：百分数必须在 0%–100% 之间。`)
    return success(value / 100)
  }
  if (value >= 0 && value <= 1) return success(value)
  if (value > 1 && value <= 100) return success(value / 100)
  return failure(`${fieldName}超出范围：有效范围为 0–1 或 0%–100%。`)

  function success(ratio: number): RateParseResult {
    return { ratio, error: '', effectiveText: formatRate(ratio) }
  }
  function failure(error: string): RateParseResult {
    return { ratio: null, error, effectiveText: '无效阈值（不能按达标计）' }
  }
}

export function formatPercent(ratio: number | null | undefined): string {
  if (ratio === null || ratio === undefined) return '无效'
  const percent = ratio * 100
  return Number.isInteger(percent) ? `${percent}%` : `${percent.toFixed(2).replace(/0+$/, '').replace(/\.$/, '')}%`
}

export function formatRate(ratio: number | null | undefined): string {
  if (ratio === null || ratio === undefined) return '无效口径'
  return `${ratio.toFixed(2)}（${formatPercent(ratio)}）`
}

export function hitLabel(hit: boolean | null | undefined): string {
  if (hit === true) return '命中 / 不达标'
  if (hit === false) return '未命中 / 达标'
  return '检查无效 / 不达标（不能按达标计）'
}
