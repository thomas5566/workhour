import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createApp, h, nextTick, reactive } from "vue";

import Pos303Monitoring from "@/components/Pos303Monitoring.vue";
import { getMonitoringSummaryAPI, getPos303HistoryAPI } from "@/service/apis";
import {
  monitoringState, startMonitoringPolling, stopMonitoringPolling,
} from "@/service/monitoringBackground";

vi.mock("@/service/apis", () => ({
  getMonitoringSummaryAPI: vi.fn(),
  getPos303HistoryAPI: vi.fn(),
}));

const checkedAt = "2026-12-16T00:30:00Z";
const health = {
  status: "abnormal",
  states: { stores: "ok", bat: "stale", erp: "abnormal", line: "unknown", summary: "ok" },
  sampled_at: { stores: "2026-12-16T00:15:00Z", bat: "2026-12-16T00:10:00Z" },
  last_updated_at: checkedAt,
  summary: "門市正常\nERP 異常",
  problems: [{ event_id: "1", severity: 2, occurred_at: checkedAt, message: "ERP 未回報" }],
};

describe("POS303 監控", () => {
  let app;
  let container;
  let props;
  beforeEach(() => {
    vi.resetAllMocks();
    getPos303HistoryAPI.mockResolvedValue({
      data: [{ sampled_at: checkedAt, values: { stores: 0, bat: 1 }, summary: "批次異常" }],
    });
    props = reactive({ health, checkedAt });
    container = document.createElement("div");
    app = createApp({ render: () => h(Pos303Monitoring, props) });
    app.mount(container);
  });
  afterEach(() => {
    app.unmount();
    stopMonitoringPolling();
    vi.useRealTimers();
  });

  it("呈現台灣取樣時間、四項狀態、摘要、未恢復事件及缺漏的歷史值", async () => {
    await flushPromises();
    expect(container.querySelectorAll(".metric")).toHaveLength(4);
    expect(container.textContent).toContain("08:30:00");
    expect(container.textContent).toContain("門市正常\nERP 異常");
    expect(container.textContent).toContain("ERP 未回報");
    expect(container.querySelector(".metric.stale").textContent).toContain("資料已過期");
    expect(container.querySelector(".metric.ok").textContent).not.toContain("逾 10 分鐘");
    expect(container.querySelector("tbody").textContent).toContain("正常異常無資料無資料");
    expect(getPos303HistoryAPI).toHaveBeenCalledWith("2026-12-16");
    props.checkedAt = "2026-12-16T00:31:00Z";
    await nextTick();
    expect(getPos303HistoryAPI).toHaveBeenCalledTimes(2);
    props.health = null;
    await nextTick();
    expect(container.querySelectorAll(".metric.unknown")).toHaveLength(4);
    expect(container.textContent).toContain("事件狀態未知");
    expect(container.querySelector("tbody")).toBeNull();
  });

  it("切換日期後忽略舊回應，且歷史日期不隨當日輪詢重查", async () => {
    let resolveOld;
    getPos303HistoryAPI.mockImplementationOnce(() => new Promise((resolve) => { resolveOld = resolve; }));
    props.checkedAt = "2026-12-16T00:31:00Z";
    await nextTick();
    const input = container.querySelector('input[type="date"]');
    input.value = "2026-12-15";
    input.dispatchEvent(new window.Event("input", { bubbles: true }));
    await flushPromises();
    resolveOld({ data: [] });
    props.checkedAt = "2026-12-16T00:32:00Z";
    await flushPromises();
    expect(getPos303HistoryAPI).toHaveBeenCalledTimes(3);
    expect(getPos303HistoryAPI).toHaveBeenLastCalledWith("2026-12-15");
    expect(container.querySelector("tbody").textContent).toContain("批次異常");
  });

  it("共用輪詢每 60 秒更新，連線失敗時清除舊狀態", async () => {
    vi.useFakeTimers();
    getMonitoringSummaryAPI.mockResolvedValueOnce({ data: { pos303: health, problems: [] } })
      .mockRejectedValueOnce(new Error("連線失敗"));
    startMonitoringPolling();
    await vi.advanceTimersByTimeAsync(59999);
    expect(monitoringState.summary.pos303.status).toBe("abnormal");
    expect(getMonitoringSummaryAPI).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(monitoringState.summary.pos303).toBeNull();
    expect(getMonitoringSummaryAPI).toHaveBeenCalledTimes(2);
  });
});
