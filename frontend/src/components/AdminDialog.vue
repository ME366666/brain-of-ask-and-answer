<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { X } from 'lucide-vue-next'

const props = defineProps({ title: String, busy: Boolean })
const emit = defineEmits(['close'])
const dialog = ref()
function close() {
  if (!props.busy) emit('close')
}
onMounted(() => dialog.value.showModal())
onBeforeUnmount(() => dialog.value.close())
</script>

<template>
  <dialog ref="dialog" class="admin-dialog" :aria-label="title" @cancel.prevent="close" @click.self="close">
    <div class="dialog-body">
      <div class="dialog-title">
        <h2>{{ title }}</h2>
        <button class="icon-btn" type="button" aria-label="关闭" :disabled="busy" @click="close"><X /></button>
      </div>
      <slot />
    </div>
  </dialog>
</template>
