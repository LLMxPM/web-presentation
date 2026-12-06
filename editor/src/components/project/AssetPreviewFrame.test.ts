/**
 * 文件功能：验证 Runtime 资源预览创建与背景模式查询参数传递。
 */
import { defineComponent, h } from 'vue'
import { fireEvent, render, screen, waitFor } from '@testing-library/vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AssetPreviewFrame from './AssetPreviewFrame.vue'

const { createAssetPreviewArtifactMock, releasePreviewArtifactMock } = vi.hoisted(() => ({
  createAssetPreviewArtifactMock: vi.fn(),
  releasePreviewArtifactMock: vi.fn(),
}))

vi.mock('@/api/preview', () => ({
  createAssetPreviewArtifact: (...args: unknown[]) => createAssetPreviewArtifactMock(...args),
  releasePreviewArtifact: (...args: unknown[]) => releasePreviewArtifactMock(...args),
}))

describe('AssetPreviewFrame', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    createAssetPreviewArtifactMock.mockResolvedValue({
      artifact_id: 'artifact-1',
      preview_url: 'http://localhost:4173/__asset-preview?artifact_id=artifact-1',
    })
    releasePreviewArtifactMock.mockResolvedValue({
      artifact_id: 'artifact-1',
      released_binding_count: 1,
      artifact_deleted: true,
    })
  })

  it('应复用预览 artifact，并通过 iframe 查询参数切换背景', async () => {
    render(AssetPreviewFrame, {
      props: {
        workspaceId: 7,
        asset: {
          id: 3,
          name: 'white_logo',
          file_hash: 'hash-white-logo',
        },
      },
      global: {
        stubs: {
          RuntimePreviewFrame: defineComponent({
            name: 'RuntimePreviewFrame',
            props: {
              frameUrl: String,
            },
            setup(props) {
              return () => h('div', {
                'data-testid': 'runtime-preview-frame',
                'data-frame-url': props.frameUrl,
              })
            },
          }),
        },
      },
    })

    await waitFor(() => {
      expect(createAssetPreviewArtifactMock).toHaveBeenCalledTimes(1)
      expect(screen.getByTestId('runtime-preview-frame').getAttribute('data-frame-url')).toContain('preview_background=checker')
    })

    await fireEvent.click(screen.getByRole('radio', { name: '深色' }))
    expect(screen.getByTestId('runtime-preview-frame').getAttribute('data-frame-url')).toContain('preview_background=dark')
    expect(createAssetPreviewArtifactMock).toHaveBeenCalledTimes(1)
  })

  it('切换资源、暂停与卸载时应自动释放旧预览 artifact', async () => {
    createAssetPreviewArtifactMock
      .mockResolvedValueOnce({
        artifact_id: 'artifact-old',
        preview_url: 'http://localhost:4173/__asset-preview?artifact_id=artifact-old',
      })
      .mockResolvedValueOnce({
        artifact_id: 'artifact-new',
        preview_url: 'http://localhost:4173/__asset-preview?artifact_id=artifact-new',
      })

    const { rerender, unmount } = render(AssetPreviewFrame, {
      props: {
        workspaceId: 7,
        asset: { id: 3, name: 'model_a', file_hash: 'hash-a' },
        paused: false,
      },
      global: {
        stubs: {
          RuntimePreviewFrame: defineComponent({
            name: 'RuntimePreviewFrame',
            props: { frameUrl: String },
            setup(props) {
              return () => h('div', { 'data-testid': 'runtime-preview-frame', 'data-frame-url': props.frameUrl })
            },
          }),
        },
      },
    })

    await waitFor(() => {
      expect(createAssetPreviewArtifactMock).toHaveBeenCalledTimes(1)
    })

    await rerender({
      workspaceId: 7,
      asset: { id: 4, name: 'model_b', file_hash: 'hash-b' },
      paused: false,
    })

    await waitFor(() => {
      expect(releasePreviewArtifactMock).toHaveBeenCalledWith('artifact-old')
      expect(createAssetPreviewArtifactMock).toHaveBeenCalledTimes(2)
    })

    await rerender({
      workspaceId: 7,
      asset: { id: 4, name: 'model_b', file_hash: 'hash-b' },
      paused: true,
    })

    await waitFor(() => {
      expect(releasePreviewArtifactMock).toHaveBeenCalledWith('artifact-new')
      expect(screen.getByText('当前预览已释放')).toBeInTheDocument()
      expect(screen.queryByTestId('runtime-preview-frame')).toBeNull()
    })

    unmount()
  })

  it('创建预览请求迟到返回时若已暂停则立即释放迟到 artifact', async () => {
    let resolvePending!: (value: { artifact_id: string; preview_url: string }) => void
    createAssetPreviewArtifactMock.mockImplementationOnce(
      () => new Promise(resolve => {
        resolvePending = resolve
      }),
    )

    const { rerender } = render(AssetPreviewFrame, {
      props: {
        workspaceId: 7,
        asset: { id: 5, name: 'late_model', file_hash: 'hash-late' },
        paused: false,
      },
      global: {
        stubs: {
          RuntimePreviewFrame: true,
        },
      },
    })

    await waitFor(() => {
      expect(createAssetPreviewArtifactMock).toHaveBeenCalledTimes(1)
    })

    await rerender({
      workspaceId: 7,
      asset: { id: 5, name: 'late_model', file_hash: 'hash-late' },
      paused: true,
    })

    resolvePending({
      artifact_id: 'artifact-late',
      preview_url: 'http://localhost:4173/__asset-preview?artifact_id=artifact-late',
    })

    await waitFor(() => {
      expect(releasePreviewArtifactMock).toHaveBeenCalledWith('artifact-late')
    })
  })
})
