<!-- 文件功能：只读成员沿用现有深链查看项目、页面、历史、已有构建与工作空间各库，避免挂载编辑器和自动保存。 -->
<template>
  <section class="flex h-full min-h-0 flex-col gap-3 overflow-auto pb-6 text-sm" data-testid="workspace-reader">
    <header class="flex flex-wrap items-center gap-2">
      <h1 class="mr-auto truncate text-lg font-semibold">{{ space.name }} · {{ heading }}</h1>
      <span class="rounded-md bg-surface-selected px-2 py-1 text-xs text-accent">只读成员</span>
      <UiButton v-if="projectId" variant="secondary" size="sm" @click="showRoutes">项目路由</UiButton>
      <UiButton v-if="projectId" variant="secondary" size="sm" @click="showBuilds">已有构建</UiButton>
      <UiButton v-if="projectId" size="sm" @click="preview('project', projectId)">放映项目</UiButton>
    </header>
    <div v-if="subTabs.length > 0 || projectId" class="flex flex-wrap items-center gap-1">
      <RouterLink
        v-for="tab in subTabs"
        :key="tab.path"
        :to="root + tab.path"
        class="rounded-md px-3 py-1.5 text-xs font-medium hover:bg-surface-hover"
        :class="route.fullPath === root + tab.path ? 'bg-surface-selected text-accent font-semibold' : 'text-text-secondary'"
      >
        {{ tab.name }}
      </RouterLink>
      <RouterLink v-if="projectId" :to="root + '/projects/' + projectId + '/pages'" class="px-2 text-xs font-medium text-accent">
        项目页面
      </RouterLink>
    </div>
    <div v-if="!pageId" class="flex flex-wrap items-center gap-2">
      <div class="min-w-40 flex-1">
        <UiInput v-model="keyword" placeholder="按名称搜索，按回车确认" aria-label="搜索内容" @keydown.enter="search" />
      </div>
      <UiButton size="sm" variant="secondary" :aria-pressed="archived" @click="archived = !archived; search()">
        {{ archived ? '返回启用内容' : '查看已归档内容' }}
      </UiButton>
    </div>
    <p v-if="loading" role="status">正在读取…</p>
    <p v-else-if="failure" role="alert">{{ failure }} <UiButton variant="ghost" @click="load">重试</UiButton></p>
    <p v-else-if="!rows.length" class="py-10 text-center text-text-muted">暂无可查看的内容</p>
    <div v-else class="divide-y divide-border rounded-ui-lg border border-border bg-surface px-4">
      <article v-for="row in rows" :key="row.id" class="flex flex-wrap items-center gap-2 py-3">
        <a v-if="row.image" :href="row.image" target="_blank" rel="noopener noreferrer">
          <img :src="row.image" class="h-16 w-28 rounded-md object-contain" :alt="row.title + ' 已有截图'" />
        </a>
        <div class="min-w-40 flex-1">
          <RouterLink v-if="row.to" class="font-semibold text-accent" :to="row.to">{{ row.title }}</RouterLink>
          <strong v-else>{{ row.title }}</strong>
          <p class="line-clamp-2 text-xs text-text-muted">{{ row.description }}</p>
        </div>
        <a v-if="row.download" class="text-accent" :href="row.download" download>原文件</a>
        <UiButton v-if="row.source" size="sm" variant="ghost" @click="detail = row">{{ row.kind ? '源码与历史' : '查看配置' }}</UiButton>
        <UiButton v-if="row.kind && !archived" size="sm" variant="secondary" @click="preview(row.kind, row.id, row.version)">预览</UiButton>
      </article>
    </div>
    <div v-if="total > size" class="flex justify-end gap-2">
      <UiButton :disabled="page === 1" variant="ghost" @click="page--; load()">上一页</UiButton>
      <span class="self-center">{{ page }} / {{ Math.ceil(total / size) }}</span>
      <UiButton :disabled="page * size >= total" variant="ghost" @click="page++; load()">下一页</UiButton>
    </div>
    <UiDialog v-if="detail" :open="true" size="wide" :title="detail.title" @update:open="detail = undefined">
      <div class="flex h-full min-h-0 flex-col gap-3">
        <div v-if="versions.length" class="flex flex-wrap gap-1 overflow-auto">
          <UiButton size="sm" variant="ghost" @click="history = undefined">当前</UiButton>
          <UiButton v-for="v in versions" :key="v" size="sm" variant="ghost" @click="readVersion(v)">v{{ v }}</UiButton>
        </div>
        <pre class="min-h-0 flex-1 overflow-auto rounded-md bg-canvas p-3 text-xs">{{ history?.text ?? detail.source }}</pre>
      </div>
      <template #footer>
        <UiButton variant="ghost" @click="detail = undefined">关闭</UiButton>
        <UiButton v-if="history && detail.kind && !archived" @click="preview(detail.kind, detail.id, history.version)">预览 v{{ history.version }}</UiButton>
      </template>
    </UiDialog>
    <UiDialog v-if="routes" :open="true" title="项目路由" @update:open="routes = undefined">
      <p v-if="!routes.length" class="text-text-muted">暂无项目路由</p>
      <ol class="min-h-0 space-y-2 overflow-y-auto text-sm">
        <li v-for="node in routes" :key="node.id" class="break-all border-b border-border pb-2">
          <strong>{{ node.display_title }}</strong> {{ node.route }} {{ node.hidden ? '（隐藏）' : '' }}
          <ol v-if="node.children?.length" class="space-y-1 pl-4 pt-2">
            <li v-for="child in node.children" :key="child.id">
              {{ child.display_title }} · {{ child.route }} {{ child.hidden ? '（隐藏）' : '' }}
            </li>
          </ol>
        </li>
      </ol>
    </UiDialog>
    <UiDialog v-if="builds" :open="true" title="已生成的构建" @update:open="builds = undefined">
      <p v-if="!builds.length">暂无可用构建</p>
      <div v-for="job in builds" :key="job.id" class="flex items-center gap-2 py-2">
        <span class="flex-1">#{{ job.id }} · {{ formatDateTime(job.created_at) }}</span>
        <UiButton variant="ghost" @click="browseBuild(job.id)">浏览</UiButton>
        <UiButton @click="downloadProjectBuildArtifact(projectId, job.id).catch(report)">下载</UiButton>
      </div>
    </UiDialog>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { listProjects, getProjectRoutes, listPages, getPage, getComponent, listComponents, listPageVersions, listComponentVersions,
  getPageVersionContent, getComponentVersionContent } from '@/api/catalog'
import { getProjectBuildJobAccess, listProjectBuildJobs, downloadProjectBuildArtifact } from '@/api/builds'
import { createProjectPreviewArtifact, createPageVersionPreviewArtifact, createComponentPreviewArtifact,
  createAssetPreviewArtifact, createComponentVersionPreviewArtifact } from '@/api/preview'
import { listWorkspaceAssets, listWorkspaceFonts } from '@/api/assets'
import { listWorkspaceStyles } from '@/api/styles'
import { listWorkspaceThemes } from '@/api/themes'
import { getErrorMessage } from '@/api/http'
import { UiButton, UiDialog, UiInput } from '@/components/ui'
import type { ProjectRouteTreeItem, RecordStatus, WorkspaceItem } from '@/types/api'
import { Message } from '@/utils/message'
import { formatDateTime } from '@/utils/format'

type Kind = 'page' | 'component' | 'project' | 'asset'
interface Row {
  id: number
  title: string
  description?: string | null
  kind?: Kind
  version?: number
  source?: string
  to?: string
  image?: string | null
  download?: string | null
}
const props = defineProps<{ space: WorkspaceItem }>()
const route = useRoute()
const root = `/workspaces/${props.space.id}`
const projectId = Number(route.params.projectId)
const pageId = Number(route.params.pageId)
const subTabs = computed(() => {
  if (route.name === 'workspaceHome' && !projectId) {
    return [{ path: '/home', name: '项目' }, { path: '/home?allPages=1', name: '全部页面' }]
  }
  if (route.name === 'themes') {
    return [{ path: '/themes', name: '主题' }, { path: '/themes?fonts=1', name: '字体' }]
  }
  return []
})
const heading = computed(() => {
  if (pageId) return '页面'
  if (projectId) return '项目页面'
  if (route.name === 'workspaceHome') return route.query.allPages ? '全部页面' : '项目'
  if (route.name === 'components') return '组件'
  if (route.name === 'assets') return '资源'
  if (route.name === 'themes') return route.query.fonts ? '字体' : '主题'
  if (route.name === 'workspaceStyles') return '样式'
  return '项目'
})
const rows = ref<Row[]>([])
const loading = ref(false)
const failure = ref('')
const detail = ref<Row>()
const history = ref<{ text: string; version: number }>()
const versions = ref<number[]>([])
const routes = ref<ProjectRouteTreeItem[]>()
const builds = ref<Awaited<ReturnType<typeof listProjectBuildJobs>>>()
const page = ref(1)
const archived = ref(false)
const keyword = ref('')
const total = ref(0)
const size = 24
let generation = 0
onMounted(load)

/** 各目录只请求当前页。页面深链额外核对父项目，避免把其他空间内容显示在当前空间。 */
async function load() {
  const seq = ++generation
  loading.value = true
  failure.value = ''
  const status: RecordStatus = archived.value ? 'archived' : 'active'
  const params = { workspace_id: props.space.id, status, page: page.value, page_size: size, keyword: keyword.value }
  try {
    let items: Row[]
    let count: number
    if (projectId || route.query.allPages) {
      const data = pageId ? { items: [await getPage(pageId)], total: 1 }
        : await listPages({ ...params, project_id: projectId || undefined })
      count = data.total
      items = data.items.filter(p => p.workspace_id === props.space.id && (!projectId || p.project_id === projectId))
        .map(p => ({ id: p.id, title: p.title, kind: 'page', source: p.page_content, version: p.current_version_no,
          description: p.speaker_notes || p.summary || p.code, image: p.screenshot_url,
          to: !pageId && p.project_id ? `${root}/projects/${p.project_id}/pages/${p.id}` : undefined }))
    } else if (route.name === 'components') {
      const id = Number(route.query.componentId)
      const data = id && !archived.value && !keyword.value ? { items: [await getComponent(id)], total: 1 }
        : await listComponents(params)
      if (data.items.some(c => c.workspace_id !== props.space.id)) {
        if (generation === seq) failure.value = '组件与当前工作空间不匹配。'
        return
      }
      count = data.total
      items = data.items.map(c => ({ id: c.id, title: c.name, kind: 'component', source: c.content, description: c.summary || c.code }))
    } else if (route.name === 'assets') {
      const data = await listWorkspaceAssets(props.space.id, params)
      count = data.total
      items = data.items.map(a => ({ id: a.id, title: a.original_name, kind: 'asset', download: a.url, description: a.name }))
    } else if (route.name === 'themes' && route.query.fonts) {
      const data = await listWorkspaceFonts(props.space.id, params)
      count = data.total
      items = data.items.map(font => ({ id: font.id, title: font.font_family, download: font.asset_url,
        description: [font.font_weight, font.font_style, font.asset_name].join(' · ') }))
    } else if (route.name === 'themes' || route.name === 'workspaceStyles') {
      const data = await (route.name === 'themes' ? listWorkspaceThemes : listWorkspaceStyles)(props.space.id, params)
      count = data.total
      items = data.items.map(item => ({ id: item.id, title: item.name, description: item.description, source: JSON.stringify(item, null, 2) }))
    } else {
      const data = await listProjects(params)
      count = data.total
      items = data.items.map(p => ({ id: p.id, title: p.name, kind: 'project', description: p.description || p.code,
        image: p.first_page_screenshot_url, to: `${root}/projects/${p.id}/pages` }))
    }
    if (generation === seq) { rows.value = items; total.value = count }
  } catch (error) { if (generation === seq) failure.value = getErrorMessage(error) }
  finally { if (generation === seq) loading.value = false }
}

/** 新搜索回到第一页。 */
function search() { page.value = 1; void load() }
/** 展示只读操作错误，避免把失败显示为空列表。 */
function report(error: unknown) { Message.error(getErrorMessage(error)) }

/** 使用独立窗口打开后端签发的短期地址，避免把授权信息放到工作台路由。 */
async function openSigned(resolve: () => Promise<string>) {
  const popup = window.open('about:blank', '_blank')
  if (!popup) return Message.error('请允许弹出预览窗口。')
  popup.opener = null
  try { popup.location.replace(await resolve()) }
  catch (error) { popup.close(); report(error) }
}

/** 只发送实体标识和已有版本号，不提交候选源码。 */
function preview(kind: Kind, id: number, version?: number) {
  return openSigned(async () => {
    const response = await (kind === 'project' ? createProjectPreviewArtifact(id)
      : kind === 'asset' ? createAssetPreviewArtifact(props.space.id, id)
      : kind === 'page' ? createPageVersionPreviewArtifact(id, version!)
      : version ? createComponentVersionPreviewArtifact(id, version) : createComponentPreviewArtifact(id))
    return response.preview_url
  })
}

watch(detail, async item => {
  history.value = undefined
  versions.value = []
  if (!item?.kind) return
  try {
    const list = await (item.kind === 'page' ? listPageVersions : listComponentVersions)(item.id)
    if (detail.value === item) versions.value = list.map(v => v.version_no)
  } catch (error) { report(error) }
})

/** 加载历史快照，只在原对象仍展开时展示。 */
async function readVersion(version: number) {
  const item = detail.value
  if (!item) return
  try {
    const text = item.kind === 'page' ? (await getPageVersionContent(item.id, version)).resolved_content
      : (await getComponentVersionContent(item.id, version)).content
    if (detail.value === item) history.value = { text, version }
  } catch (error) { report(error) }
}

/** 复用当前项目的已保存路由树，保留分组与隐藏页，不挂载路由编辑表单。 */
async function showRoutes() {
  try {
    routes.value = (await getProjectRoutes(projectId)).routes
  } catch (error) { report(error) }
}

/** 仅展示仍有可用产物的构建。 */
async function showBuilds() {
  try { builds.value = (await listProjectBuildJobs(projectId)).filter(job => job.status === 'succeeded' && job.artifact_storage_key) }
  catch (error) { report(error) }
}

/** 浏览时按当前角色重新申请票据。 */
function browseBuild(id: number) {
  return openSigned(async () => (await getProjectBuildJobAccess(projectId, id)).browse_url)
}
</script>
