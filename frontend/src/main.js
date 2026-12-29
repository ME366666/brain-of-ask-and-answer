import { createApp } from 'vue'
import App from './App.vue'
import './style.css'
document.documentElement.dataset.theme = localStorage.getItem('qa.theme') === 'dark' ? 'dark' : 'light'
createApp(App).mount('#app')
