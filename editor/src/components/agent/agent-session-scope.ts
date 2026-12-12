/**
 * 文件功能：集中处理智能体会话的 scope 解析、会话选择持久化与路由定位。
 */
import { getActivePinia } from 'pinia'
import { useAuthStore } from '@/stores/auth'
import type { AgentScopeContext, AgentSessionItem } from '@/types/api'
import { APP_TIMEZONE, parseApiDate } from '@/utils/timezone'

export interface ScopeSummary {
  typeLabel: string
  title: string
  colorClass: string
}

const scopeTypeLabelMap: Record<AgentScopeContext['scope_type'], string> = {
  workspace: '工作空间',
  project: '项目',
  page: '页面',
  component: '组件',
}

const scopeTypeColorClassMap: Record<AgentScopeContext['scope_type'], string> = {
  workspace: 'border-border bg-canvas text-text-muted',
  project: 'border-success-border bg-success-muted text-success',
  page: 'border-info-border bg-info-muted text-info',
  component: 'border-ai-border bg-ai-muted text-ai',
}

const workspaceSourceLabelMap: Record<string, string> = {
  'editor-component-library': '组件库',
  'editor-asset-library': '资源库',
  'editor-theme-font-library': '主题与字体',
}

/**
 * 生成工作空间级会话选择 key；登录时用 v5 分隔账号，未挂载登录态的独立预览保留旧格式。
 */
export function buildSelectedSessionStorageKey(scopeValue: AgentScopeContext, agentIdValue: string) {
  const uid = getActivePinia() ? useAuthStore().user?.id : undefined
  return [
    'agent-session',
    ...(uid ? ['v5', uid] : ['v4']),
    'workspace',
    agentIdValue,
    scopeValue.workspace_id,
  ].map(normalizeSessionStoragePart).join(':')
}

/**
 * 读取当前工作空间上一次选中的 session_id，不读取或迁移旧 key。
 */
export function getSelectedSession(scopeValue: AgentScopeContext, agentIdValue: string, sessions: AgentSessionItem[]) {
  const persistedSessionId = localStorage.getItem(buildSelectedSessionStorageKey(scopeValue, agentIdValue)) ?? ''
  const persistedSession = sessions.find(item => item.session_id === persistedSessionId)
  if (persistedSession?.workspace_id === scopeValue.workspace_id) {
    return persistedSessionId
  }
  return ''
}

/**
 * 记录当前 scope 选中的 session_id。
 */
export function setSelectedSession(scopeValue: AgentScopeContext, agentIdValue: string, sessionId: string) {
  localStorage.setItem(buildSelectedSessionStorageKey(scopeValue, agentIdValue), sessionId)
}

/**
 * 读取当前工作空间和智能体最近活跃的会话。
 */
export function getSelectedWorkspaceSession(scopeValue: AgentScopeContext, agentIdValue: string, sessions: AgentSessionItem[]) {
  const persistedSessionId = localStorage.getItem(buildSelectedSessionStorageKey(scopeValue, agentIdValue)) ?? ''
  const persistedSession = sessions.find(item => item.session_id === persistedSessionId)
  return persistedSession?.workspace_id === scopeValue.workspace_id ? persistedSessionId : ''
}

/**
 * 记录当前工作空间和智能体最近活跃的会话。
 */
export function setSelectedWorkspaceSession(scopeValue: AgentScopeContext, agentIdValue: string, sessionId: string) {
  setSelectedSession(scopeValue, agentIdValue, sessionId)
}

/**
 * 将会话映射为工作空间授权范围；项目和页面只存在于 Run 焦点快照。
 */
export function resolveSessionScope(session: AgentSessionItem): AgentScopeContext | null {
  if (!session.workspace_id) {
    return null
  }
  return {
    scope_type: 'workspace',
    workspace_id: session.workspace_id,
    source: 'editor-agent-sidebar',
  }
}

/**
 * 返回会话列表里的主标题，优先使用用户可编辑的会话名称。
 */
export function resolveSessionDisplayName(session: AgentSessionItem): string {
  const sessionName = session.session_name?.trim()
  if (sessionName) {
    return sessionName
  }
  const sessionScope = resolveSessionScope(session)
  if (!sessionScope) {
    return '未命名会话'
  }
  return `${resolveScopeTitle(sessionScope) || '未命名范围'} 会话`
}

/**
 * 返回 session 对应的最下级上下文名称，供旧入口和兼容展示复用。
 */
export function resolveSessionScopeName(session: AgentSessionItem): string {
  const sessionScope = resolveSessionScope(session)
  if (!sessionScope) {
    return session.session_name || '未命名会话'
  }
  if (sessionScope.scope_type === 'component') {
    return sessionScope.component_name || session.session_name || `组件 #${sessionScope.component_id}`
  }
  if (sessionScope.scope_type === 'page') {
    return sessionScope.page_title || session.session_name || `页面 #${sessionScope.page_id}`
  }
  if (sessionScope.scope_type === 'project') {
    return sessionScope.project_name || session.session_name || `项目 #${sessionScope.project_id}`
  }
  return sessionScope.workspace_name || session.session_name || `工作空间 #${sessionScope.workspace_id}`
}

/**
 * 返回 session 的完整业务范围路径，而不是只展示当前 scope 末级名称。
 */
export function resolveSessionScopePath(session: AgentSessionItem): string {
  const sessionScope = resolveSessionScope(session)
  if (!sessionScope) {
    return '未知范围'
  }
  return buildScopePathParts(sessionScope).join(' / ')
}

/**
 * 返回会话创建时固化的大模型名称；历史会话没有 metadata 时返回空。
 */
export function resolveSessionModelLabel(session: AgentSessionItem): string {
  const llm = session.metadata?.llm
  if (!llm || typeof llm !== 'object') {
    return ''
  }
  const llmMetadata = llm as unknown as Record<string, unknown>
  const name = toTextOrNull(llmMetadata.name)
  if (!name) {
    return ''
  }
  const scope = toTextOrNull(llmMetadata.scope)
  const scopeLabel = scope === 'global' ? '全局模型' : scope === 'personal' ? '我的模型' : '模型'
  const provider = toTextOrNull(llmMetadata.provider_label) || toTextOrNull(llmMetadata.provider_key)
  const modelId = toTextOrNull(llmMetadata.model_id)
  const detail = [provider, modelId].filter(Boolean).join(' / ')
  return detail ? `${scopeLabel} · ${name}（${detail}）` : `${scopeLabel} · ${name}`
}

/**
 * 将智能体 scope 转换为顶部展示用的类型和名称。
 */
export function resolveScopeSummary(scopeValue: AgentScopeContext, fallbackTitle: string): ScopeSummary {
  return {
    typeLabel: scopeTypeLabelMap[scopeValue.scope_type],
    title: resolveScopeTitle(scopeValue) || fallbackTitle || '未命名范围',
    colorClass: scopeTypeColorClassMap[scopeValue.scope_type],
  }
}

/**
 * 生成 scope tooltip，未选择会话时避免展示空类型占位。
 */
export function formatScopeTooltip(label: string, summary: ScopeSummary): string {
  return summary.typeLabel ? `${label}：${summary.typeLabel} · ${summary.title}` : `${label}：${summary.title}`
}

/**
 * 返回 session 更新时间文案。
 */
export function resolveSessionSubtitle(session: AgentSessionItem): string {
  return formatBriefSessionTime(session.updated_at || session.created_at)
}

/**
 * 判断当前路由 scope 是否落在 session 工作范围内。
 */
export function isRouteScopeInsideSessionScope(sessionScope: AgentScopeContext, routeScope: AgentScopeContext): boolean {
  return sessionScope.workspace_id === routeScope.workspace_id
}

/**
 * 判断会话跳转目标是否就是当前路由 scope 的 canonical 目标。
 */
export function isSessionTargetCurrentScope(session: AgentSessionItem, scopeValue: AgentScopeContext): boolean {
  return session.workspace_id === scopeValue.workspace_id
}

/**
 * 从会话列表中选择当前路由目标下最近更新的会话。
 */
export function findLatestSessionForScope(sessions: AgentSessionItem[], scopeValue: AgentScopeContext): AgentSessionItem | null {
  const matchedSessions = sessions.filter(session => isSessionTargetCurrentScope(session, scopeValue))
  if (!matchedSessions.length) {
    return null
  }
  return [...matchedSessions].sort((left, right) => (
    resolveSessionUpdatedTime(right) - resolveSessionUpdatedTime(left)
  ))[0] ?? null
}

/**
 * 为 session 工作范围生成跳转入口。
 */
export function buildSessionRouteLocation(session: AgentSessionItem): string | null {
  void session
  return null
}

/**
 * 为业务 scope 生成唯一的前端 canonical 路由。
 */
export function buildScopeRouteLocation(scopeValue: AgentScopeContext): string | null {
  if (!scopeValue.workspace_id) {
    return null
  }
  if (scopeValue.scope_type === 'page' && scopeValue.project_id && scopeValue.page_id) {
    return `/workspaces/${scopeValue.workspace_id}/projects/${scopeValue.project_id}/pages/${scopeValue.page_id}`
  }
  if (scopeValue.scope_type === 'project' && scopeValue.project_id) {
    return `/workspaces/${scopeValue.workspace_id}/projects/${scopeValue.project_id}/pages`
  }
  if (scopeValue.scope_type === 'component') {
    return `/workspaces/${scopeValue.workspace_id}/components`
  }
  if (scopeValue.scope_type === 'workspace' && scopeValue.source === 'editor-component-library') {
    return `/workspaces/${scopeValue.workspace_id}/components`
  }
  if (scopeValue.scope_type === 'workspace' && scopeValue.source === 'editor-asset-library') {
    return `/workspaces/${scopeValue.workspace_id}/assets`
  }
  if (scopeValue.scope_type === 'workspace' && scopeValue.source === 'editor-theme-font-library') {
    return `/workspaces/${scopeValue.workspace_id}/themes`
  }
  return `/workspaces/${scopeValue.workspace_id}/home`
}


/**
 * 规整 localStorage key 片段，避免空值和冒号造成 key 碰撞。
 */
function normalizeSessionStoragePart(value: unknown): string {
  return encodeURIComponent(String(value ?? ''))
}

/**
 * 优先使用 scope 内的业务名称，没有名称时回退到稳定 ID。
 */
function resolveScopeTitle(scopeValue: AgentScopeContext): string {
  if (scopeValue.scope_type === 'component') {
    return scopeValue.component_name || formatScopeId('组件', scopeValue.component_id)
  }
  if (scopeValue.scope_type === 'page') {
    return scopeValue.page_title || formatScopeId('页面', scopeValue.page_id)
  }
  if (scopeValue.scope_type === 'project') {
    return scopeValue.project_name || formatScopeId('项目', scopeValue.project_id)
  }
  return scopeValue.workspace_name || formatScopeId('工作空间', scopeValue.workspace_id)
}

/**
 * 按工作空间、项目和目标对象顺序生成完整 scope 路径。
 */
function buildScopePathParts(scopeValue: AgentScopeContext): string[] {
  const parts = [
    scopeValue.workspace_name || formatScopeId('工作空间', scopeValue.workspace_id),
  ]
  const workspaceSourceLabel = workspaceSourceLabelMap[scopeValue.source]
  if (workspaceSourceLabel && (scopeValue.scope_type === 'workspace' || scopeValue.scope_type === 'component')) {
    parts.push(workspaceSourceLabel)
  }
  if (scopeValue.scope_type === 'project' || scopeValue.scope_type === 'page') {
    parts.push(scopeValue.project_name || formatScopeId('项目', scopeValue.project_id))
  }
  if (scopeValue.scope_type === 'page') {
    parts.push(scopeValue.page_title || formatScopeId('页面', scopeValue.page_id))
  }
  if (scopeValue.scope_type === 'component') {
    parts.push(scopeValue.component_name || formatScopeId('组件', scopeValue.component_id))
  }
  return parts.filter(Boolean)
}

/**
 * 在缺少业务名称时生成可识别的 scope 文案。
 */
function formatScopeId(label: string, id: number | null | undefined): string {
  return id === null || id === undefined ? '' : `${label} #${id}`
}

/**
 * 解析会话更新时间，缺失或非法时降级为 0。
 */
function resolveSessionUpdatedTime(session: AgentSessionItem): number {
  const timestamp = parseApiDate(session.updated_at || session.created_at || '').getTime()
  return Number.isFinite(timestamp) ? timestamp : 0
}

/**
 * 将会话时间压缩为列表内适合一行展示的月日时分。
 */
function formatBriefSessionTime(value: string | null | undefined): string {
  if (!value) {
    return '刚刚'
  }
  const date = parseApiDate(value)
  if (Number.isNaN(date.getTime())) {
    return '刚刚'
  }
  const parts = new Intl.DateTimeFormat('en-CA', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: APP_TIMEZONE,
  }).formatToParts(date)
  const month = parts.find(part => part.type === 'month')?.value ?? ''
  const day = parts.find(part => part.type === 'day')?.value ?? ''
  const hour = parts.find(part => part.type === 'hour')?.value ?? ''
  const minute = parts.find(part => part.type === 'minute')?.value ?? ''
  return `${month}-${day} ${hour}:${minute}`
}

function toTextOrNull(value: unknown): string | null {
  if (value === null || value === undefined) {
    return null
  }
  const text = String(value).trim()
  return text || null
}
