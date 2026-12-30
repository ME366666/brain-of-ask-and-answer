<script setup>
import { ref, nextTick } from 'vue'
const dialog = ref(),
  source = ref(null)
async function open(data) {
  source.value = data
  await nextTick()
  if (!dialog.value) return
  dialog.value.showModal()
  dialog.value.querySelector('mark')?.scrollIntoView({ block: 'center' })
}
defineExpose({ open })
</script>

<template>
  <dialog ref="dialog" aria-labelledby="source-title" @close="source = null">
    <template v-if="source">
      <div class="bar">
        <strong id="source-title">{{ source.title }} · {{ source.location }}</strong>
        <button class="link" @click="dialog.close()">关闭</button>
      </div>
      <p v-if="source.passages">已标出引用条款，前后各展示最多三个相邻片段。</p>
      <p v-else>
        知识中枢已核对原文<span v-if="source.document_version"> · 版本 {{ source.document_version }}</span>
      </p>
      <component
        v-for="c in source.passages || [source]"
        :key="c.chunk_id"
        :is="c.chunk_id === source.chunk_id ? 'mark' : 'div'"
        class="passage"
      >
        <strong>{{ c.location }}</strong>
        <div>{{ c.text }}</div>
      </component>
      <details v-if="source.parent_content">
        <summary>查看上级段落</summary>
        {{ source.parent_content }}
      </details>
    </template>
  </dialog>
</template>

<style scoped>
dialog {
  width:min(510px,96vw); margin:0 0 0 auto; height:100dvh; max-height:100dvh;
  border: 0;
  border-radius:18px 0 0 18px;
  color: inherit;
  padding: 0 22px 22px;
  overflow-wrap: anywhere;
}
dialog::backdrop {
  background: #14151c24;
}
.bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 15px 0;
  border-bottom: 1px solid var(--line);
  position: sticky;
  top: 0;
  background:var(--page);
}
.bar button {
  flex: none;
}
p {
  font-size: 14px;
  color: var(--muted);
}
.passage {
  display: block;
  white-space: pre-wrap;
  padding: 15px;
  line-height: 1.85;
  scroll-margin-top: 70px;
}
mark {
  background:var(--tint);
  border-left: 3px solid var(--accent);
  color: inherit;
  border-radius: 6px;
}
</style>
