<template>
  <section class="page handover-page">
    <header class="page-head">
      <div>
        <h2>撤疑送检交接联</h2>
        <p class="page-desc">
          一盒样本在任一时刻只有一个负责交接方；承运中、实验室已接管、已退回分别留痕。
        </p>
      </div>
      <div class="page-actions">
        <router-link class="btn ghost" to="/observation">返回物种观测</router-link>
      </div>
    </header>

    <div v-if="loading" class="loading">交接联加载中…</div>
    <div v-else-if="loadError" class="error-text">{{ loadError }}</div>

    <template v-else-if="slip">
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">交接联编号</span>
          <strong class="stat-value">{{ slip['交接联编号'] }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">样本盒号</span>
          <strong class="stat-value">{{ slip['样本盒号'] }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">当前负责交接方</span>
          <strong class="stat-value" data-testid="current-holder">{{ slip['负责交接方'] }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">交接状态</span>
          <strong class="stat-value" data-testid="handover-status">{{ slip['交接状态'] }}</strong>
        </article>
      </div>

      <section class="cross-section">
        <h3>送检记录核对</h3>
        <table class="data-table">
          <tbody>
            <tr><th>关联观测</th><td>{{ slip['关联观测'] }}</td></tr>
            <tr><th>样本编号</th><td>{{ slip['样本编号'] }}</td></tr>
            <tr><th>现场情况</th><td data-testid="scene">{{ slip['交接场景'] }}</td></tr>
            <tr><th>退回指示</th><td>{{ slip['退回指示编号'] || '未发出' }}（{{ slip['退回指示状态'] }}）</td></tr>
            <tr><th>接收回执</th><td>{{ slip['接收回执编号'] || '未提交' }}（{{ slip['接收回执状态'] }}）</td></tr>
            <tr><th>下一程提盒凭据</th><td data-testid="next-pickup">{{ slip['下一程提盒凭据'] }}</td></tr>
            <tr><th>封条</th><td>{{ slip['封条号'] }} / {{ slip['到站封条核对'] }}</td></tr>
            <tr><th>保冷时限</th><td>{{ slip['保冷时限'] }}</td></tr>
            <tr><th>备注</th><td>{{ slip['备注说明'] }}</td></tr>
          </tbody>
        </table>
      </section>

      <section class="cross-section">
        <h3>样本采集办理</h3>
        <div class="page-actions">
          <button
            class="btn"
            type="button"
            data-testid="issue-return"
            :disabled="busy || slip['交接状态'] === '已退回'"
            @click="doIssueReturn"
          >
            发出退回指示
          </button>
          <button
            class="btn"
            type="button"
            data-testid="submit-receipt"
            :disabled="busy || slip['交接状态'] === '已退回'"
            @click="doSubmitReceipt"
          >
            提交接收回执
          </button>
          <button
            class="btn primary"
            type="button"
            data-testid="lab-custody"
            :disabled="busy || slip['交接状态'] === '实验室已接管' || slip['交接状态'] === '已退回'"
            @click="doLabCustody"
          >
            实验室代存落签
          </button>
          <button
            class="btn primary"
            type="button"
            data-testid="station-return"
            :disabled="busy || slip['交接状态'] === '已退回'"
            @click="doStationReturn"
          >
            采集站签收退回
          </button>
        </div>
        <p v-if="actionMessage" class="action-message" data-testid="action-message">
          {{ actionMessage }}
        </p>
        <p v-if="actionError" class="error-text">{{ actionError }}</p>
      </section>

      <section class="cross-section">
        <h3>观测复核证据（暂停引用的检测记录不可采纳）</h3>
        <div v-if="evidence">
          <p data-testid="review-ready">
            复核可用性：{{ evidence.review_ready ? '证据齐备' : '证据不足' }}
          </p>
          <p v-if="evidence.blocking_reasons.length" class="error-text">
            {{ evidence.blocking_reasons.join('；') }}
          </p>
          <table class="data-table" v-if="evidence.suspended_test_records.length">
            <thead>
              <tr><th>样本编号</th><th>盒号</th><th>检测结果</th><th>检测引用</th><th>暂停原因</th></tr>
            </thead>
            <tbody>
              <tr
                v-for="record in evidence.suspended_test_records"
                :key="record['样本ID']"
                data-testid="suspended-record"
              >
                <td>{{ record['样本编号'] }}</td>
                <td>{{ record['样本盒号'] }}</td>
                <td>{{ record['检测结果'] }}</td>
                <td>{{ record['检测引用'] }}</td>
                <td>{{ record['暂停原因'] }}</td>
              </tr>
            </tbody>
          </table>
          <table class="data-table" v-if="evidence.available_evidence.length">
            <thead><tr><th>可用证据</th><th>内容</th><th>交接联</th></tr></thead>
            <tbody>
              <tr v-for="(item, index) in evidence.available_evidence" :key="index">
                <td>{{ item['类型'] }}</td>
                <td>{{ item['内容'] }}</td>
                <td>{{ item['交接联编号'] }}</td>
              </tr>
            </tbody>
          </table>
          <div class="page-actions">
            <button
              class="btn primary"
              type="button"
              data-testid="review-confirm"
              :disabled="busy || !evidence.review_ready"
              @click="doReviewConfirm"
            >
              复核确认
            </button>
          </div>
          <p class="page-desc">{{ evidence.notice }}</p>
        </div>
      </section>

      <section class="cross-section">
        <h3>签收历史（退回后仍可回查）</h3>
        <table class="data-table">
          <thead>
            <tr><th>时间</th><th>类型</th><th>办理人</th><th>说明</th><th>持盒方</th><th>凭据</th></tr>
          </thead>
          <tbody>
            <tr v-for="event in events" :key="event.event_id" :data-testid="`event-${event.event_id}`">
              <td>{{ event['时间'] }}</td>
              <td>{{ event['类型'] }}</td>
              <td>{{ event['办理人'] }}</td>
              <td>{{ event['说明'] }}</td>
              <td>{{ event['持盒方'] }}</td>
              <td>{{ event['凭据编号'] }}</td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>

    <div v-else class="empty-state">
      未找到交接联，请从样本送检记录或存疑观测的复核确认入口进入。
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  issueReturnInstruction,
  loadReviewEvidence,
  loadSlip,
  loadSlipEvents,
  submitReceipt,
  takeLabCustody,
  signStationReturn,
  reviewViaSlip,
} from '@/api/handover'
import type { HandoverEvent, HandoverSlip, ReviewEvidence } from '@/api/handover'

const props = defineProps<{ slipId: string }>()

const slip = ref<HandoverSlip | null>(null)
const events = ref<HandoverEvent[]>([])
const evidence = ref<ReviewEvidence | null>(null)
const loading = ref(true)
const busy = ref(false)
const loadError = ref('')
const actionMessage = ref('')
const actionError = ref('')

const slipNumber = computed(() => Number(props.slipId))

async function reload() {
  if (!Number.isFinite(slipNumber.value)) {
    loadError.value = '交接联编号无效'
    loading.value = false
    return
  }
  try {
    const result = await loadSlip(slipNumber.value)
    slip.value = result.handover
    events.value = (await loadSlipEvents(slipNumber.value)).events
    const observationId = Number(result.handover['关联观测ID'])
    evidence.value = observationId ? await loadReviewEvidence(observationId) : null
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '交接联读取失败'
  } finally {
    loading.value = false
  }
}

async function run(operation: () => Promise<{ ok: boolean; message: string }>) {
  busy.value = true
  actionError.value = ''
  actionMessage.value = ''
  try {
    const result = await operation()
    actionMessage.value = result.message
    if (!result.ok) actionError.value = result.message
    await reload()
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : '交接办理失败'
  } finally {
    busy.value = false
  }
}

function doIssueReturn() {
  void run(() => issueReturnInstruction(slipNumber.value))
}

function doSubmitReceipt() {
  void run(() => submitReceipt(slipNumber.value))
}

function doLabCustody() {
  void run(() => takeLabCustody(slipNumber.value))
}

function doStationReturn() {
  void run(() => signStationReturn(slipNumber.value, '一致'))
}

function doReviewConfirm() {
  void run(() => reviewViaSlip(slipNumber.value))
}

onMounted(reload)
</script>
