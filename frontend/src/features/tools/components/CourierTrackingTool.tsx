import { memo, useRef, useState } from 'react'
import { Search, Plus, FileText, Loader2, Truck } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { useCreateExpressTask, useExpressTaskDetail, useExpressTasks } from '../hooks/use-express-tasks'
import type { ExpressQueryTask } from '../api'
import { formatDate } from '@/lib/date'
import { resolveMediaUrl } from '@/lib/api'

const CARRIER_LABELS: Record<string, string> = {
  sf: '顺丰速运',
  ems: 'EMS',
  unknown: '未知',
}

const STATUS_LABELS: Record<string, string> = {
  pending: '待处理',
  ocr_parsing: 'OCR识别中',
  waiting_login: '等待登录',
  querying: '查询中',
  success: '成功',
  failed: '失败',
}

const STATUS_VARIANT: Record<string, 'default' | 'secondary' | 'outline' | 'destructive'> = {
  success: 'default',
  querying: 'secondary',
  pending: 'outline',
  failed: 'destructive',
}

function TrackDialog({
  taskId,
  open,
  onOpenChange,
}: {
  taskId: number | null
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const { data, isLoading } = useExpressTaskDetail(open ? taskId : null)
  const tracks = data?.tracks ?? []

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Truck className="size-4" />
            {data ? `${CARRIER_LABELS[data.carrier_type] ?? data.carrier_type} ${data.tracking_number}` : '快递轨迹'}
          </DialogTitle>
          <DialogDescription>
            {data ? `状态：${data.state_text || '-'} ｜ 共 ${data.track_count} 条轨迹` : '加载中…'}
          </DialogDescription>
        </DialogHeader>

        <div className="max-h-[60vh] overflow-y-auto pr-1">
          {isLoading ? (
            <div className="flex items-center gap-2 text-muted-foreground text-sm py-6">
              <Loader2 className="size-4 animate-spin" />加载轨迹…
            </div>
          ) : tracks.length === 0 ? (
            <p className="text-muted-foreground text-sm py-6">暂无轨迹</p>
          ) : (
            <ol className="space-y-4">
              {tracks.map((track, index) => (
                <li key={`${track.time}-${index}`} className="flex gap-3">
                  <div className="flex flex-col items-center pt-1.5">
                    <span
                      className={
                        index === 0
                          ? 'size-2.5 rounded-full bg-primary'
                          : 'size-2.5 rounded-full bg-muted-foreground/40'
                      }
                    />
                    {index < tracks.length - 1 && <span className="w-px flex-1 bg-border" />}
                  </div>
                  <div className="pb-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium">{track.time}</span>
                      {track.location && (
                        <Badge variant="outline" className="text-xs">{track.location}</Badge>
                      )}
                    </div>
                    <p className="text-muted-foreground text-sm mt-0.5">{track.context}</p>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}

const TaskRow = memo(function TaskRow({
  task,
  onViewTracks,
}: {
  task: ExpressQueryTask
  onViewTracks: (id: number) => void
}) {
  return (
    <TableRow>
      <TableCell className="text-muted-foreground text-sm">{task.id}</TableCell>
      <TableCell className="text-sm">{task.title || '-'}</TableCell>
      <TableCell className="text-sm">{CARRIER_LABELS[task.carrier_type] ?? task.carrier_type}</TableCell>
      <TableCell>
        <code className="text-xs bg-muted px-1.5 py-0.5 rounded">{task.tracking_number || '-'}</code>
      </TableCell>
      <TableCell>
        <Badge variant={STATUS_VARIANT[task.status] ?? 'outline'} className="text-xs">
          {STATUS_LABELS[task.status] ?? task.status}
        </Badge>
      </TableCell>
      <TableCell className="max-w-[320px]">
        {task.latest_context ? (
          <div className="text-xs">
            <span className="text-muted-foreground">{task.latest_time}</span>
            <p className="truncate" title={task.latest_context}>{task.latest_context}</p>
          </div>
        ) : (
          <span className="text-muted-foreground text-sm">-</span>
        )}
      </TableCell>
      <TableCell>
        <div className="flex items-center gap-3">
          {task.track_count > 0 && (
            <button
              type="button"
              className="text-primary hover:underline text-sm"
              onClick={() => onViewTracks(task.id)}
            >
              查看轨迹
            </button>
          )}
          {task.result_pdf && (
            <a
              href={resolveMediaUrl(task.result_pdf) ?? task.result_pdf}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-muted-foreground hover:text-primary hover:underline text-sm"
              onClick={(e) => e.stopPropagation()}
              title="下载轨迹 PDF"
            >
              <FileText className="size-4" />
              PDF
            </a>
          )}
          {task.track_count === 0 && !task.result_pdf && (
            <span className="text-muted-foreground text-sm">-</span>
          )}
        </div>
      </TableCell>
      <TableCell className="text-muted-foreground text-sm">{formatDate(task.created_at)}</TableCell>
    </TableRow>
  )
})

export function CourierTrackingTool() {
  const { data: tasks, isLoading } = useExpressTasks()
  const createTask = useCreateExpressTask()
  const [trackingNumber, setTrackingNumber] = useState('')
  const [message, setMessage] = useState<{ tone: 'error' | 'info'; text: string } | null>(null)
  const [detailTaskId, setDetailTaskId] = useState<number | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const handleQuery = () => {
    const value = trackingNumber.trim()
    if (!value) {
      setMessage({ tone: 'error', text: '请输入快递单号' })
      return
    }
    setMessage(null)
    createTask.mutate(
      { tracking_number: value },
      {
        onSuccess: (task) => {
          setMessage({ tone: 'info', text: `已提交查询：${task.title}，结果稍后刷新` })
          setTrackingNumber('')
        },
        onError: (error) => {
          setMessage({ tone: 'error', text: error.message || '提交查询失败' })
        },
      },
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold">快递查询</h1>
          <p className="text-muted-foreground text-sm mt-1">查询法律文书快递状态</p>
        </div>
        <Button
          size="sm"
          onClick={() => {
            inputRef.current?.focus()
            setMessage(null)
          }}
        >
          <Plus className="mr-1.5 size-4" />添加快递
        </Button>
      </div>

      <div className="flex gap-3">
        <div className="relative flex-1 max-w-md">
          <Search className="text-muted-foreground absolute left-3 top-1/2 size-4 -translate-y-1/2" />
          <Input
            ref={inputRef}
            type="text"
            placeholder="输入快递单号..."
            className="pl-9"
            value={trackingNumber}
            onChange={(e) => setTrackingNumber(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleQuery()
            }}
          />
        </div>
        <Button variant="outline" onClick={handleQuery} disabled={createTask.isPending}>
          {createTask.isPending ? (
            <>
              <Loader2 className="mr-1.5 size-4 animate-spin" />提交中
            </>
          ) : (
            '查询'
          )}
        </Button>
      </div>

      <p className="text-muted-foreground text-xs">
        自动识别承运商：13 位纯数字为 EMS，SF 开头为顺丰。已配置查询接口（快递鸟/快递100）时直接出结果；
        未配置时走官网页面，需在浏览器窗口完成扫码登录与安全验证。
      </p>

      {message && (
        <p
          className={
            message.tone === 'error'
              ? 'text-destructive text-sm'
              : 'text-muted-foreground text-sm'
          }
        >
          {message.text}
        </p>
      )}

      <div className="overflow-x-auto rounded-md border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-[60px]">ID</TableHead>
              <TableHead>任务名称</TableHead>
              <TableHead className="w-[100px]">承运商</TableHead>
              <TableHead>运单号</TableHead>
              <TableHead className="w-[80px]">状态</TableHead>
              <TableHead>最新轨迹</TableHead>
              <TableHead className="w-[150px]">结果</TableHead>
              <TableHead className="w-[160px]">创建时间</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading ? (
              Array.from({ length: 3 }).map((_, i) => (
                <TableRow key={i}>
                  {Array.from({ length: 8 }).map((_, j) => (
                    <TableCell key={j}><div className="bg-muted h-4 w-20 animate-pulse rounded" /></TableCell>
                  ))}
                </TableRow>
              ))
            ) : (tasks ?? []).length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} className="h-32 text-center text-muted-foreground">
                  暂无查询任务
                </TableCell>
              </TableRow>
            ) : (
              (tasks ?? []).map((item) => (
                <TaskRow key={item.id} task={item} onViewTracks={setDetailTaskId} />
              ))
            )}
          </TableBody>
        </Table>
      </div>

      <TrackDialog
        taskId={detailTaskId}
        open={detailTaskId !== null}
        onOpenChange={(open) => {
          if (!open) setDetailTaskId(null)
        }}
      />
    </div>
  )
}
