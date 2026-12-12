/** 文件功能：工作空间权限变化时在编辑器卸载前提取未保存输入，仅在当前布局内临时保留。 */
import { inject, onBeforeUnmount, type InjectionKey } from 'vue'

export interface LocalDraft { title: string; text: string }
export type DraftReader = () => LocalDraft | undefined
export const draftReadersKey: InjectionKey<Set<DraftReader>> = Symbol('workspace-drafts')

/** 登记只读草稿快照函数，不持久化到浏览器，不触发任何业务写入。 */
export function useRevokedDraft(reader: DraftReader) {
  const readers = inject(draftReadersKey, undefined)
  readers?.add(reader)
  onBeforeUnmount(() => readers?.delete(reader))
}
