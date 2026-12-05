/**
 * useExpressTasks Hook
 * 快递查询任务列表 / 创建快递查询任务
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  expressQueryApi,
  type ExpressQueryCreateInput,
  type ExpressQueryTask,
} from '../api'

/** 从后端错误响应里取中文提示（Django Ninja 返回 {code, message, error}）。
 *
 * ky 已把响应体解析进 HTTPError.data；优先用它，读不到再 clone 原始 response。
 */
async function toFriendlyError(error: unknown): Promise<Error> {
  const data = (error as { data?: unknown } | null)?.data
  if (data && typeof data === 'object') {
    const body = data as { message?: string; detail?: string }
    const text = body.message || body.detail
    if (text) return new Error(text)
  }

  const response = (error as { response?: Response } | null)?.response
  if (response) {
    try {
      const body = (await response.clone().json()) as { message?: string; detail?: string }
      const text = body.message || body.detail
      if (text) return new Error(text)
    } catch {
      // 响应体不是 JSON，退回原始错误
    }
  }
  return error instanceof Error ? error : new Error('提交查询失败')
}

export function useExpressTasks() {
  return useQuery({
    queryKey: ['express-tasks'],
    queryFn: () => expressQueryApi.list(),
    staleTime: 60 * 1000,
  })
}

/** 单个任务的完整轨迹（传 null 时不请求） */
export function useExpressTaskDetail(taskId: number | null) {
  return useQuery({
    queryKey: ['express-task-detail', taskId],
    queryFn: () => expressQueryApi.detail(taskId as number),
    enabled: taskId !== null,
    staleTime: 5 * 60 * 1000,
  })
}

export function useCreateExpressTask() {
  const queryClient = useQueryClient()
  return useMutation<ExpressQueryTask, Error, ExpressQueryCreateInput>({
    mutationFn: async (body) => {
      try {
        return await expressQueryApi.create(body)
      } catch (error) {
        throw await toFriendlyError(error)
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['express-tasks'] })
    },
  })
}

export default useExpressTasks
