<!-- 文件功能：装配核心能力用途、连接与模型树形列表以及向导/编辑弹窗的完整模型工作台面板。 -->
<template>
  <div class="ai-model-workspace space-y-6">
    <AiSlotBindingsSection
      :scope="scope"
      :slot-bindings="slotBindings"
      :chat-models="chatModels"
      :image-models="imageModels"
      :saving-slot="savingSlot"
      @save-slot="handleSaveSlot"
    />

    <AiConnectionTreeList
      :scope="scope"
      :groups="connectionGroups"
      :catalog-sync-state="catalogSyncState"
      :slot-bindings="slotBindings"
      :loading="isLoading"
      @add-connection="wizardOpen = true"
      @add-model-for-provider="(domain, provider) => openAddModelForProvider(domain, provider)"
      @view-provider="(domain, provider) => openProviderDialog('detail', domain, provider)"
      @edit-provider="(domain, provider) => openProviderDialog('edit', domain, provider)"
      @delete-provider="(domain, provider) => handleDeleteProvider(domain, provider)"
      @view-model="(domain, model) => openModelDialog('detail', domain, model)"
      @edit-model="(domain, model) => openModelDialog('edit', domain, model)"
      @delete-model="(domain, model) => handleDeleteModel(domain, model)"
    />

    <AiConnectionWizardDialog
      v-model:open="wizardOpen"
      :scope="scope"
      :chat-catalog-providers="chatCatalogProviders"
      :image-catalog-providers="imageCatalogProviders"
      :get-key-reuse-candidates="getKeyReuseCandidates"
      :fetch-chat-catalog-models="fetchChatCatalogModels"
      :saving="savingWizard"
      @submit="handleWizardSubmit"
    />

    <AiConnectionEditDialog
      v-model:open="providerDialog.open"
      :mode="providerDialog.mode"
      :domain="providerDialog.domain"
      :provider="providerDialog.provider"
      :get-key-reuse-candidates="getKeyReuseCandidates"
      :saving="savingProvider"
      @switch-to-edit="providerDialog.mode = 'edit'"
      @submit="handleProviderSubmit"
    />

    <AiModelFormDialog
      v-model:open="modelDialog.open"
      :mode="modelDialog.mode"
      :domain="modelDialog.domain"
      :scope="scope"
      :model="modelDialog.model"
      :initial-provider-id="modelDialog.initialProviderId"
      :chat-providers="chatProviders"
      :image-providers="imageProviders"
      :image-catalog-providers="imageCatalogProviders"
      :fetch-chat-catalog-models="fetchChatCatalogModels"
      :saving="savingModel"
      @switch-to-edit="modelDialog.mode = 'edit'"
      @submit="handleModelSubmit"
    />
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'

import { getErrorMessage } from '@/api/http'
import type {
  AiLlmConfigScope,
  ChatModelConfigCreate,
  ChatModelConfigItem,
  ChatModelConfigUpdate,
  ChatProviderConfigItem,
  ChatProviderConfigUpdate,
  ImageModelConfigCreate,
  ImageModelConfigItem,
  ImageModelConfigUpdate,
  ImageProviderConfigItem,
  ImageProviderConfigUpdate,
} from '@/api/model-config'
import { Message, createConfirm } from '@/utils/message'
import AiConnectionEditDialog from './AiConnectionEditDialog.vue'
import AiConnectionTreeList from './AiConnectionTreeList.vue'
import AiConnectionWizardDialog from './AiConnectionWizardDialog.vue'
import AiModelFormDialog from './AiModelFormDialog.vue'
import AiSlotBindingsSection from './AiSlotBindingsSection.vue'
import type { ModelDomain, ModelSlotKey } from './model-workspace-types'
import { useModelWorkspace, type WizardCreateConnectionInput } from './useModelWorkspace'

const props = defineProps<{
  scope: AiLlmConfigScope
}>()

const {
  chatCatalogProviders,
  imageCatalogProviders,
  catalogSyncState,
  chatProviders,
  imageProviders,
  chatModels,
  imageModels,
  slotBindings,
  connectionGroups,
  isLoading,
  getKeyReuseCandidates,
  fetchChatCatalogModels,
  invalidateAll,
  syncCatalog,
  saveSlotBinding,
  createConnectionWithModels,
  updateConnection,
  removeConnection,
  saveModel,
  removeModel,
} = useModelWorkspace(() => props.scope)

const savingSlot = ref<ModelSlotKey | null>(null)
const wizardOpen = ref(false)
const savingWizard = ref(false)
const savingProvider = ref(false)
const savingModel = ref(false)

const providerDialog = reactive<{
  open: boolean
  mode: 'detail' | 'edit'
  domain: ModelDomain
  provider: ChatProviderConfigItem | ImageProviderConfigItem | null
}>({
  open: false,
  mode: 'detail',
  domain: 'chat',
  provider: null,
})

const modelDialog = reactive<{
  open: boolean
  mode: 'detail' | 'create' | 'edit'
  domain: ModelDomain
  model: ChatModelConfigItem | ImageModelConfigItem | null
  initialProviderId: number | null
}>({
  open: false,
  mode: 'detail',
  domain: 'chat',
  model: null,
  initialProviderId: null,
})

async function handleSaveSlot(slot: ModelSlotKey, modelConfigId: number | null) {
  savingSlot.value = slot
  try {
    await saveSlotBinding(slot, modelConfigId)
    Message.success('默认能力用途已更新')
  } catch (err) {
    Message.error(getErrorMessage(err, '更新能力用途绑定失败'))
  } finally {
    savingSlot.value = null
  }
}

async function handleWizardSubmit(payload: WizardCreateConnectionInput) {
  savingWizard.value = true
  try {
    const result = await createConnectionWithModels(payload)
    wizardOpen.value = false
    Message.success(
      result.createdCount > 0
        ? `连接已创建，并成功启用 ${result.createdCount} 个模型`
        : '模型连接已创建',
    )
  } catch (err) {
    Message.error(getErrorMessage(err, '创建模型连接失败'))
  } finally {
    savingWizard.value = false
  }
}

function openProviderDialog(
  mode: 'detail' | 'edit',
  domain: ModelDomain,
  provider: ChatProviderConfigItem | ImageProviderConfigItem,
) {
  providerDialog.mode = mode
  providerDialog.domain = domain
  providerDialog.provider = provider
  providerDialog.open = true
}

async function handleProviderSubmit(payload: {
  domain: ModelDomain
  id: number
  body: ChatProviderConfigUpdate | ImageProviderConfigUpdate
}) {
  savingProvider.value = true
  try {
    await updateConnection(payload.domain, payload.id, payload.body)
    providerDialog.open = false
    Message.success('模型连接已更新')
  } catch (err) {
    Message.error(getErrorMessage(err, '更新模型连接失败'))
  } finally {
    savingProvider.value = false
  }
}

async function handleDeleteProvider(
  domain: ModelDomain,
  provider: ChatProviderConfigItem | ImageProviderConfigItem,
) {
  const confirmed = await createConfirm(`确定删除模型连接「${provider.name}」吗？若该连接下仍有模型需先清理模型。`, '删除确认')
  if (!confirmed) return
  try {
    await removeConnection(domain, provider.id)
    Message.success('模型连接已删除')
  } catch (err) {
    Message.error(getErrorMessage(err, '删除模型连接失败'))
  }
}

function openAddModelForProvider(
  domain: ModelDomain,
  provider: ChatProviderConfigItem | ImageProviderConfigItem,
) {
  modelDialog.mode = 'create'
  modelDialog.domain = domain
  modelDialog.model = null
  modelDialog.initialProviderId = provider.id
  modelDialog.open = true
}

function openModelDialog(
  mode: 'detail' | 'edit',
  domain: ModelDomain,
  model: ChatModelConfigItem | ImageModelConfigItem,
) {
  modelDialog.mode = mode
  modelDialog.domain = domain
  modelDialog.model = model
  modelDialog.initialProviderId = model.provider_config_id
  modelDialog.open = true
}

async function handleModelSubmit(payload: {
  domain: ModelDomain
  id: number | null
  body: ChatModelConfigCreate | ChatModelConfigUpdate | ImageModelConfigCreate | ImageModelConfigUpdate
}) {
  savingModel.value = true
  try {
    await saveModel(payload.domain, payload.id, payload.body)
    modelDialog.open = false
    Message.success(payload.id === null ? '模型已创建' : '模型配置已更新')
  } catch (err) {
    Message.error(getErrorMessage(err, '保存模型配置失败'))
  } finally {
    savingModel.value = false
  }
}

async function handleDeleteModel(
  domain: ModelDomain,
  model: ChatModelConfigItem | ImageModelConfigItem,
) {
  const confirmed = await createConfirm(`确定删除模型「${model.name}」吗？`, '删除确认')
  if (!confirmed) return
  try {
    await removeModel(domain, model.id)
    Message.success('模型已删除')
  } catch (err) {
    Message.error(getErrorMessage(err, '删除模型失败'))
  }
}

defineExpose({
  refresh: invalidateAll,
  syncCatalog,
  catalogSyncState,
})
</script>
