<template>
  <section aria-labelledby="pos303-title">
    <header class="heading">
      <h2 id="pos303-title">春水堂 POS303 自動監控</h2>
      <span class="badge" :class="status">{{ labels[status] }}</span>
    </header>
    <article>
      <p class="schedule">台灣時間 08:15–23:55 · 每 5 分鐘回報 · 08:30 起逾 15 分鐘未回報視為異常</p>
      <p v-if="health?.error" role="alert">{{ health.error }}</p>
      <MonitoringSampleTime
        label="最後更新" :sampled-at="health?.last_updated_at" time-zone="Asia/Taipei"
        :stale-override="hasStaleSample" stale-label="部分或全部資料已過期"
      />
      <div class="metrics">
        <div v-for="(label, key) in metrics" :key="key" class="metric" :class="stateFor(key)">
          <span>{{ label }}</span>
          <strong>{{ labels[stateFor(key)] }}</strong>
          <MonitoringSampleTime
            :sampled-at="health?.sampled_at?.[key]" time-zone="Asia/Taipei"
            :stale-override="stateFor(key) === 'stale'" stale-label="已過期"
          />
        </div>
      </div>
      <h3>監控摘要</h3>
      <p class="summary">{{ health?.summary || "尚無摘要" }}</p>
      <small v-if="stateFor('summary') !== 'ok'">{{ labels[stateFor('summary')] }}</small>
      <MonitoringSampleTime
        v-if="health?.sampled_at?.summary" :sampled-at="health.sampled_at.summary"
        time-zone="Asia/Taipei" :stale-override="stateFor('summary') === 'stale'" stale-label="已過期"
      />
    </article>

    <article>
      <h3>Zabbix 未恢復事件</h3>
      <p v-if="!available">事件狀態未知</p>
      <p v-else-if="!health.problems.length">目前無未恢復事件</p>
      <ul v-else>
        <li v-for="event in health.problems" :key="event.event_id">
          <span class="badge abnormal">{{ severityLabels[event.severity] }}</span>
          {{ formatTime(event.occurred_at) }} · {{ event.message }}
        </li>
      </ul>
    </article>

    <article>
      <header class="heading">
        <h3>歷史監控紀錄</h3>
        <label>日期 <input v-model="day" type="date" :max="today" min="1970-01-01" /></label>
      </header>
      <p v-if="historyError" role="alert">{{ historyError }}</p>
      <p v-else-if="loading && !history.length">載入紀錄中…</p>
      <p v-else-if="!history.length">當日尚無監控紀錄</p>
      <div v-else class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>取樣時間（台灣）</th>
              <th v-for="(label, key) in metrics" :key="key">{{ label }}</th>
              <th>監控摘要</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in history" :key="row.sampled_at">
              <td>{{ formatTime(row.sampled_at) }}</td>
              <td v-for="(_, key) in metrics" :key="key">
                <span :class="historyState(row.values[key])">{{ labels[historyState(row.values[key])] }}</span>
              </td>
              <td class="summary">{{ row.summary || "無資料" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>
  </section>
</template>

<script>
import MonitoringSampleTime from "@/components/MonitoringSampleTime.vue";
import { getPos303HistoryAPI } from "@/service/apis";

const timeZone = "Asia/Taipei";

export default {
  name: "Pos303Monitoring",
  components: { MonitoringSampleTime },
  props: {
    health: { type: Object, default: null },
    checkedAt: { type: String, default: null },
  },
  data: () => ({
    metrics: { stores: "門市", bat: "批次作業", erp: "ERP", line: "LINE" },
    labels: {
      ok: "正常", abnormal: "異常", stale: "異常 · 資料已過期", waiting: "等待今日回報",
      off_hours: "非監控時段", unknown: "未知", missing: "無資料",
    },
    severityLabels: ["未分類", "資訊", "警告", "一般", "高", "嚴重"],
    selectedDay: null, history: [], historyError: "", loading: false, requestId: 0,
  }),
  computed: {
    available() { return Boolean(this.health && !this.health.error); },
    status() { return this.available ? this.health.status : "unknown"; },
    hasStaleSample() { return Object.values(this.health?.states || {}).includes("stale"); },
    today() {
      return new Intl.DateTimeFormat("sv-SE", { timeZone }).format(new Date(this.checkedAt || Date.now()));
    },
    day: {
      get() { return this.selectedDay ?? this.today; },
      set(value) { this.selectedDay = value === this.today ? null : value; },
    },
    // 使用共用的 60 秒更新，歷史日期只在選取或恢復連線時查詢。
    historyQuery() {
      if (!this.available || !this.day) return null;
      return { day: this.day, refreshedAt: this.day === this.today ? this.checkedAt : null };
    },
  },
  watch: {
    historyQuery: {
      immediate: true,
      handler(query, previous) {
        if (query?.day !== previous?.day) this.history = [];
        this.loadHistory(query);
      },
    },
  },
  beforeUnmount() { this.requestId++; },
  methods: {
    stateFor(key) { return this.available ? this.health.states?.[key] || "unknown" : "unknown"; },
    historyState(value) { return value === 0 ? "ok" : value === 1 ? "abnormal" : "missing"; },
    formatTime(value) { return new Date(value).toLocaleString("zh-TW", { timeZone, hour12: false }); },
    async loadHistory(query) {
      // 切換日期時忽略較早的回應，避免舊查詢覆蓋新日期。
      const id = ++this.requestId;
      this.loading = Boolean(query);
      this.historyError = "";
      if (!query) {
        this.historyError = this.day ? "目前無法取得歷史紀錄。" : "請選擇查詢日期。";
        return;
      }
      try {
        const response = await getPos303HistoryAPI(query.day);
        if (id === this.requestId) this.history = response.data;
      } catch {
        if (id === this.requestId) {
          this.history = [];
          this.historyError = "目前無法取得歷史紀錄，請稍後再試。";
        }
      } finally {
        if (id === this.requestId) this.loading = false;
      }
    },
  },
};
</script>

<style scoped>
.heading { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
h2 { font-size: 1.35rem; margin: 0; }
h3 { font-size: 1.05rem; margin: 0; }
article { padding: 19px; margin-top: 14px; border: 1px solid #dce4ee; border-radius: 14px; background: white; }
.schedule, small { color: #64748b; font-size: .85rem; }
p, ul { margin: 10px 0 0; }
.metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin: 14px 0; }
.metric { display: flex; flex-direction: column; gap: 4px; padding: 12px; border-radius: 8px; background: #f5f8fb; }
.metric > span { color: #64748b; font-size: .85rem; }
.badge { padding: 5px 10px; border-radius: 999px; font-size: .8rem; }
.ok { color: #087f5b; background: #eafaf4; }
.abnormal, .stale, [role="alert"] { color: #b42318; background: #fff0ef; }
.unknown, .waiting { color: #8a5700; background: #fff8e6; }
.off_hours, .missing { color: #64748b; background: #f5f8fb; }
.summary, li { white-space: pre-wrap; overflow-wrap: anywhere; }
li + li { margin-top: 8px; }
input { border: 1px solid #cbd5e1; border-radius: 7px; padding: 6px 10px; }
.table-wrap { overflow-x: auto; margin-top: 12px; }
table { width: 100%; border-collapse: collapse; }
th, td { padding: 10px 12px; text-align: left; white-space: nowrap; border-bottom: 1px solid #e7ecf2; }
th { color: #66758a; background: #f7f9fc; font-size: .82rem; }
td.summary { min-width: 240px; white-space: pre-wrap; }
@media (max-width: 900px) { .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 480px) { .metrics { grid-template-columns: 1fr; } }
</style>
