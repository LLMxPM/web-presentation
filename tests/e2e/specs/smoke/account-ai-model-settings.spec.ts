/**
 * 文件功能：验证账号 AI 设置中连接向导创建、同范围密钥复用、模型详情查看、编辑与清理主链路。
 */
import { expect, test } from '../../fixtures/base'

test('模型连接工作台应支持向导创建、密钥复用、查看编辑与清理', async ({ page }) => {
  const ts = Date.now()
  const chatConnName = `E2E 聊天连接 ${ts}`
  const imageConnName = `E2E 生图连接 ${ts}`
  const updatedChatModelName = `E2E 聊天模型 ${ts} 已编辑`

  await page.goto('/settings/account/models')
  await expect(page.getByRole('heading', { name: '模型连接' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '核心能力用途' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '连接与模型' })).toBeVisible()

  // 1. 添加个人聊天连接，手填 API Key 并勾选启用 gpt-4.1
  await page.getByRole('button', { name: '添加连接' }).click()
  const wizardDialog = page.getByRole('dialog', { name: '添加模型连接' })
  await expect(wizardDialog).toBeVisible()

  const providerInput = wizardDialog.getByRole('combobox', { name: /供应商/ })
  await providerInput.click()
  await providerInput.fill('openai')
  await page.getByRole('option').filter({ has: page.getByText('OpenAI', { exact: true }) }).first().click()

  await wizardDialog.getByRole('textbox', { name: /连接名称/ }).fill(chatConnName)
  await wizardDialog.getByLabel('API Key').fill('sk-e2e-reuse-test-1234')

  await wizardDialog.getByPlaceholder('搜索模型名称或模型 ID...').fill('gpt-4.1')
  const gptRowLabel = wizardDialog.locator('.max-h-56 label').filter({ hasText: 'gpt-4.1' }).first()
  await expect(gptRowLabel).toBeVisible()
  await gptRowLabel.getByRole('checkbox').click()

  await wizardDialog.getByRole('button', { name: '创建连接并启用 1 个模型' }).click()
  await expect(wizardDialog).toBeHidden()

  const chatCard = page.locator('article').filter({ hasText: chatConnName })
  await expect(chatCard).toBeVisible()
  await expect(chatCard).toContainText('密钥已配置')
  await expect(chatCard.getByRole('row', { name: /gpt-4\.1/ }).first()).toBeVisible()

  // 2. 添加生图连接并同范围复用聊天连接密钥
  await page.getByRole('button', { name: '添加连接' }).click()
  await expect(wizardDialog).toBeVisible()

  await wizardDialog.getByRole('combobox', { name: /模型领域/ }).click()
  await page.getByRole('option', { name: /图片生成/ }).click()

  const imageProviderInput = wizardDialog.getByRole('combobox', { name: /供应商/ })
  await imageProviderInput.click()
  await imageProviderInput.fill('openai')
  await page.getByRole('option', { name: /OpenAI 图片/ }).first().click()

  await wizardDialog.getByRole('textbox', { name: /连接名称/ }).fill(imageConnName)
  await wizardDialog.getByRole('radio', { name: '复用已有连接密钥' }).click()
  await wizardDialog.getByRole('combobox', { name: /选择同范围已有连接/ }).click()
  await page.getByRole('option', { name: new RegExp(chatConnName) }).click()

  const firstImageModelLabel = wizardDialog.locator('.max-h-56 label').first()
  await expect(firstImageModelLabel).toBeVisible()
  await firstImageModelLabel.getByRole('checkbox').click()

  await wizardDialog.getByRole('button', { name: '创建连接并启用 1 个模型' }).click()
  await expect(wizardDialog).toBeHidden()

  const imageCard = page.locator('article').filter({ hasText: imageConnName })
  await expect(imageCard).toBeVisible()
  await expect(imageCard).toContainText('密钥已配置')
  await expect(imageCard.locator('tbody tr')).toHaveCount(1)

  // 3. 查看服务端计算预算与推理控制、编辑聊天模型并清理测试数据
  const gptTableRow = chatCard.getByRole('row', { name: /gpt-4\.1/ }).first()
  await gptTableRow.getByRole('button', { name: '查看' }).click()

  const modelDialog = page.getByRole('dialog')
  await expect(modelDialog).toBeVisible()
  await expect(modelDialog.getByText('服务端计算预算与上下文策略')).toBeVisible()
  await expect(modelDialog.getByText('推理模式与参数控制')).toBeVisible()

  await modelDialog.getByRole('button', { name: '编辑模型' }).click()
  await modelDialog.getByRole('textbox', { name: /模型名称/ }).fill(updatedChatModelName)
  await modelDialog.getByRole('button', { name: '保存模型' }).click()
  await expect(modelDialog).toBeHidden()

  const updatedRow = chatCard.getByRole('row', { name: new RegExp(updatedChatModelName) })
  await expect(updatedRow).toBeVisible()

  // 清理聊天模型与聊天连接
  await updatedRow.getByRole('button', { name: '删除' }).click()
  await page.getByRole('dialog', { name: '删除确认' }).getByRole('button', { name: '确定' }).click()
  await expect(chatCard.locator('tbody tr')).toHaveCount(0)

  await chatCard.getByRole('button', { name: '删除' }).click()
  await page.getByRole('dialog', { name: '删除确认' }).getByRole('button', { name: '确定' }).click()
  await expect(chatCard).toHaveCount(0)

  // 清理生图模型与生图连接
  await imageCard.locator('tbody tr').first().getByRole('button', { name: '删除' }).click()
  await page.getByRole('dialog', { name: '删除确认' }).getByRole('button', { name: '确定' }).click()
  await expect(imageCard.locator('tbody tr')).toHaveCount(0)

  await imageCard.getByRole('button', { name: '删除' }).click()
  await page.getByRole('dialog', { name: '删除确认' }).getByRole('button', { name: '确定' }).click()
  await expect(imageCard).toHaveCount(0)
})
