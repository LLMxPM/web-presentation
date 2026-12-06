<!-- 文件功能：封装工作空间资源的 Runtime iframe 预览、背景切换、加载态与错误态展示。 -->
<template>
  <section class="relative flex h-full min-h-0 flex-col overflow-hidden rounded-xl border border-border bg-surface">
    <AssetPreviewBackgroundControl
      v-if="asset"
      v-model="previewBackground"
      class="absolute right-3 top-3 z-10 w-[148px] shadow-sm"
    />
    <div v-if="paused" class="flex min-h-0 flex-1 items-center justify-center p-6 text-center">
      <div class="max-w-sm">
        <p class="text-sm font-bold text-text-secondary">当前预览已释放</p>
        <p class="mt-2 text-xs leading-6 text-text-muted">已解除当前预览快照对资源的临时占用，可直接删除或重新生成预览。</p>
        <UiButton class="mt-3" size="sm" @click="emit('resume')">重新生成预览</UiButton>
      </div>
    </div>
    <div v-else-if="loading" class="flex min-h-0 flex-1 items-center justify-center text-sm font-semibold text-text-disabled">
      正在创建资源预览...
    </div>
    <div v-else-if="errorMessage" class="flex min-h-0 flex-1 items-center justify-center p-6 text-center">
      <div class="max-w-sm">
        <p class="text-sm font-bold text-danger">资源预览打开失败</p>
        <p class="mt-2 text-xs leading-6 text-text-muted">{{ errorMessage }}</p>
        <UiButton class="mt-3" size="sm" @click="loadPreview()">重新生成预览</UiButton>
      </div>
    </div>
    <RuntimePreviewFrame
      v-else
      auto-recover
      :recovery-key="`${workspaceId}:${asset?.id ?? ''}`"
      :artifact-id="previewArtifactId"
      :frame-url="previewFrameUrl"
      :title="previewTitle"
      layout="fill"
      container-class="min-h-0 flex-1 overflow-hidden bg-surface"
      iframe-class="block h-full w-full bg-surface"
      empty-content-class="flex h-full items-center justify-center px-8 text-center"
      empty-title="请选择资源"
      empty-description="资源预览会在这里打开。"
      @retry="loadPreview(true)"
      @renew="handleRenew"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { createAssetPreviewArtifact, releasePreviewArtifact } from '@/api/preview'
import RuntimePreviewFrame from '@/components/runtime-preview/RuntimePreviewFrame.vue'
import AssetPreviewBackgroundControl from '@/components/ui/AssetPreviewBackgroundControl.vue'
import type { AssetPreviewBackground } from '@/components/ui/asset-preview-background'
import type { AssetResponse } from '@/types/api'
import { getErrorMessage } from '@/api/http'
import { UiButton } from '@/components/ui'

type AssetPreviewTarget = Pick<AssetResponse, 'id' | 'name'> & Partial<Pick<AssetResponse, 'file_hash'>>

const props = withDefaults(defineProps<{
  workspaceId: number | null
  asset: AssetPreviewTarget | null
  paused?: boolean
}>(), {
  paused: false,
})

const emit = defineEmits<{
  'artifact-change': [artifactId: string]
  resume: []
}>()

const loading = ref(false)
const errorMessage = ref('')
const previewUrl = ref('')
const previewArtifactId = ref('')
let previewRequestSequence = 0
let isUnmounted = false
const releasedArtifactIds = new Set<string>()
const previewRefreshToken = ref(0)
const previewBackground = ref<AssetPreviewBackground>('checker')

const previewTitle = computed(() => props.asset ? `资源预览：${props.asset.name}` : '资源预览')
const previewFrameUrl = computed(() => {
  if (!previewUrl.value) return ''
  try {
    const url = new URL(previewUrl.value)
    url.searchParams.set('t', String(previewRefreshToken.value))
    url.searchParams.set('preview_background', previewBackground.value)
    return url.toString()
  } catch {
    return ''
  }
})

function setCurrentArtifactId(nextArtifactId: string): void {
  if (previewArtifactId.value === nextArtifactId) return
  previewArtifactId.value = nextArtifactId
  emit('artifact-change', nextArtifactId)
}

async function releaseArtifactSafely(artifactId: string): Promise<void> {
  const normalized = String(artifactId || '').trim()
  if (!normalized || releasedArtifactIds.has(normalized)) return
  releasedArtifactIds.add(normalized)
  try {
    await releasePreviewArtifact(normalized)
  } catch {
    // 释放失败不应阻断切换、关闭或卸载流程。
  }
}

async function releaseCurrentPreview(): Promise<void> {
  previewRequestSequence += 1
  const currentId = previewArtifactId.value
  previewUrl.value = ''
  errorMessage.value = ''
  loading.value = false
  setCurrentArtifactId('')
  if (currentId) {
    await releaseArtifactSafely(currentId)
  }
}

watch(
  () => [
    props.workspaceId,
    props.asset?.id ?? null,
    props.asset?.file_hash ?? props.asset?.id ?? '',
    props.paused,
  ] as const,
  ([, , , paused]) => {
    if (paused) {
      void releaseCurrentPreview()
      return
    }
    void loadPreview()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  isUnmounted = true
  void releaseCurrentPreview()
})

/**
 * 根据当前资源创建一次 Runtime 预览 artifact，并刷新 iframe 地址。
 */
async function loadPreview(recovering = false): Promise<void> {
  const sequence = ++previewRequestSequence
  const workspaceId = props.workspaceId
  const assetId = props.asset?.id
  const previousArtifactId = previewArtifactId.value
  if (!recovering) {
    previewUrl.value = ''
    setCurrentArtifactId('')
    if (previousArtifactId) {
      void releaseArtifactSafely(previousArtifactId)
    }
  }
  errorMessage.value = ''
  if (props.paused || !workspaceId || !assetId) {
    setCurrentArtifactId('')
    loading.value = false
    return
  }

  loading.value = !recovering
  try {
    const response = await createAssetPreviewArtifact(workspaceId, assetId)
    if (sequence !== previewRequestSequence || isUnmounted || props.paused) {
      if (response.artifact_id) {
        void releaseArtifactSafely(response.artifact_id)
      }
      return
    }
    if (recovering && previousArtifactId && previousArtifactId !== response.artifact_id) {
      void releaseArtifactSafely(previousArtifactId)
    }
    previewUrl.value = response.preview_url
    setCurrentArtifactId(response.artifact_id || '')
    previewRefreshToken.value = Date.now()
  } catch (error) {
    if (sequence === previewRequestSequence && !isUnmounted && !props.paused) {
      errorMessage.value = getErrorMessage(error, '创建资源预览失败')
    }
  } finally {
    if (sequence === previewRequestSequence && !isUnmounted) {
      loading.value = false
    }
  }
}

/** 续签成功后写回 previewUrl，使 previewFrameUrl 计算属性与 iframe 保持一致。 */
function handleRenew(newUrl: string): void {
  previewUrl.value = newUrl
}

defineExpose({
  releaseCurrentPreview,
})
</script>
