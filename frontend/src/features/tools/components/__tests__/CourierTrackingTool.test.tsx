/**
 * CourierTrackingTool Component Tests
 * 测试快递查询工具组件
 */

vi.mock('@/lib/utils', () => ({
  cn: (...args: (string | undefined | false | null)[]) => args.filter(Boolean).join(' '),
}))

vi.mock('@/lib/date', () => ({
  formatDate: () => '2026-06-15',
}))

vi.mock('@/lib/api', () => ({
  resolveMediaUrl: (url: string) => `http://localhost${url}`,
}))

vi.mock('../../hooks/use-express-tasks', () => ({
  useExpressTasks: vi.fn(),
  useCreateExpressTask: vi.fn(),
  useExpressTaskDetail: vi.fn(),
}))

vi.mock('@/components/ui/dialog', () => ({
  Dialog: ({ open, children }: { open?: boolean; children: React.ReactNode }) =>
    open ? <div role="dialog">{children}</div> : null,
  DialogContent: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  DialogHeader: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  DialogTitle: ({ children }: { children: React.ReactNode }) => <h2>{children}</h2>,
  DialogDescription: ({ children }: { children: React.ReactNode }) => <p>{children}</p>,
}))

vi.mock('@/components/ui/button', () => ({
  Button: ({ children, ...props }: Record<string, unknown>) => <button {...props}>{children}</button>,
}))

vi.mock('@/components/ui/input', () => ({
  Input: (props: Record<string, unknown>) => <input {...props} />,
}))

vi.mock('@/components/ui/badge', () => ({
  Badge: ({ children, variant, className }: Record<string, unknown>) => <span className={className as string} data-variant={variant}>{children}</span>,
}))

vi.mock('@/components/ui/table', () => ({
  Table: ({ children }: { children: React.ReactNode }) => <table>{children}</table>,
  TableBody: ({ children }: { children: React.ReactNode }) => <tbody>{children}</tbody>,
  TableCell: ({ children, className, colSpan }: { children: React.ReactNode; className?: string; colSpan?: number }) => <td className={className} colSpan={colSpan}>{children}</td>,
  TableHead: ({ children, className }: { children: React.ReactNode; className?: string }) => <th className={className}>{children}</th>,
  TableHeader: ({ children }: { children: React.ReactNode }) => <thead>{children}</thead>,
  TableRow: ({ children }: { children: React.ReactNode }) => <tr>{children}</tr>,
}))

import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { CourierTrackingTool } from '../CourierTrackingTool'
import { useCreateExpressTask, useExpressTaskDetail, useExpressTasks } from '../../hooks/use-express-tasks'

const mockTasks = [
  {
    id: 1,
    title: '顺丰快递查询',
    carrier_type: 'sf',
    tracking_number: 'SF123456789',
    status: 'success',
    result_pdf: '/media/result.pdf',
    state_text: '已签收',
    latest_time: '2026-06-15 10:00:00',
    latest_context: '快件已签收，签收人：本人',
    track_count: 2,
    created_at: '2026-06-15T10:00:00Z',
  },
  {
    id: 2,
    title: 'EMS查询',
    carrier_type: 'ems',
    tracking_number: 'EM987654321',
    status: 'pending',
    result_pdf: null,
    state_text: '',
    latest_time: '',
    latest_context: '',
    track_count: 0,
    created_at: '2026-06-15T11:00:00Z',
  },
]

describe('CourierTrackingTool', () => {
  const mutate = vi.fn()

  beforeEach(() => {
    mutate.mockReset()
    vi.mocked(useCreateExpressTask).mockReturnValue({ mutate, isPending: false } as any)
    vi.mocked(useExpressTaskDetail).mockReturnValue({ data: undefined, isLoading: false } as any)
  })

  it('shows latest track text in the list', () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: mockTasks, isLoading: false } as any)
    render(<CourierTrackingTool />)
    expect(screen.getByText('快件已签收，签收人：本人')).toBeInTheDocument()
    expect(screen.getByText('2026-06-15 10:00:00')).toBeInTheDocument()
  })

  it('opens track dialog with timeline when clicking 查看轨迹', async () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: mockTasks, isLoading: false } as any)
    vi.mocked(useExpressTaskDetail).mockReturnValue({
      data: {
        ...mockTasks[0],
        tracks: [
          { time: '2026-06-15 10:00:00', context: '快件已签收，签收人：本人', location: '吉安市' },
          { time: '2026-06-14 09:00:00', context: '快件到达吉安', location: '吉安市' },
        ],
      },
      isLoading: false,
    } as any)
    render(<CourierTrackingTool />)

    await userEvent.click(screen.getByText('查看轨迹'))

    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByText('快件到达吉安')).toBeInTheDocument()
    expect(screen.getAllByText('吉安市').length).toBeGreaterThan(0)
  })

  it('renders page title and description', () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: [], isLoading: false } as any)
    render(<CourierTrackingTool />)
    expect(screen.getByText('快递查询')).toBeInTheDocument()
    expect(screen.getByText('查询法律文书快递状态')).toBeInTheDocument()
  })

  it('renders add button', () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: [], isLoading: false } as any)
    render(<CourierTrackingTool />)
    expect(screen.getByText('添加快递')).toBeInTheDocument()
  })

  it('renders empty state when no tasks', () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: [], isLoading: false } as any)
    render(<CourierTrackingTool />)
    expect(screen.getByText('暂无查询任务')).toBeInTheDocument()
  })

  it('renders task rows when data is available', () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: mockTasks, isLoading: false } as any)
    render(<CourierTrackingTool />)
    expect(screen.getByText('顺丰速运')).toBeInTheDocument()
    expect(screen.getByText('EMS')).toBeInTheDocument()
    expect(screen.getByText('SF123456789')).toBeInTheDocument()
  })

  it('renders status badges', () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: mockTasks, isLoading: false } as any)
    render(<CourierTrackingTool />)
    expect(screen.getByText('成功')).toBeInTheDocument()
    expect(screen.getByText('待处理')).toBeInTheDocument()
  })

  it('renders PDF link for tasks with result', () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: mockTasks, isLoading: false } as any)
    render(<CourierTrackingTool />)
    const pdfLink = screen.getByText('PDF')
    expect(pdfLink.closest('a')).toHaveAttribute('href', expect.stringContaining('/media/result.pdf'))
  })

  it('renders search input', () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: [], isLoading: false } as any)
    render(<CourierTrackingTool />)
    expect(screen.getByPlaceholderText('输入快递单号...')).toBeInTheDocument()
  })

  it('warns and does not submit when tracking number is empty', async () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: [], isLoading: false } as any)
    render(<CourierTrackingTool />)
    await userEvent.click(screen.getByText('查询'))
    expect(screen.getByText('请输入快递单号')).toBeInTheDocument()
    expect(mutate).not.toHaveBeenCalled()
  })

  it('submits tracking number when clicking 查询', async () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: [], isLoading: false } as any)
    render(<CourierTrackingTool />)
    await userEvent.type(screen.getByPlaceholderText('输入快递单号...'), '9841521162014')
    await userEvent.click(screen.getByText('查询'))
    expect(mutate).toHaveBeenCalledWith(
      { tracking_number: '9841521162014' },
      expect.objectContaining({ onSuccess: expect.any(Function), onError: expect.any(Function) }),
    )
  })

  it('submits on Enter key', async () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: [], isLoading: false } as any)
    render(<CourierTrackingTool />)
    await userEvent.type(screen.getByPlaceholderText('输入快递单号...'), '9841521162014{Enter}')
    expect(mutate).toHaveBeenCalledTimes(1)
  })

  it('clears input and shows hint after successful submit', async () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: [], isLoading: false } as any)
    mutate.mockImplementation((_body, options) => {
      options.onSuccess({ id: 9, title: 'EMS-9841521162014' })
    })
    render(<CourierTrackingTool />)
    const input = screen.getByPlaceholderText('输入快递单号...')
    await userEvent.type(input, '9841521162014')
    await userEvent.click(screen.getByText('查询'))
    expect(screen.getByText(/已提交查询：EMS-9841521162014/)).toBeInTheDocument()
    expect(input).toHaveValue('')
  })

  it('shows error message when submit fails', async () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: [], isLoading: false } as any)
    mutate.mockImplementation((_body, options) => {
      options.onError(new Error('EMS 单号格式错误：应为 13 位纯数字（如 1313351023914）。'))
    })
    render(<CourierTrackingTool />)
    await userEvent.type(screen.getByPlaceholderText('输入快递单号...'), '123')
    await userEvent.click(screen.getByText('查询'))
    expect(screen.getByText(/EMS 单号格式错误/)).toBeInTheDocument()
  })

  it('disables query button while submitting', () => {
    vi.mocked(useExpressTasks).mockReturnValue({ data: [], isLoading: false } as any)
    vi.mocked(useCreateExpressTask).mockReturnValue({ mutate, isPending: true } as any)
    render(<CourierTrackingTool />)
    expect(screen.getByText('提交中')).toBeDisabled()
  })
})
