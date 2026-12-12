/** 文件功能：将空间布局实时复核的所有者身份传给嵌套对话框和操作栏。 */
import { inject, ref, type InjectionKey, type Ref } from 'vue'

export const workspaceOwnerKey: InjectionKey<Readonly<Ref<boolean>>> = Symbol('workspace-owner')

/** 权限尚未加载或缺少空间上下文时，隐藏所有者专属操作。 */
export function useWorkspaceOwner() {
  return inject(workspaceOwnerKey, ref(false))
}
