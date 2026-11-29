import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import CaseView from '@/views/CaseView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/case/:ref?', name: 'case', component: CaseView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
