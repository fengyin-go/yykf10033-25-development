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
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="startAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="actionDialog" class="modal-backdrop" data-testid="action-modal">
      <form class="modal" @submit.prevent="submitAction">
        <h3>{{ actionDialog.action }} · 第 {{ actionDialog.rowId }} 条</h3>
        <p class="page-desc">{{ actionDialog.hint }}</p>
        <label v-for="field in actionDialog.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="actionValues[field]" :data-testid="`action-input-${field}`" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="actionDialog = null">取消</button>
          <button class="btn primary" data-testid="submit-action" type="submit" :disabled="acting">
            {{ acting ? '提交中…' : '确认' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 跨模块联动展示 -->
    <section v-if="crossFlowData.tips.length" class="cross-module-section">
      <h3>跨模块联动</h3>
      <div class="cross-module-hint">
        <p v-for="tip in crossFlowData.tips" :key="tip.id" class="flow-tip">
          <span class="flow-arrow">{{ crossFlowData.fromLabel }}</span>
          <span class="flow-label">{{ tip.label }}</span>
          <span class="flow-count">已触发{{ tip.count }}条关联数据</span>
        </p>
      </div>
      <div class="cross-module-grid">
        <article
          v-for="target in crossFlowData.targets"
          :key="target.key"
          class="cross-card"
          :class="{ active: target.count > 0 }"
        >
          <span class="cross-name">{{ target.name }}</span>
          <strong class="cross-value">{{ target.count }}条</strong>
          <small class="cross-desc">{{ target.desc }}</small>
        </article>
      </div>
    </section>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  loadOverview,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

// 跨模块联动关系映射
const CROSS_FLOW_MAP: Record<string, { label: string; targets: Array<{ key: string; name: string; desc: string }> }> = {
  application: {
    label: '受理申请后自动创建风评草稿',
    targets: [{ key: 'risk_assess', name: '风险评估', desc: '受理后自动生成风险评估草稿' }],
  },
  risk_assess: {
    label: '复核通过后自动创建审批流程',
    targets: [{ key: 'approval', name: '审批流程', desc: '风评通过后创建审批流程' }],
  },
  approval: {
    label: '审批通过后发约；缺产权证明转入待补证',
    targets: [
      { key: 'contract', name: '合同签订', desc: '有有效产权核验或无抵押案才发约' },
      { key: 'collateral', name: '抵押物管理', desc: '需要抵押时关联抵押物' },
      { key: 'property_verify', name: '产权核验', desc: '缺产权证明时生成待核验入口' },
      { key: 'document_intake', name: '收件待办', desc: '抵押登记人或原受理经办可领取' },
    ],
  },
  property_verify: {
    label: '确权结论回写原审批待办',
    targets: [
      { key: 'approval', name: '审批流程', desc: '审批同步开放发约' },
      { key: 'contract', name: '合同签订', desc: '核验通过后由审批发约' },
    ],
  },
  contract: {
    label: '合同生效后生成还款计划',
    targets: [{ key: 'repayment', name: '还款记录', desc: '合同生效后生成12期还款计划' }],
  },
  repayment: {
    label: '逾期后触发催收管理',
    targets: [{ key: 'collection', name: '催收管理', desc: '还款逾期自动创建催收单' }],
  },
  review_report: {
    label: '审核通过后联动报表逾期率',
    targets: [{ key: 'report', name: '报表统计', desc: '贷后检查联动逾期率更新' }],
  },
}

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

// 跨模块联动数据
const crossFlowData = computed(() => {
  const flow = CROSS_FLOW_MAP[props.moduleKey]
  if (!flow) return { tips: [], targets: [], fromLabel: '' }
  const fromLabel = `${meta.name} → ${flow.label}`
  return {
    fromLabel,
    tips: [
      {
        id: 1,
        label: flow.label,
        count: rows.value.filter((row) => {
          const triggers: Record<string, string> = {
            application: '受理中',
            risk_assess: '已复核',
            approval: '已通过',
            contract: '已生效',
            repayment: '逾期中',
            review_report: '已审核',
            property_verify: '已核验',
          }
          return row.status === (triggers[props.moduleKey] || '')
        }).length,
      },
    ],
    targets: flow.targets.map((t) => ({
      ...t,
      count: 0, // 实际数量需通过API查询
    })),
  }
})

function resetFilters() {
  filters.value = {}
  void reload()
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
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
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

async function runAction(
  action: string,
  row: EntryRow,
  values: Record<string, string> = {},
): Promise<boolean> {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action, values)
    if (!result.ok) throw new Error(result.message)
    await reload()
    return true
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
    return false
  }
}

// 需要补充信息的动作（领件人、产权证号、车辆识别代号等）先弹窗再提交。
const ACTION_INPUTS: Record<string, { fields: string[]; hint: string }> = {
  '领取收件': {
    fields: ['领取人'],
    hint: '仅抵押登记人或原受理经办可领取；只收到押品照片时产权证明仍待补交。',
  },
  '登记收件': {
    fields: ['材料', '产权证号', '车辆识别代号'],
    hint: '产权证明送达后才可登记收件，产权证号必须对应本案实际车辆。',
  },
  '退回材料': { fields: ['原因'], hint: '说明材料退回原因。' },
  '核验产权': {
    fields: ['核验人', '产权证号', '车辆识别代号'],
    hint: '核验本案实际车辆产权，结论回写原审批待办后才开放发约。',
  },
  '退回补证': { fields: ['原因'], hint: '说明缺证原因，退回后审批保持待补证。' },
}
const actionDialog = ref<{ action: string; rowId: number; fields: string[]; hint: string } | null>(null)
const actionValues = ref<Record<string, string>>({})
const acting = ref(false)

function startAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  const spec = ACTION_INPUTS[action]
  if (!spec) {
    void runAction(action, row)
    return
  }
  actionValues.value = Object.fromEntries(
    spec.fields.map((field) => [field, field === '车辆识别代号' ? String(row['车辆识别代号'] ?? '') : '']),
  )
  actionDialog.value = { action, rowId: Number(row.id), ...spec }
}

async function submitAction() {
  if (!actionDialog.value) return
  acting.value = true
  const { action, rowId } = actionDialog.value
  try {
    const ok = await runAction(action, { id: rowId } as EntryRow, { ...actionValues.value })
    // 失败时保留弹窗和已填内容，方便改正产权证号后重试。
    if (ok) actionDialog.value = null
  } finally {
    acting.value = false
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

onMounted(reload)
</script>
