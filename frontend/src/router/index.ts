/** 合同审查工作台的业务类型定义。 */
import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import DiffDeskView from '@/views/DiffDeskView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 差异摘录签收与修订迁入专用工作台（静态路径优先于 :moduleKey 动态路由）。
    { path: '/diff-desk', name: 'diff-desk', component: DiffDeskView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
