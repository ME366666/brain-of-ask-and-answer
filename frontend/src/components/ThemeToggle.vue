<script setup>
import { Moon, Sun } from 'lucide-vue-next'
import { ref } from 'vue'

const dark = ref(document.documentElement.dataset.theme === 'dark')
function toggle() {
  dark.value = !dark.value
  const theme = dark.value ? 'dark' : 'light'
  document.documentElement.dataset.theme = theme
  localStorage.setItem('qa.theme', theme)
}
</script>

<template>
  <button type="button" class="icon-btn" :aria-label="dark ? '切换到浅色模式' : '切换到深色模式'"
    :title="dark ? '切换到浅色模式' : '切换到深色模式'" @click="toggle">
    <Sun v-if="dark" /><Moon v-else />
  </button>
</template>
