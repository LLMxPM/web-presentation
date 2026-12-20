# 内置组件参考

---

## Connector 连接线组件

`Connector` 是 Runtime Kit 的高级 DOM 运行期能力，用于在两个已经渲染到浏览器中的元素之间绘制 SVG 连线。它依赖真实 DOM 位置、元素尺寸、挂载时机和定位上下文，因此标记为 `recommendation_level=advanced`、`previewable=false`。

该组件适合流程图、架构图、关系图等需要“根据页面实际元素位置连线”的场景。普通布局、静态装饰线和可直接由 SVG 表达的图形不应使用它。

### 快速开始

```vue
<template>
  <div class="relative h-full">
    <div id="box1">起点</div>
    <div id="box2">终点</div>
    <Connector from="#box1" to="#box2" arrow="end" />
  </div>
</template>

<script setup lang="ts">
import Connector from '@runtime-kit/public/components/primitives/Connector.v1.vue'
</script>
```

### 属性

| 属性 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `from` | `string \| HTMLElement` | - | 起始元素选择器或元素引用 |
| `to` | `string \| HTMLElement` | - | 目标元素选择器或元素引用 |
| `type` | `'straight' \| 'polyline' \| 'curve'` | `'straight'` | 连接线类型 |
| `strokeWidth` | `number` | `2` | 线条粗细 |
| `color` | `string` | `'#000000'` | 线条颜色，支持 CSS 变量 |
| `arrow` | `'none' \| 'start' \| 'end' \| 'both'` | `'none'` | 箭头位置 |
| `dashed` | `boolean` | `false` | 是否虚线 |
| `fromAnchor` | `'center' \| 'top' \| 'bottom' \| 'left' \| 'right'` | `'center'` | 起点锚点 |
| `toAnchor` | `'center' \| 'top' \| 'bottom' \| 'left' \| 'right'` | `'center'` | 终点锚点 |
| `curvature` | `number` | `0.5` | 曲线弯曲度，仅对 `curve` 有效 |
| `zIndex` | `number` | `1` | 连线层级 |

### 示例

#### 折线连接

```vue
<Connector
  from="#box1"
  to="#box2"
  type="polyline"
  arrow="both"
  color="var(--theme-text-primary)"
/>
```

#### 使用元素引用

```vue
<template>
  <div class="relative">
    <div ref="startBox">起点</div>
    <div ref="endBox">终点</div>
    <Connector v-if="startBox && endBox" :from="startBox" :to="endBox" arrow="end" />
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import Connector from '@runtime-kit/public/components/primitives/Connector.v1.vue'

const startBox = ref<HTMLElement | null>(null)
const endBox = ref<HTMLElement | null>(null)
</script>
```

### 使用约束

- `from` 和 `to` 指向的元素必须已经渲染。
- 外层容器应具备稳定定位上下文，通常使用 `position: relative`。
- 组件会监听窗口尺寸、滚动、元素尺寸和部分 DOM 属性变化。
- 不单独提供组件预览 artifact，应在页面预览或项目预览中验证。
- Agent 默认不应推荐该能力，除非用户明确需要 DOM 连线、流程图节点连线或架构图节点连线。
- 根 `<svg>` 上的 `data-runtime-kit-connector="v1"` 是 PPTX 导出识别紧边界的显式契约，不属于样式，详见 [PPTX 导出 DOM 契约](./pptx-export-dom-contract.md)。

### 禁止用法

- 不要用它绘制普通分割线或静态装饰线。
- 不要删除或改名根 `<svg>` 上的 `data-runtime-kit-connector`，否则连接线在 PPTX 中会按整块画布容器定位并产生偏移。
- 不要在新代码中使用旧路径 `@runtime-kit/components/primitives/Connector.vue`。
- 不要引用 `@runtime-kit/internal/...` 实现连线。
- 不要引用未带 `.vN` 的 `@runtime-kit/public/...` 路径。

---

## 目录能力使用说明

Runtime Kit 不再把 `TableOfContents` 作为推荐公开 UI 组件。目录的视觉结构、列数、序号格式、点线、字号和交互样式应由 Backend/Agent 在页面源码中生成；Runtime Kit 只通过 `useRouteCatalog` 提供当前项目的路由目录数据。

### 1. 使用场景

适合使用 `useRouteCatalog` 的场景：

- 根据当前 Runtime 路由配置生成目录页。
- 在自定义导航中按页码排序展示页面。
- 根据路径、名称或页码查询页面信息。

不适合交给 Runtime Kit 的内容：

- 目录 UI 组件。
- 双列/三列布局。
- 序号圆点、虚线、章节样式。
- 目录页整体模板。

### 2. 基础用法

```vue
<script setup lang="ts">
import DefaultContainer from '@runtime-kit/public/components/page/layout/DefaultContainer.v1.vue'
import { useRouteCatalog } from '@runtime-kit/public/composables/page/useRouteCatalog.v1'

const { catalogItems } = useRouteCatalog()
</script>

<template>
  <DefaultContainer>
    <main class="relative h-full p-20">
      <h1 class="mb-12 text-5xl font-bold">目录</h1>
      <ol class="space-y-5">
        <li
          v-for="(item, index) in catalogItems"
          :key="item.id"
          class="flex items-baseline gap-6"
        >
          <span class="w-12 text-right font-bold">{{ index + 1 }}</span>
          <span class="flex-1">{{ item.title }}</span>
          <span>{{ item.pageNumber }}</span>
        </li>
      </ol>
    </main>
  </DefaultContainer>
</template>
```

### 3. 可用数据和函数

`useRouteCatalog()` 返回：

| 字段 | 说明 |
| --- | --- |
| `visibleRoutes` | 未隐藏路由信息 |
| `routesByOrder` | 按 order 排序的路由 |
| `routesByPageNumber` | 按 pageNumber 排序的路由 |
| `catalogItems` | 适合目录消费的简化条目 |
| `minPageNumber` | 最小页码 |
| `maxPageNumber` | 最大页码 |
| `getPageNumberByName` | 按名称查询页码 |
| `getPageNumberByPath` | 按路径查询页码 |
| `getRouteInfoByName` | 按名称查询路由信息 |
| `getRouteInfoByPageNumber` | 按页码查询路由信息 |
| `getRouteInfoByPath` | 按路径查询路由信息 |

`catalogItems` 的条目结构：

```ts
interface RuntimeKitRouteCatalogItem {
  id: string
  title: string
  path: string
  order: number
  pageNumber?: number
  parentPath?: string
}
```

### 4. 可点击目录

如果目录需要点击跳转，可以配合 `vue-router` 使用。跳转按钮和样式仍由页面源码生成。

```vue
<script setup lang="ts">
import { useRouter } from 'vue-router'
import { useRouteCatalog } from '@runtime-kit/public/composables/page/useRouteCatalog.v1'

const router = useRouter()
const { catalogItems } = useRouteCatalog()

function go(path: string) {
  router.push(path)
}
</script>

<template>
  <button
    v-for="item in catalogItems"
    :key="item.id"
    type="button"
    @click="go(item.path)"
  >
    {{ item.title }}
  </button>
</template>
```

### 5. 约束

- 目录数据依赖 Runtime 路由配置。
- `useRouteCatalog` 只提供数据，不负责目录 UI。
- Backend/Agent 不应为了隔离组件预览伪造业务路由。
- 新页面不应再引用旧路径 `@runtime-kit/components/...`。
- 页面源码不应引用 `@runtime-kit/internal/...`。
- 页面源码不应引用未带 `.vN` 的 `@runtime-kit/public/...` 路径。
