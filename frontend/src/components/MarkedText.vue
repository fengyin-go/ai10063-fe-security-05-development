<template>
  <span class="marked-text" :data-testid="testid || 'marked-text'" :data-marked="text">
    <template v-for="(node, index) in nodes" :key="index">
      <span v-if="node.kind === 'text'" class="mt-text">{{ node.text }}</span>
      <span v-else-if="node.kind === 'del-open'" class="mt-token mt-del-token" data-token-tag="del-open">{{ node.text }}</span>
      <del v-else-if="node.kind === 'del'" class="mt-del" data-marker="del">{{ node.text }}</del>
      <span v-else-if="node.kind === 'del-close'" class="mt-token mt-del-token mt-close" data-token-tag="del-close">{{ node.text }}</span>
      <span v-else-if="node.kind === 'add-open'" class="mt-token mt-add-token" data-token-tag="add-open">{{ node.text }}</span>
      <ins v-else-if="node.kind === 'add'" class="mt-add" data-marker="add">{{ node.text }}</ins>
      <span v-else-if="node.kind === 'add-close'" class="mt-token mt-add-token mt-close" data-token-tag="add-close">{{ node.text }}</span>
    </template>
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'

/**
 * 安全渲染规范标记文字。
 * 标记记号（〔删〕…〔/删〕、〔增〕…〔/增〕）作为可见记号节点保留，
 * 因此根节点 textContent 与保存的字符串逐字一致（列表/复制/CSV 同文同序）；
 * 合同原文里的尖括号、实体、标签示例全部走文本插值，不可能变成真实元素。
 */
const props = defineProps<{ text: string; testid?: string }>()

type NodeKind = 'text' | 'del-open' | 'del-close' | 'add-open' | 'add-close' | 'del' | 'add'
interface MarkNode {
  kind: NodeKind
  text: string
}

const TOKEN_RE = /〔(?:删|增)(?:\/)?〕/g

const nodes = computed<MarkNode[]>(() => {
  const source = props.text ?? ''
  const raw: MarkNode[] = []
  let pos = 0
  for (const match of source.matchAll(TOKEN_RE)) {
    const start = match.index ?? 0
    if (start > pos) raw.push({ kind: 'text', text: source.slice(pos, start) })
    const token = match[0]
    if (token === '〔删〕') raw.push({ kind: 'del-open', text: token })
    else if (token === '〔/删〕') raw.push({ kind: 'del-close', text: token })
    else if (token === '〔增〕') raw.push({ kind: 'add-open', text: token })
    else raw.push({ kind: 'add-close', text: token })
    pos = start + token.length
  }
  if (pos < source.length) raw.push({ kind: 'text', text: source.slice(pos) })

  // 把开/闭记号之间的内容折叠为 del/add 内容节点，记号节点原样保留。
  const folded: MarkNode[] = []
  let stack: Array<'del' | 'add'> = []
  let buffer: string[] = []
  const flushBuffer = () => {
    if (buffer.length) {
      if (stack.length) folded.push({ kind: stack[stack.length - 1], text: buffer.join('') })
      else folded.push({ kind: 'text', text: buffer.join('') })
    }
    buffer = []
  }
  for (const node of raw) {
    if (node.kind === 'del-open' || node.kind === 'add-open') {
      flushBuffer()
      folded.push(node)
      stack.push(node.kind === 'del-open' ? 'del' : 'add')
    } else if (node.kind === 'del-close' || node.kind === 'add-close') {
      flushBuffer()
      stack.pop()
      folded.push(node)
    } else if (stack.length) {
      buffer.push(node.text)
    } else {
      folded.push(node)
    }
  }
  flushBuffer()
  return folded
})
</script>

<style scoped>
.marked-text {
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.7;
}
.mt-token {
  font-family: 'IBM Plex Mono', ui-monospace, monospace;
  font-size: 0.82em;
  font-weight: 700;
  padding: 0 2px;
  border-radius: 4px;
  white-space: nowrap;
}
.mt-del-token {
  color: #9b1c1c;
  background: #fde8e8;
  border: 1px solid #f3b4b4;
}
.mt-add-token {
  color: #166534;
  background: #e7f6ec;
  border: 1px solid #a7d8b8;
}
.mt-del {
  color: #9b1c1c;
  background: #fdecec;
  text-decoration: line-through;
  text-decoration-thickness: 2px;
  border-radius: 3px;
  padding: 0 2px;
}
.mt-add {
  color: #14532d;
  background: #e8f7ee;
  text-decoration: underline;
  text-decoration-color: #16a34a;
  text-decoration-thickness: 2px;
  border-radius: 3px;
  padding: 0 2px;
}
</style>
