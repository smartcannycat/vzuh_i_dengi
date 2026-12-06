import { createPinia } from 'pinia'
import { createApp, defineAsyncComponent } from 'vue'
import { entryLocation } from './entry'
import './transitions.css'
import './base.css'

const entry = entryLocation(location.href)
if (entry.href !== location.href) history.replaceState(history.state, '', entry)

const Page =
  entry.pathname === '/'
    ? defineAsyncComponent(() => import('./landing/LandingPage.vue'))
    : defineAsyncComponent(() => import('./App.vue'))

createApp(Page).use(createPinia()).mount('#app')
