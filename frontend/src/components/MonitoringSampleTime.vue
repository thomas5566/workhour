<template>
  <small class="monitoring-sample-time" :class="{ 'sample-warning': stale }">
    {{ label }}：{{ sampledAt ? formatted : "尚無取樣資料" }}
    <span v-if="sampledAt && stale">（{{ staleLabel }}）</span>
  </small>
</template>

<script>
export default {
  props: {
    sampledAt: { type: String, default: null },
    referenceTime: { type: String, default: null },
    label: { type: String, default: "取樣" },
    timeZone: { type: String, default: undefined },
    staleOverride: { type: Boolean, default: null },
    staleLabel: { type: String, default: "逾 10 分鐘無新取樣或時間異常" },
  },
  computed: {
    formatted() {
      return new Date(this.sampledAt).toLocaleString("zh-TW", { hour12: false, timeZone: this.timeZone });
    },
    stale() {
      // 有專屬監控時段的設備使用後端逐項判斷結果。
      if (this.staleOverride !== null) return this.staleOverride;
      if (!this.sampledAt) return true;
      // React to each background snapshot; a page refresh is not a device sample.
      const age = new Date(this.referenceTime || Date.now()) - new Date(this.sampledAt);
      return !Number.isFinite(age) || age < 0 || age > 600000;
    },
  },
};
</script>

<style scoped>
.monitoring-sample-time { display: block; margin: 6px 0; color: #64748b; font-size: .75rem; }
.sample-warning { color: #996000; }
</style>
