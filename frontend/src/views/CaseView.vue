<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h2>案件视图</h2>
        <p class="page-desc">按案件编号或申请 ID 查看同一份案件的产权、收件、审批和发约进展。</p>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="load">
      <label class="filter-item">
        <span>案件编号 / 申请 ID</span>
        <input v-model="refInput" data-testid="case-ref" placeholder="如 CASE-0008 或 8" />
      </label>
      <button class="btn primary" data-testid="case-query" type="submit">查看案件</button>
    </form>

    <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>

    <template v-if="caseData">
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">案件编号</span>
          <strong class="stat-value">{{ caseData['案件编号'] }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">申请人</span>
          <strong class="stat-value">{{ caseData['申请人'] }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">抵押方式</span>
          <strong class="stat-value">{{ caseData['抵押方式'] || '—' }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">发约状态</span>
          <strong class="stat-value">{{ caseData['发约状态'] || '—' }}</strong>
        </article>
      </div>

      <table class="data-table">
        <tbody>
          <tr><th>审批状态</th><td data-testid="case-approval">{{ caseData['审批状态'] || '—' }}</td></tr>
          <tr><th>缺证原因</th><td data-testid="case-reason">{{ caseData['缺证原因'] || '—' }}</td></tr>
          <tr><th>确权结论</th><td>{{ caseData['确权结论'] || '—' }}</td></tr>
          <tr><th>产权证号</th><td>{{ caseData['产权证号'] || '—' }}</td></tr>
          <tr><th>车辆识别代号</th><td>{{ caseData['车辆识别代号'] || '—' }}</td></tr>
          <tr><th>收件待办 / 可领取人</th><td>{{ caseData['收件待办'] ?? '—' }} / {{ caseData['可领取人'] || '—' }}</td></tr>
          <tr><th>领取人 / 收件状态</th><td>{{ caseData['领取人'] || '—' }} / {{ caseData['收件状态'] || '—' }}</td></tr>
          <tr><th>核验结果</th><td>{{ caseData['核验结果'] || '—' }}</td></tr>
          <tr><th>关联合同</th><td>{{ contractLabels }}</td></tr>
        </tbody>
      </table>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { fetchJson } from '@/api/client'

type CaseView = Record<string, unknown> & {
  关联合同?: { 合同编号?: string; 借款金额?: number; status?: string }[]
}

const route = useRoute()
const router = useRouter()
const refInput = ref(String(route.params.ref ?? ''))
const caseData = ref<CaseView | null>(null)
const errorMessage = ref('')

const contractLabels = computed(() => {
  const rows = caseData.value?.['关联合同'] ?? []
  if (!rows.length) return '—'
  return rows.map((row) => `${row.合同编号}（${row.status}，${row.借款金额}）`).join('；')
})

async function load() {
  errorMessage.value = ''
  caseData.value = null
  const ref = refInput.value.trim()
  if (!ref) return
  try {
    caseData.value = await fetchJson<CaseView>(`/api/cases/${encodeURIComponent(ref)}`)
    void router.replace(`/case/${encodeURIComponent(ref)}`)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '案件读取失败'
  }
}

onMounted(() => {
  if (refInput.value) void load()
})
</script>
