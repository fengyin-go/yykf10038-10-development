/** 撤疑送检交接联 API：同一盒样本只有一张交接联、一个负责交接方。 */

export type HandoverEvent = {
  event_id: number
  '时间': string
  '类型': string
  '办理人': string
  '说明': string
  '持盒方': string
  '交接状态': string
  '凭据编号': string
}

export type HandoverSlip = {
  id: number
  '交接联编号': string
  '关联观测ID': number | null
  '关联观测': string
  '样本ID': number | null
  '样本编号': string
  '样本盒号': string
  '交接场景': string
  '当前持盒方': string
  '负责交接方': string
  '交接状态': string
  '退回指示编号': string
  '退回指示状态': string
  '接收回执编号': string
  '接收回执状态': string
  '封条号': string
  '到站封条核对': string
  '到站核对时间': string
  '代存授权': string
  '下一程提盒凭据': string
  '保冷时限': string
  '备注说明': string
  pending: boolean
  abnormal: boolean
  events?: HandoverEvent[]
}

export type ReviewEvidence = {
  ok: boolean
  observation_id: number
  observation: Record<string, any>
  samples: Record<string, any>[]
  handover_slips: HandoverSlip[]
  current_holders: { 样本盒号: string; 当前持盒方: string; 交接状态: string }[]
  available_evidence: { 类型: string; 内容: string; 交接联编号: string }[]
  suspended_test_records: {
    样本ID: number
    样本编号: string
    样本盒号: string
    检测结果: string
    样本状态: string
    检测引用: string
    暂停原因: string
  }[]
  adoptable_test_record_ids: number[]
  review_ready: boolean
  blocking_reasons: string[]
  notice: string
}

export type SampleHandoverSummary = {
  ok: boolean
  sample_id: number
  sample: Record<string, any>
  observation: Record<string, any> | null
  handover: HandoverSlip | null
  current_holder: string
  status: string
  next_pickup_credential: Record<string, string> | null
  seal: Record<string, string>
  credentials: { 凭据类型: string; 凭据编号: string; 持有人: string; 状态: string }[]
  events: HandoverEvent[]
  citation_suspended: boolean
}

import { request } from './client'

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`交接联接口返回 ${response.status}`)
  return (await response.json()) as T
}

async function postJson<T>(path: string, body?: unknown): Promise<T> {
  const response = await request(path, {
    method: 'POST',
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  return (await response.json()) as T
}

export function loadHandovers(params: Record<string, string> = {}) {
  const query = new URLSearchParams(params).toString()
  return getJson<{ ok: boolean; items: HandoverSlip[]; total: number; statuses: string[] }>(
    `/api/handover?${query}`,
  )
}

export function loadSlip(slipId: number) {
  return getJson<{ ok: boolean; handover: HandoverSlip }>(`/api/handover/${slipId}`)
}

export function loadSlipEvents(slipId: number) {
  return getJson<{ ok: boolean; events: HandoverEvent[] }>(`/api/handover/${slipId}/events`)
}

export function loadSampleHandover(sampleId: number) {
  return getJson<SampleHandoverSummary>(`/api/handover/sample/${sampleId}`)
}

export function loadObservationHandovers(observationId: number) {
  return getJson<{ ok: boolean; items: HandoverSlip[]; total: number }>(
    `/api/handover/observation/${observationId}`,
  )
}

export function loadReviewEvidence(observationId: number) {
  return getJson<ReviewEvidence>(`/api/handover/observation/${observationId}/review-evidence`)
}

export function openHandover(params: Record<string, string>) {
  const query = new URLSearchParams(params).toString()
  return postJson<{ ok: boolean; message: string; entry: HandoverSlip | null }>(
    `/api/handover/open?${query}`,
  )
}

export function issueReturnInstruction(slipId: number) {
  return postJson<{ ok: boolean; message: string; entry: HandoverSlip }>(
    `/api/handover/${slipId}/return-instruction`,
  )
}

export function submitReceipt(slipId: number, receiptNo?: string) {
  const query = new URLSearchParams(receiptNo ? { receipt_no: receiptNo } : {}).toString()
  return postJson<{ ok: boolean; message: string; entry: HandoverSlip }>(
    `/api/handover/${slipId}/receipt?${query}`,
  )
}

export function takeLabCustody(slipId: number) {
  return postJson<{ ok: boolean; message: string; entry: HandoverSlip }>(
    `/api/handover/${slipId}/lab-custody`,
  )
}

export function signStationReturn(slipId: number, sealResult: string) {
  const query = new URLSearchParams({ seal_result: sealResult }).toString()
  return postJson<{ ok: boolean; message: string; entry: HandoverSlip }>(
    `/api/handover/${slipId}/station-return?${query}`,
  )
}

export function reviewViaSlip(slipId: number, remark?: string) {
  const query = new URLSearchParams(remark ? { remark } : {}).toString()
  return postJson<{ ok: boolean; message: string; entry: Record<string, any> | null }>(
    `/api/handover/${slipId}/review-confirm?${query}`,
  )
}
