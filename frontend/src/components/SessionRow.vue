<script setup>
import { MessageSquare, Trash2 } from 'lucide-vue-next'

defineProps(['item', 'library', 'current', 'busy'])
defineEmits(['open', 'delete'])
</script>

<template>
  <div class="session-row" :class="{selected:current}">
    <button class="side-row" :disabled="busy" :aria-current="current"
            :title="item.title + ' · ' + library" @click="$emit('open', item)">
      <MessageSquare /><span class="truncate">{{ item.title }}</span><slot />
    </button>
    <button class="icon-btn delete-session" title="删除会话" :aria-label="'删除会话「' + item.title + '」'"
            :disabled="busy" @click="$emit('delete', item)"><Trash2 /></button>
  </div>
</template>
