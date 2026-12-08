<template>
  <section class="diff-desk page" data-testid="diff-desk" :data-operator="operator">
    <header class="page-head desk-head">
      <div>
        <h2>差异摘录签收 · 修订迁入工作台</h2>
        <p class="page-desc">
          比对报告的增删标记以无害纯文本记号保存并逐字显示；圈选原段发起修订，接单核验、签收与跨版本迁入、发布门槛都在此完成。
        </p>
      </div>
      <div class="page-actions desk-operator-bar">
        <label class="operator-field">
          <span>当前经办人</span>
          <input
            v-model="operator"
            data-testid="desk-operator"
            class="operator-input"
            placeholder="甲 / 乙 / 经办人"
            @change="persistOperator"
          />
        </label>
        <button type="button" class="btn role-btn" data-testid="role-甲" @click="setOperator('甲')">切换为甲</button>
        <button type="button" class="btn role-btn" data-testid="role-乙" @click="setOperator('乙')">切换为乙</button>
        <button type="button" class="btn" data-testid="load-sample" :disabled="busy === 'sample'" @click="loadSample">
          载入“两段三日”示例
        </button>
        <button type="button" class="btn" data-testid="refresh-state" @click="reload">刷新</button>
        <button type="button" class="btn ghost" data-testid="reset-workflow" @click="resetAll">重置工作流数据</button>
      </div>
    </header>

    <p v-if="message" class="desk-message" :class="{ error: message.error }" data-testid="desk-message" aria-live="polite">
      {{ message.text }}
    </p>

    <!-- 1. 新建对照 -->
    <section class="desk-panel" data-testid="create-report-panel">
      <h3>① 新建合同对照（两段都含“三日”）</h3>
      <div class="create-grid">
        <label class="create-col">
          <span>原合同文本</span>
          <textarea
            v-model="origText"
            data-testid="orig-contract-text"
            rows="6"
            placeholder="第一段含第一处“三日”；第二段含第二处“三日”，并可写入 &lt;尖括号&gt;、&amp;实体; 与 &lt;p&gt; 标签示例"
          ></textarea>
        </label>
        <label class="create-col">
          <span>新合同文本</span>
          <textarea
            v-model="revText"
            data-testid="revised-contract-text"
            rows="6"
            placeholder="把第二处“三日”改为“五日”，其余保持一致"
          ></textarea>
        </label>
      </div>
      <div class="create-foot">
        <label class="name-field">
          <span>报告名称（可选）</span>
          <input v-model="reportName" data-testid="report-name" placeholder="两段三日对照" />
        </label>
        <button type="button" class="btn primary" data-testid="generate-report" :disabled="busy === 'report'" @click="generateReport">
          生成比对报告（保存增删标记）
        </button>
      </div>
    </section>

    <!-- 2. 比对报告与标记摘要 -->
    <section class="desk-panel" data-testid="report-list-panel">
      <h3>② 比对报告 · 差异摘要（重新打开仍以标记原文显示）</h3>
      <p class="panel-hint">列表文字、复制结果与 CSV 导出使用同一段带标记文字，顺序一致。</p>
      <div v-if="!reports.length" class="empty-state">尚无工作流报告，可在上方新建对照或载入示例。</div>
      <article v-for="report in reports" :key="report.id" class="report-card" :data-testid="`report-card-${report.id}`">
        <header class="card-head">
          <strong data-testid="report-code">{{ report.code }}</strong>
          <span class="card-title">{{ report.title }}</span>
          <span class="status-chip" :data-status="report.status">{{ report.status }}</span>
          <span class="card-meta">{{ report.original_contract_no }} → {{ report.new_contract_no }}</span>
        </header>
        <MarkedText :text="report.marker_text || ''" :testid="`report-marker-${report.id}`" class="summary-marked" />
        <footer class="card-actions">
          <button type="button" class="btn primary" :data-testid="`open-preview-${report.id}`" @click="openPreview(report.id)">
            预览并鼠标圈选原段
          </button>
          <button type="button" class="btn" :data-testid="`copy-report-${report.id}`" @click="copy(report.marker_text)">
            复制标记摘要
          </button>
          <span class="card-meta">镜像比对报告行 #{{ report.mirror_report_id }}</span>
        </footer>
      </article>
    </section>

    <!-- 3. 可签收差异摘录 -->
    <section class="desk-panel" data-testid="excerpt-list-panel">
      <h3>③ 可签收的差异摘录</h3>
      <div class="panel-toolbar">
        <p class="panel-hint">每条变更段就是一份可签收摘录；合同自带的尖括号、实体与标签示例只作为文字。</p>
        <button type="button" class="btn" data-testid="export-excerpts-csv" @click="exportCsv">导出摘录 CSV</button>
      </div>
      <div v-if="!excerpts.length" class="empty-state">暂无差异摘录。</div>
      <article v-for="exc in excerpts" :key="exc.id" class="excerpt-card" :data-testid="`excerpt-card-${exc.id}`">
        <header class="card-head">
          <strong data-testid="excerpt-code">{{ exc.code }}</strong>
          <span class="card-meta">报告 {{ reportCode(exc.report_id) }} · 第{{ exc.paragraph_index + 1 }}段</span>
          <span v-if="exc.signed_by" class="sign-badge" :data-testid="`signed-by-${exc.id}`">
            已签收：{{ exc.signed_by }}（{{ exc.signed_at }}）
          </span>
          <span v-else class="sign-badge unsigned">未签收</span>
        </header>
        <MarkedText :text="exc.marked_text || ''" :testid="`excerpt-marker-${exc.id}`" class="summary-marked" />
        <footer class="card-actions">
          <button
            type="button"
            class="btn primary"
            :data-testid="`locate-excerpt-${exc.id}`"
            @click="locateExcerpt(exc)"
          >
            定位原段（预览圈选）
          </button>
          <button
            type="button"
            class="btn"
            :data-testid="`sign-excerpt-${exc.id}`"
            :disabled="busy === `sign-${exc.id}`"
            @click="signExcerpt(exc)"
          >
            以「{{ operator || '经办人' }}」签收该摘录
          </button>
          <button type="button" class="btn" :data-testid="`copy-excerpt-${exc.id}`" @click="copy(exc.marked_text)">
            复制摘录文字
          </button>
          <button
            v-if="appsByExcerpt[exc.id]"
            type="button"
            class="link-btn"
            :data-testid="`open-application-${appsByExcerpt[exc.id].id}`"
            @click="scrollToApp(appsByExcerpt[exc.id].id)"
          >
            查看关联修订单 {{ appsByExcerpt[exc.id].code }}
          </button>
        </footer>
      </article>
    </section>

    <!-- 4. 修订单 / 接单核验 -->
    <section class="desk-panel" data-testid="application-list-panel">
      <h3>④ 修订申请与接单核验（同段只受理一次）</h3>
      <div v-if="!applications.length" class="empty-state">暂无修订单：在预览中圈选差异处后发起修订。</div>
      <article v-for="app in applications" :key="app.id" class="app-card" :data-testid="`application-card-${app.id}`">
        <header class="card-head">
          <strong data-testid="app-code">{{ app.code }}</strong>
          <span class="card-title">{{ app.title }}</span>
          <span class="status-chip" :data-status="app.status" :data-testid="`app-status-${app.id}`">{{ app.status }}</span>
        </header>
        <dl class="meta-grid">
          <div><dt>来源报告</dt><dd>{{ app.report_code }} / {{ app.excerpt_code }}</dd></div>
          <div><dt>圈选位置</dt><dd :data-testid="`app-anchor-${app.id}`">
            第{{ app.paragraph_index + 1 }}段「{{ app.anchor?.token }}」（全篇第{{ app.anchor?.global_ordinal ?? app.anchor?.para_ordinal }}处，段内第{{ app.anchor?.para_ordinal }}处）
          </dd></div>
          <div><dt>发起人 / 接单人</dt><dd><span :data-testid="`app-operator-${app.id}`">{{ app.operator }}</span> / <span :data-testid="`app-assignee-${app.id}`">{{ app.assignee }}</span></dd></div>
          <div><dt>冻结版本</dt><dd>{{ app.frozen?.version_code }} / {{ app.frozen?.version_label }}，摘要 {{ app.frozen?.hash }}</dd></div>
        </dl>

        <div class="app-actions">
          <button type="button" class="btn primary" :data-testid="`open-frozen-${app.id}`" @click="openFrozen(app)">
            打开当时圈到的原段（冻结快照）
          </button>
          <button type="button" class="btn" :data-testid="`accept-freeze-${app.id}`" :disabled="busy === `accept-${app.id}`" @click="acceptFreeze(app)">
            接单人接单（按冻结版本交付）
          </button>
        </div>

        <div class="verify-row">
          <label class="version-pick">
            <span>接单时核实当前版本</span>
            <select v-model.number="verifyVersion[app.id]" :data-testid="`verify-version-${app.id}`">
              <option v-for="v in versions" :key="v.id" :value="v.id">{{ v.code }} · {{ v.name }} · {{ v.version_label }}（{{ roleLabel(v.role) }}）</option>
            </select>
          </label>
          <button type="button" class="btn" :data-testid="`verify-current-${app.id}`" @click="verifyCurrent(app)">
            核实能否对应同一处
          </button>
          <button type="button" class="btn" :data-testid="`accept-current-${app.id}`" @click="acceptCurrent(app)">
            按当前核验结果接单
          </button>
        </div>
        <div v-if="app.last_verify" class="verify-result" :class="app.last_verify.status === '已对应' ? 'ok' : 'pending'" :data-testid="`verify-result-${app.id}`">
          <p class="verify-head">
            核验结论：<strong>{{ app.last_verify.status }}</strong>（{{ app.last_verify.match }}）— {{ app.last_verify.reason }}
          </p>
          <p v-if="app.last_verify.location" class="verify-loc" :data-testid="`verify-location-${app.id}`">
            定位：{{ app.last_verify.location.description }}
          </p>
          <ul v-if="app.last_verify.status === '待核'" class="candidate-list" :data-testid="`candidate-list-${app.id}`">
            <li v-for="(c, i) in app.last_verify.candidates" :key="i" :data-testid="`candidate-${app.id}-${i}`">
              候选第{{ c.paragraph_index + 1 }}段（相似度 {{ c.similarity }}）：{{ c.text.slice(0, 60) }}
              <em v-if="c.same_text">——含同文片段，但与圈选段不能确认同一处，不跳转</em>
            </li>
          </ul>
        </div>

        <div class="migration-create">
          <h4>把这笔未执行修订迁入将要发布的新版（两张资格对应同一笔修订 {{ app.code }}）</h4>
          <div class="verify-row">
            <label class="version-pick">
              <span>目标新版</span>
              <select v-model.number="migrationTarget[app.id]" :data-testid="`migration-target-${app.id}`">
                <option v-for="v in versions" :key="v.id" :value="v.id">{{ v.code }} · {{ v.name }} · {{ v.version_label }}（{{ roleLabel(v.role) }}）</option>
              </select>
            </label>
            <label class="assignee-pick">
              <span>迁入待办人</span>
              <input v-model="migrationAssignee[app.id]" :data-testid="`migration-assignee-input-${app.id}`" placeholder="乙" />
            </label>
          </div>
          <div class="app-actions">
            <button
              type="button"
              class="btn primary"
              :data-testid="`create-migration-approve-${app.id}`"
              @click="createMigration(app, 'approve')"
            >
              甲核准原摘录，生成必须由乙完成的迁入件
            </button>
            <button type="button" class="btn" :data-testid="`transfer-app-${app.id}`" @click="createMigration(app, 'transfer')">
              甲当场转交乙（乙重验后直接签发）
            </button>
            <span class="card-meta" :data-testid="`app-excerpt-signed-${app.id}`">
              原摘录签收：{{ excerptById(app.excerpt_id)?.signed_by || '尚未签收' }}
            </span>
          </div>
        </div>
      </article>
    </section>

    <!-- 5. 迁入件 -->
    <section class="desk-panel" data-testid="migration-list-panel">
      <h3>⑤ 迁入件 · 乙重验新版选区并落地修订</h3>
      <div v-if="!migrations.length" class="empty-state">暂无迁入件。</div>
      <article v-for="m in migrations" :key="m.id" class="migration-card" :data-testid="`migration-card-${m.id}`">
        <header class="card-head">
          <strong data-testid="migration-code">{{ m.code }}</strong>
          <span class="route-chip" :data-route="m.route">{{ m.route === 'transfer' ? '当场转交' : '核准生成' }}</span>
          <span class="status-chip" :data-status="m.status" :data-testid="`migration-status-${m.id}`">{{ m.status }}</span>
        </header>
        <dl class="meta-grid">
          <div><dt>对应修订单</dt><dd>{{ m.app_code }}（同一笔未执行修订）</dd></div>
          <div><dt>签发/转交人</dt><dd :data-testid="`migration-creator-${m.id}`">{{ m.creator }}</dd></div>
          <div><dt>待办人</dt><dd :data-testid="`migration-assignee-${m.id}`">{{ m.assignee }}</dd></div>
          <div><dt>目标新版</dt><dd>{{ m.target_version_label }}（版本 #{{ m.target_version_id }}）</dd></div>
          <div v-if="m.issued_by"><dt>直接签发人</dt><dd :data-testid="`migration-issued-${m.id}`">{{ m.issued_by }} · {{ m.issued_at }}</dd></div>
        </dl>
        <div class="app-actions">
          <button type="button" class="btn" :data-testid="`reverify-migration-${m.id}`" @click="reverify(m)">
            {{ m.assignee }} 重验新版选区
          </button>
          <button type="button" class="btn primary" :data-testid="`apply-migration-${m.id}`" @click="apply(m)">
            执行迁入（落到现行合同）
          </button>
          <button type="button" class="btn primary" :data-testid="`issue-migration-${m.id}`" @click="issue(m)">
            {{ m.assignee }} 重验新版选区后直接签发
          </button>
        </div>
        <div v-if="m.reverify" class="verify-result" :class="m.reverify.status === '已对应' ? 'ok' : 'pending'" :data-testid="`migration-reverify-${m.id}`">
          重验：<strong>{{ m.reverify.status }}</strong>（{{ m.reverify.match }}）— {{ m.reverify.reason }}
          <span v-if="m.reverify.location">；定位 {{ m.reverify.location.description }}</span>
        </div>
        <div v-if="m.applied?.final_location" class="final-location" :data-testid="`migration-location-${m.id}`">
          最终改动位置：{{ m.applied.final_location.description }}（操作人 {{ m.applied.by }}）
        </div>
      </article>
    </section>

    <!-- 6. 发布单 -->
    <section class="desk-panel" data-testid="publish-list-panel">
      <h3>⑥ 发布单 · 同一新版实际发布的门槛</h3>
      <div class="publish-create">
        <label class="version-pick">
          <span>选择将要发布的现行新版</span>
          <select v-model.number="pubVersionId" data-testid="pub-version">
            <option v-for="v in versions" :key="v.id" :value="v.id">{{ v.code }} · {{ v.name }} · {{ v.version_label }}（{{ roleLabel(v.role) }}）</option>
          </select>
        </label>
        <button type="button" class="btn primary" data-testid="create-publish" @click="createPublish">创建发布单并核验门槛</button>
      </div>
      <div v-if="!publishOrders.length" class="empty-state">暂无发布单。</div>
      <article v-for="p in publishOrders" :key="p.id" class="publish-card" :data-testid="`publish-card-${p.id}`">
        <header class="card-head">
          <strong data-testid="pub-code">{{ p.code }}</strong>
          <span class="card-title">{{ p.title }}</span>
          <span class="status-chip" :data-status="p.status" :data-testid="`pub-status-${p.id}`">{{ p.status }}</span>
        </header>
        <dl class="meta-grid">
          <div><dt>签发人</dt><dd :data-testid="`pub-issuer-${p.id}`">{{ p.issuer || '—（尚未签发）' }}</dd></div>
          <div><dt>待办人</dt><dd :data-testid="`pub-todo-${p.id}`">{{ p.todo_assignee || '—' }}</dd></div>
          <div><dt>发布版本</dt><dd>{{ p.version_name }} {{ p.version_label }}</dd></div>
        </dl>
        <div v-if="p.final_locations?.length" class="pub-locations" :data-testid="`pub-location-${p.id}`">
          <p v-for="(loc, i) in p.final_locations" :key="i">最终改动位置：{{ loc.description }}</p>
        </div>
        <ul v-if="p.blockers?.length" class="blocker-list" :data-testid="`pub-blockers-${p.id}`">
          <li v-for="(b, i) in p.blockers" :key="i">{{ b }}</li>
        </ul>
        <div class="app-actions">
          <button type="button" class="btn primary" :data-testid="`attempt-publish-${p.id}`" @click="attemptPublish(p)">
            以「{{ operator || '签发人' }}」用该新版尝试发布
          </button>
          <span class="card-meta" :data-testid="`pub-message-${p.id}`">{{ p.last_attempt_at ? `最近尝试：${p.last_attempt_by} @ ${p.last_attempt_at}` : '' }}</span>
        </div>
      </article>
    </section>

    <!-- 复制结果（与列表/CSV 同一段文字） -->
    <output v-if="copiedText" class="copy-result" data-testid="copy-result" aria-live="polite">
      <span class="copy-result-label">复制结果（与列表、CSV 文字顺序一致）：</span>
      <span class="copy-result-text">{{ copiedText }}</span>
    </output>

    <!-- 预览圈选模态 -->
    <div v-if="previewReport" class="modal-backdrop desk-modal-backdrop" data-testid="preview-modal" @click.self="closePreview">
      <div class="modal desk-modal" role="dialog" aria-modal="true" aria-label="合同预览与圈选">
        <header class="modal-head">
          <h3>预览对照：{{ previewReport.code }} {{ previewReport.title }}</h3>
          <button type="button" class="btn ghost" data-testid="close-preview" @click="closePreview">关闭</button>
        </header>
        <p class="panel-hint">在原合同段落中用鼠标圈选第二处“三日”（即被改为“五日”的差异标记），也可直接点击增删标记完成圈选。</p>
        <div class="preview-scroll" data-testid="preview-body">
          <div
            v-for="row in previewRows"
            :key="row.para.index"
            class="pv-paragraph"
            :data-paragraph-index="row.para.index"
            @mouseup="onParagraphMouseUp($event, row.para.index)"
          >
            <span class="pv-para-no">第{{ row.para.index + 1 }}段</span>
            <template v-if="row.excerpt">
              <template v-for="(seg, si) in row.excerpt.segments" :key="si">
                <span v-if="seg.type === 'text'" class="pv-seg">{{ seg.text }}</span>
                <del
                  v-else-if="seg.type === 'del'"
                  class="pv-del circle-target"
                  :class="{ 'is-circled': isCircledSegment(row.excerpt.id, seg) }"
                  :data-testid="`circle-target-${row.excerpt.id}-${si}`"
                  data-circle-target="1"
                  :data-excerpt-id="row.excerpt.id"
                  :data-para-index="row.para.index"
                  :data-token="seg.text"
                  :data-start="seg.start"
                  :data-end="seg.end"
                  @click="pickTarget($event, row.excerpt, row.para.index, seg)"
                >{{ seg.text }}</del>
                <ins v-else-if="seg.type === 'add'" class="pv-add">{{ seg.text }}</ins>
              </template>
            </template>
            <span v-else class="pv-plain">{{ row.para.text }}</span>
          </div>
        </div>
        <div class="circle-panel" data-testid="circle-panel">
          <p v-if="circle" class="circle-info" data-testid="circle-info">
            已圈选：第{{ circle.paragraphIndex + 1 }}段「{{ circle.token }}」
            <template v-if="circle.start !== undefined">（原段字符 {{ circle.start }}–{{ circle.end }}）</template>
            <span class="circle-mark">◯</span>
          </p>
          <p v-else class="circle-empty" data-testid="circle-info">尚未圈选：请在上方鼠标拖选第二处“三日”，或点击红色删除标记。</p>
          <div class="circle-form">
            <label class="assignee-pick">
              <span>接单人</span>
              <input v-model="circleAssignee" data-testid="circle-assignee" placeholder="乙" />
            </label>
            <button
              type="button"
              class="btn primary"
              data-testid="submit-application"
              :disabled="!circle || busy === 'app'"
              @click="submitApplication"
            >
              从圈选发起修订
            </button>
          </div>
          <p v-if="createdApp" class="created-banner" data-testid="application-created">
            修订申请 {{ createdApp.code }} 已受理，圈选版本已冻结随单交付，接单人 {{ createdApp.assignee }}。
            <button type="button" class="link-btn" :data-testid="`goto-application-${createdApp.id}`" @click="closePreview(); scrollToApp(createdApp.id)">
              前往接单工作台
            </button>
          </p>
        </div>
      </div>
    </div>

    <!-- 冻结原段模态 -->
    <div v-if="frozenApp" class="modal-backdrop desk-modal-backdrop" data-testid="frozen-modal" @click.self="frozenApp = null">
      <div class="modal desk-modal frozen-modal" role="dialog" aria-modal="true" aria-label="冻结圈选原段">
        <header class="modal-head">
          <h3>当时圈到的原段 · {{ frozenApp.code }}</h3>
          <button type="button" class="btn ghost" data-testid="close-frozen" @click="frozenApp = null">关闭</button>
        </header>
        <p class="panel-hint" data-testid="frozen-meta">
          冻结版本 {{ frozenApp.frozen?.version_code }} / {{ frozenApp.frozen?.version_label }}
          （哈希 {{ frozenApp.frozen?.hash }}，冻结于 {{ frozenApp.frozen?.frozen_at }}）；
          圈选锚点：第{{ frozenApp.paragraph_index + 1 }}段「{{ frozenApp.anchor?.token }}」。
        </p>
        <div class="frozen-paragraph" data-testid="frozen-paragraph">
          <span class="pv-para-no">第{{ frozenApp.paragraph_index + 1 }}段（冻结原文）</span>
          <p class="frozen-text">
            <template v-for="(part, i) in frozenParts(frozenApp)" :key="i">
              <mark v-if="i === 1" class="frozen-circle" :data-testid="`frozen-circle-${frozenApp.id}`">{{ part }}</mark>
              <span v-else>{{ part }}</span>
            </template>
          </p>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import MarkedText from '@/components/MarkedText.vue'
import { copyText, diffApi } from '@/api/diff-desk'

type Row = Record<string, any>

const route = useRoute()

const state = ref<{
  versions: Row[]
  reports: Row[]
  excerpts: Row[]
  applications: Row[]
  qualifications: Row[]
  migrations: Row[]
  publish_orders: Row[]
} | null>(null)

const operator = ref(localStorage.getItem('diff-desk-operator') || '甲')
const message = ref<{ text: string; error: boolean } | null>(null)
const copiedText = ref('')
const busy = ref('')
let messageTimer: ReturnType<typeof setTimeout> | undefined

const origText = ref('')
const revText = ref('')
const reportName = ref('')

const previewReportId = ref<number | null>(null)
const previewReport = ref<Row | null>(null)
const circle = ref<{
  reportId: number
  excerptId: number
  paragraphIndex: number
  token: string
  selectedText: string
  start?: number
  end?: number
} | null>(null)
const circleAssignee = ref('乙')
const createdApp = ref<Row | null>(null)
const frozenApp = ref<Row | null>(null)

const verifyVersion = reactive<Record<number, number>>({})
const migrationTarget = reactive<Record<number, number>>({})
const migrationAssignee = reactive<Record<number, string>>({})
const pubVersionId = ref<number | undefined>(undefined)

const versions = computed<Row[]>(() => state.value?.versions ?? [])
const reports = computed<Row[]>(() => [...(state.value?.reports ?? [])].sort((a, b) => b.id - a.id))
const excerpts = computed<Row[]>(() => state.value?.excerpts ?? [])
const applications = computed<Row[]>(() => [...(state.value?.applications ?? [])].sort((a, b) => b.id - a.id))
const migrations = computed<Row[]>(() => [...(state.value?.migrations ?? [])].sort((a, b) => b.id - a.id))
const publishOrders = computed<Row[]>(() => [...(state.value?.publish_orders ?? [])].sort((a, b) => b.id - a.id))

const previewParagraphs = computed<Row[]>(() => previewReport.value?.versions?.original?.paragraphs ?? [])
const previewRows = computed(() =>
  previewParagraphs.value.map((para) => ({ para, excerpt: excerptForParagraph(para.index) })),
)
const appsByExcerpt = computed<Record<number, Row>>(() =>
  Object.fromEntries(applications.value.map((app) => [app.excerpt_id, app])),
)

function roleLabel(role: string): string {
  return { original: '原合同基线', revised: '对照新稿', current: '待发布现行新版' }[role] ?? role
}

function persistOperator() {
  localStorage.setItem('diff-desk-operator', operator.value)
}
function setOperator(name: string) {
  operator.value = name
  persistOperator()
  flash(`当前经办人切换为 ${name}`)
}

function flash(text: string, error = false) {
  message.value = { text, error }
  if (messageTimer) clearTimeout(messageTimer)
  messageTimer = setTimeout(() => { message.value = null }, 6000)
}
function errorText(error: unknown): string {
  return error instanceof Error ? error.message : '操作失败'
}

async function reload() {
  try {
    state.value = await diffApi.state()
    for (const app of state.value.applications) {
      if (verifyVersion[app.id] === undefined) {
        verifyVersion[app.id] = preferredVersionId()
      }
      if (migrationTarget[app.id] === undefined) migrationTarget[app.id] = preferredVersionId()
      if (!migrationAssignee[app.id]) migrationAssignee[app.id] = '乙'
    }
    if (pubVersionId.value === undefined) pubVersionId.value = preferredVersionId()
    if (previewReportId.value !== null && previewReport.value) {
      previewReport.value = await diffApi.getReport(previewReportId.value)
    }
  } catch (error) {
    flash(errorText(error), true)
  }
}

function preferredVersionId(): number {
  const list = state.value?.versions ?? []
  const current = list.filter((v) => v.role === 'current').sort((a, b) => b.id - a.id)[0]
  return (current ?? list[list.length - 1])?.id ?? 0
}

function reportCode(reportId: number): string {
  return state.value?.reports.find((r) => r.id === reportId)?.code ?? `#${reportId}`
}
function excerptById(id: number): Row | undefined {
  return excerpts.value.find((e) => e.id === id)
}
function appByExcerpt(excerptId: number): Row | undefined {
  return applications.value.find((a) => a.excerpt_id === excerptId)
}
void appByExcerpt

async function copy(text: string) {
  if (!text) return flash('没有可复制的文字', true)
  try {
    await copyText(text)
    copiedText.value = text
    flash('已复制：复制结果与列表、CSV 导出是同一段文字、同一顺序')
  } catch (error) {
    flash(errorText(error), true)
  }
}

async function exportCsv() {
  try {
    await diffApi.exportExcerptsCsv()
    flash('摘录 CSV 已导出，标记文字与列表一致')
  } catch (error) {
    flash(errorText(error), true)
  }
}

async function resetAll() {
  try {
    await diffApi.reset()
    origText.value = ''
    revText.value = ''
    reportName.value = ''
    previewReport.value = null
    previewReportId.value = null
    frozenApp.value = null
    circle.value = null
    await reload()
    flash('工作流数据已重置')
  } catch (error) {
    flash(errorText(error), true)
  }
}

async function loadSample() {
  busy.value = 'sample'
  try {
    const res = await diffApi.loadSample(operator.value)
    await reload()
    flash(res.message)
    await openPreview(res.report.id)
  } catch (error) {
    flash(errorText(error), true)
  } finally {
    busy.value = ''
  }
}

async function generateReport() {
  if (!origText.value.trim() || !revText.value.trim()) {
    return flash('请同时填写原合同文本与新合同文本', true)
  }
  busy.value = 'report'
  try {
    const res = await diffApi.createReportFromTexts({
      original_text: origText.value,
      revised_text: revText.value,
      name: reportName.value || undefined,
      operator: operator.value,
      original_name: '原合同',
      revised_name: '新合同',
    })
    await reload()
    flash(`报告 ${res.report.code} 已生成，差异摘要已保存增删标记`)
    await openPreview(res.report.id)
  } catch (error) {
    flash(errorText(error), true)
  } finally {
    busy.value = ''
  }
}

async function openPreview(reportId: number) {
  try {
    previewReportId.value = reportId
    previewReport.value = await diffApi.getReport(reportId)
    circle.value = null
    createdApp.value = null
  } catch (error) {
    flash(errorText(error), true)
  }
}

/** 从摘录列表直接定位到原段：打开预览并把该段的删除标记置为圈选态。 */
async function locateExcerpt(exc: Row) {
  await openPreview(exc.report_id)
  const report = previewReport.value
  const target = report?.excerpts?.find((e: Row) => e.id === exc.id) ?? exc
  const seg = target.segments?.find((s: Row) => s.type === 'del') ?? target.segments?.[0]
  if (seg) applyCircleTarget(target, Number(target.paragraph_index), seg)
  await nextTick()
  document
    .querySelector(`[data-testid="preview-body"] [data-paragraph-index="${target.paragraph_index}"]`)
    ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  flash(`已定位到 ${target.code} 对应的原第${Number(target.paragraph_index) + 1}段，圈选标记已高亮`)
}
function closePreview() {
  previewReport.value = null
  previewReportId.value = null
  circle.value = null
  createdApp.value = null
}

function excerptForParagraph(index: number): Row | undefined {
  return previewReport.value?.excerpts?.find((e: Row) => e.paragraph_index === index)
}

function isCircledSegment(excerptId: number, seg: Row): boolean {
  return !!circle.value
    && circle.value.excerptId === excerptId
    && circle.value.token === seg.text
    && (circle.value.start === undefined || circle.value.start === seg.start)
}

function applyCircleTarget(excerpt: Row, paraIndex: number, seg: Row) {
  circle.value = {
    reportId: previewReportId.value ?? excerpt.report_id,
    excerptId: excerpt.id,
    paragraphIndex: paraIndex,
    token: seg.text,
    selectedText: seg.text,
    start: seg.start,
    end: seg.end,
  }
}

function pickTarget(event: MouseEvent, excerpt: Row, paraIndex: number, seg: Row) {
  event.stopPropagation()
  const el = event.currentTarget as HTMLElement
  applyCircleTarget(excerpt, Number(el.dataset.paraIndex ?? paraIndex), seg)
}

function onParagraphMouseUp(event: MouseEvent, paraIndex: number) {
  const selection = window.getSelection()
  if (!selection || selection.isCollapsed || selection.rangeCount === 0) return
  const selected = selection.toString()
  const targetEl = (event.target as HTMLElement | null)?.closest?.('[data-circle-target]') as HTMLElement | null
  const excerpt = excerptForParagraph(paraIndex)
  if (targetEl && excerpt && targetEl.dataset.paraIndex === String(paraIndex)) {
    const seg = excerpt.segments?.find((s: Row) => s.type === 'del' && s.text === targetEl.dataset.token)
    applyCircleTarget(excerpt, paraIndex, seg ?? { text: targetEl.dataset.token, start: Number(targetEl.dataset.start), end: Number(targetEl.dataset.end) })
    return
  }
  if (selected && excerpt) {
    // 自由拖选：以后端按段内出现序号重算锚点为准。
    circle.value = {
      reportId: previewReportId.value ?? excerpt.report_id,
      excerptId: excerpt.id,
      paragraphIndex: paraIndex,
      token: selected.trim(),
      selectedText: selected,
    }
  }
}

async function submitApplication() {
  if (!circle.value) return flash('请先圈选差异处', true)
  if (!circleAssignee.value.trim()) return flash('请填写接单人', true)
  busy.value = 'app'
  try {
    const res = await diffApi.createApplication({
      report_id: circle.value.reportId,
      excerpt_id: circle.value.excerptId,
      operator: operator.value,
      assignee: circleAssignee.value.trim(),
      circle: {
        token: circle.value.token,
        start: circle.value.start,
        end: circle.value.end,
        selected_text: circle.value.selectedText,
      },
    })
    if (!res.ok) {
      flash(res.message, true)
      return
    }
    createdApp.value = res.application ?? null
    circle.value = null
    await reload()
    flash(res.message)
  } catch (error) {
    flash(errorText(error), true)
  } finally {
    busy.value = ''
  }
}

async function signExcerpt(exc: Row) {
  busy.value = `sign-${exc.id}`
  try {
    const res = await diffApi.signExcerpt(exc.id, operator.value)
    flash(res.message)
    await reload()
  } catch (error) {
    flash(errorText(error), true)
  } finally {
    busy.value = ''
  }
}

async function acceptFreeze(app: Row) {
  busy.value = `accept-${app.id}`
  try {
    const res = await diffApi.acceptApplication(app.id, { operator: operator.value || '接单人', mode: 'freeze' })
    flash(res.message)
    await reload()
  } catch (error) {
    flash(errorText(error), true)
  } finally {
    busy.value = ''
  }
}

async function verifyCurrent(app: Row) {
  const versionId = verifyVersion[app.id]
  if (!versionId) return flash('请选择当前版本', true)
  try {
    const res = await diffApi.verifyCurrent(app.id, versionId, operator.value || '核验人')
    flash(res.message, res.resolution?.status !== '已对应')
    await reload()
  } catch (error) {
    flash(errorText(error), true)
  }
}

async function acceptCurrent(app: Row) {
  const versionId = verifyVersion[app.id]
  if (!versionId) return flash('请选择当前版本', true)
  try {
    const res = await diffApi.acceptApplication(app.id, { operator: operator.value || '接单人', mode: 'current', version_id: versionId })
    flash(res.message, res.resolution?.status !== '已对应')
    await reload()
  } catch (error) {
    flash(errorText(error), true)
  }
}

async function createMigration(app: Row, route: 'approve' | 'transfer') {
  const targetVersionId = migrationTarget[app.id]
  const assignee = (migrationAssignee[app.id] || '乙').trim()
  if (!targetVersionId) return flash('请选择目标新版', true)
  try {
    const res = route === 'transfer'
      ? await diffApi.transfer(app.id, { operator: operator.value || '甲', to: assignee, target_version_id: targetVersionId })
      : await diffApi.createMigration(app.id, { operator: operator.value || '甲', assignee, target_version_id: targetVersionId, route })
    if (!res.ok) return flash(res.message, true)
    flash(res.message)
    await reload()
    await nextTick()
    document.querySelector(`[data-testid="migration-card-${res.migration.id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  } catch (error) {
    flash(errorText(error), true)
  }
}

async function reverify(m: Row) {
  try {
    const res = await diffApi.reverifyMigration(m.id, operator.value || m.assignee)
    flash(res.message, res.resolution?.status !== '已对应')
    await reload()
  } catch (error) {
    flash(errorText(error), true)
  }
}

async function apply(m: Row) {
  try {
    const res = await diffApi.applyMigration(m.id, operator.value || m.assignee)
    flash(res.message, !res.ok)
    await reload()
  } catch (error) {
    flash(errorText(error), true)
  }
}

async function issue(m: Row) {
  try {
    const res = await diffApi.issueMigration(m.id, operator.value || m.assignee)
    flash(res.message, !res.ok)
    await reload()
  } catch (error) {
    flash(errorText(error), true)
  }
}

async function createPublish() {
  if (!pubVersionId.value) return flash('请选择发布版本', true)
  try {
    const res = await diffApi.createPublishOrder(pubVersionId.value, operator.value || '经办人')
    flash(res.order.status === '待核' ? '发布单已创建：核验未通过，状态待核' : '发布单已创建，门槛核验通过')
    await reload()
    await nextTick()
    document.querySelector(`[data-testid="publish-card-${res.order.id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  } catch (error) {
    flash(errorText(error), true)
  }
}

async function attemptPublish(p: Row) {
  try {
    const res = await diffApi.attemptPublish(p.id, operator.value || '签发人')
    flash(res.message, !res.published)
    await reload()
  } catch (error) {
    flash(errorText(error), true)
  }
}

function openFrozen(app: Row) {
  frozenApp.value = app
}
function frozenParts(app: Row): string[] {
  const text: string = app.frozen?.text ?? ''
  const start = Number(app.anchor?.start ?? 0)
  const end = Number(app.anchor?.end ?? start + String(app.anchor?.token ?? '').length)
  if (!text) return ['']
  return [text.slice(0, start), text.slice(start, end), text.slice(end)]
}

function scrollToApp(appId: number) {
  nextTick(() => {
    document.querySelector(`[data-testid="application-card-${appId}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  })
}

onMounted(async () => {
  await reload()
  const reportId = route.query.reportId
  if (reportId) {
    const numeric = Number(reportId)
    const linked = state.value?.reports.find((r) => r.mirror_report_id === numeric || r.id === numeric)
    if (linked) await openPreview(linked.id)
    else flash('该比对报告是历史登记记录，尚无结构化差异摘录；可新建对照或载入示例体验完整流程。')
  }
})
</script>

<style scoped>
.diff-desk { padding-bottom: 120px; }
.desk-head { align-items: flex-start; }
.desk-operator-bar { gap: 8px; align-items: flex-end; flex-wrap: wrap; }
.operator-field { display: grid; gap: 4px; font-size: 12px; color: var(--muted); }
.operator-input { width: 130px; min-height: 40px; border: 1px solid #9eafa4; border-radius: 6px; padding: 6px 10px; font: inherit; }
.role-btn { min-height: 40px; }
.desk-message { background: #e7f6ec; border: 1px solid #a7d8b8; color: #14532d; padding: 10px 14px; border-radius: 8px; font-size: 13px; }
.desk-message.error { background: #fdecec; border-color: #f3b4b4; color: #9b1c1c; }
.desk-panel { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; margin: 16px 0; }
.desk-panel h3 { margin: 0 0 10px; font-size: 17px; color: #173c32; }
.panel-hint { color: var(--muted); font-size: 12.5px; margin: 4px 0 10px; }
.panel-toolbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.create-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.create-col { display: grid; gap: 6px; font-size: 13px; font-weight: 600; color: #344e40; }
.create-col textarea { width: 100%; border: 1px solid #9eafa4; border-radius: 8px; padding: 10px 12px; font: inherit; line-height: 1.7; resize: vertical; }
.create-foot { display: flex; gap: 12px; align-items: flex-end; margin-top: 12px; flex-wrap: wrap; }
.name-field { display: grid; gap: 4px; font-size: 12px; color: var(--muted); flex: 1; min-width: 220px; }
.name-field input { min-height: 40px; border: 1px solid #9eafa4; border-radius: 6px; padding: 6px 10px; font: inherit; }
.report-card, .excerpt-card, .app-card, .migration-card, .publish-card { border: 1px solid #d7e2db; border-radius: 10px; padding: 14px 16px; margin: 12px 0; background: #fcfdfc; }
.card-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
.card-head strong { color: #173c32; font-size: 14px; }
.card-title { font-size: 13.5px; font-weight: 600; }
.card-meta { color: var(--muted); font-size: 12px; }
.summary-marked { display: block; background: #f6f9f6; border: 1px dashed #c6d6cc; border-radius: 8px; padding: 10px 12px; font-size: 13.5px; }
.card-actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-top: 10px; }
.link-btn { border: none; background: none; color: #175849; text-decoration: underline; cursor: pointer; padding: 0; font: inherit; min-height: auto; }
.status-chip { font-size: 12px; padding: 2px 10px; border-radius: 999px; background: #e6ede7; color: #344e40; border: 1px solid #cfdbd5; }
.status-chip[data-status='待核'] { background: #fff4e5; color: #9a5b06; border-color: #f0c98d; font-weight: 700; }
.status-chip[data-status='已发布'], .status-chip[data-status='已接单'], .status-chip[data-status='已迁入'], .status-chip[data-status='已签发'], .status-chip[data-status='已重验'], .status-chip[data-status='已确认'] { background: #e7f6ec; color: #166534; border-color: #a7d8b8; }
.status-chip[data-status='待接单'], .status-chip[data-status='待重验'], .status-chip[data-status='可发布'] { background: #e8f0fe; color: #1d4ed8; border-color: #b6cbf5; }
.sign-badge { font-size: 12px; padding: 2px 10px; border-radius: 999px; background: #e7f6ec; color: #166534; border: 1px solid #a7d8b8; }
.sign-badge.unsigned { background: #f1f5f1; color: #64748b; border-color: #d8dee6; }
.route-chip { font-size: 12px; padding: 2px 10px; border-radius: 999px; background: #f0ecfa; color: #574683; border: 1px solid #cfc4ea; }
.meta-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 6px 18px; margin: 6px 0 10px; }
.meta-grid dt { font-size: 11.5px; color: var(--muted); }
.meta-grid dd { margin: 0 0 4px; font-size: 13px; overflow-wrap: anywhere; }
.app-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin: 8px 0; }
.verify-row { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; margin: 8px 0; }
.version-pick, .assignee-pick { display: grid; gap: 4px; font-size: 12px; color: var(--muted); }
.version-pick select, .assignee-pick input { min-height: 38px; border: 1px solid #9eafa4; border-radius: 6px; padding: 6px 10px; font: inherit; min-width: 220px; background: #fff; }
.assignee-pick input { min-width: 110px; }
.verify-result { border-radius: 8px; padding: 10px 12px; font-size: 13px; margin: 8px 0; }
.verify-result.ok { background: #eef8f1; border: 1px solid #bfe3cb; color: #14532d; }
.verify-result.pending { background: #fff7ec; border: 1px solid #f0d3a3; color: #7c4a03; }
.verify-head { margin: 0 0 4px; }
.verify-loc { margin: 2px 0; font-weight: 600; }
.candidate-list { margin: 6px 0 0; padding-left: 18px; }
.candidate-list li { margin: 3px 0; }
.candidate-list em { color: #9a5b06; font-style: normal; font-weight: 700; }
.migration-create { border-top: 1px dashed #c6d6cc; margin-top: 10px; padding-top: 10px; }
.migration-create h4 { margin: 0 0 8px; font-size: 13.5px; color: #173c32; }
.final-location, .pub-locations { background: #eef8f1; border: 1px solid #bfe3cb; border-radius: 8px; padding: 8px 12px; font-size: 13px; color: #14532d; margin: 8px 0; }
.blocker-list { background: #fdecec; border: 1px solid #f3b4b4; border-radius: 8px; padding: 8px 12px 8px 28px; color: #9b1c1c; font-size: 13px; margin: 8px 0; }
.publish-create { display: flex; gap: 12px; align-items: flex-end; flex-wrap: wrap; margin-bottom: 8px; }
.copy-result { position: fixed; left: 224px; right: 24px; bottom: 16px; z-index: 40; max-height: 130px; overflow: auto; background: #10241d; color: #d9efe4; border-radius: 10px; padding: 10px 14px; font-size: 12.5px; box-shadow: 0 12px 32px rgb(0 0 0 / 25%); }
.copy-result-label { font-weight: 700; margin-right: 8px; }
.copy-result-text { white-space: pre-wrap; word-break: break-word; font-family: 'IBM Plex Mono', ui-monospace, monospace; }
.desk-modal-backdrop { z-index: 50; }
.desk-modal { width: min(980px, 96vw); max-height: 92vh; overflow: auto; }
.modal-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.modal-head h3 { margin: 0; font-size: 18px; }
.preview-scroll { max-height: 46vh; overflow: auto; border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; background: #fbfdfb; }
.pv-paragraph { position: relative; padding: 10px 8px 10px 64px; border-bottom: 1px dashed #d7e2db; font-size: 15px; line-height: 2; }
.pv-paragraph:last-child { border-bottom: 0; }
.pv-para-no { position: absolute; left: 6px; top: 12px; font-size: 11.5px; color: var(--muted); background: #e6ede7; border-radius: 6px; padding: 1px 7px; }
.pv-seg, .pv-plain { white-space: pre-wrap; }
.pv-del { color: #9b1c1c; background: #fdecec; text-decoration: line-through; border-radius: 4px; padding: 0 3px; cursor: crosshair; }
.pv-add { color: #14532d; background: #e8f7ee; text-decoration: underline; border-radius: 4px; padding: 0 3px; }
.circle-target { position: relative; transition: box-shadow .12s, background .12s; }
.circle-target:hover { box-shadow: 0 0 0 3px rgb(171 110 41 / 35%); }
.circle-target.is-circled { background: #ffe3a3; box-shadow: 0 0 0 3px #ab6e29, 0 0 0 7px rgb(171 110 41 / 25%); outline: 2px solid #ab6e29; outline-offset: 2px; }
.circle-panel { margin-top: 12px; border-top: 1px solid var(--border); padding-top: 12px; }
.circle-info { font-weight: 700; color: #7c4a03; background: #fff7ec; border: 1px solid #f0d3a3; border-radius: 8px; padding: 8px 12px; }
.circle-empty { color: var(--muted); font-size: 13px; }
.circle-mark { font-size: 20px; margin-left: 6px; color: #ab6e29; }
.circle-form { display: flex; gap: 12px; align-items: flex-end; flex-wrap: wrap; }
.created-banner { background: #e7f6ec; border: 1px solid #a7d8b8; color: #14532d; border-radius: 8px; padding: 10px 12px; margin-top: 10px; font-size: 13.5px; }
.frozen-modal { width: min(820px, 94vw); }
.frozen-paragraph { border: 1px solid #cfdbd5; border-radius: 10px; padding: 14px 16px; background: #fbfdfb; }
.frozen-text { font-size: 15px; line-height: 2; white-space: pre-wrap; margin: 8px 0 0; }
.frozen-circle { background: #ffe3a3; box-shadow: 0 0 0 3px #ab6e29; border-radius: 4px; padding: 0 3px; }
.empty-state { text-align: center; color: var(--muted); padding: 22px 0; font-size: 13px; }
@media (max-width: 900px) {
  .create-grid { grid-template-columns: 1fr; }
  .copy-result { left: 12px; right: 12px; }
  .pv-paragraph { padding-left: 8px; padding-top: 26px; }
  .pv-para-no { position: static; display: inline-block; margin-bottom: 4px; }
}
</style>
