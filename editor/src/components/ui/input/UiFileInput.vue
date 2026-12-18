<!-- 文件功能：提供键盘可操作的单文件选择控件，供表单分别接收文件引用。 -->
<template>
  <label class="block space-y-1">
    <span class="text-sm font-medium text-text-strong">{{ label }}</span>
    <span class="relative flex items-center gap-3 rounded-ui-md border border-border bg-surface px-3 py-2 focus-within:ring-2 focus-within:ring-accent-ring">
      <span class="shrink-0 text-sm font-medium text-accent">选择文件</span>
      <span class="min-w-0 truncate text-sm text-text-secondary">{{ modelValue?.name || '未选择文件' }}</span>
      <input type="file" :aria-label="label" :accept="accept" :disabled="disabled"
        class="absolute inset-0 h-full w-full cursor-pointer opacity-0 disabled:cursor-not-allowed" @change="choose" />
    </span>
  </label>
</template>

<script setup lang="ts">
defineProps<{ label: string; accept: string; disabled?: boolean }>()
const modelValue = defineModel<File>()

/** 读取单个引用，清空原生值以允许再次选择同一文件。 */
function choose(event: Event) {
  const input = event.target as HTMLInputElement
  modelValue.value = input.files?.[0]
  input.value = ''
}
</script>
