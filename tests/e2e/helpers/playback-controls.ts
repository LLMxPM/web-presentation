/** 文件功能：在预览 iframe 和独立构建页面中操作自动隐藏的放映控制条。 */
import { expect, type Locator } from '@playwright/test'

/** 按控制条在顶层视口的位置移入底部唤出区，等待按钮恢复指针交互。 */
export async function revealPlaybackControls(controls: Locator): Promise<void> {
  const box = await controls.boundingBox()
  if (!box) throw new Error('未找到放映控制条的布局位置')
  await controls.page().mouse.move(box.x + box.width / 2, box.y + box.height - 1)
  await expect(controls).toHaveCSS('pointer-events', 'auto')
}
