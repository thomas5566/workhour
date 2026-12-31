import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AlertLogHistory from "../src/components/AlertLogHistory.vue";
import { getMonitoringAlertLogsAPI } from "../src/service/apis";

vi.mock("../src/service/apis", () => ({
  getMonitoringAlertLogsAPI: vi.fn(),
}));

describe("AlertLogHistory", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getMonitoringAlertLogsAPI.mockResolvedValue({
      data: {
        items: [{
          id: 1,
          event_id: "101",
          host_name: "VM-01",
          severity: 4,
          severity_label: "High",
          occurred_at: "2026-10-02T01:00:00Z",
          last_observed_at: "2026-10-02T01:01:00Z",
          resolved_at: null,
          source: "zabbix",
          message: "CPU utilization is high",
        }],
        total: 1,
      },
    });
  });

  it("顯示降級但未恢復的告警，並保留例外收錄的 Warning 狀態", async () => {
    getMonitoringAlertLogsAPI.mockResolvedValue({
      data: {
        items: [
          { id: 1, severity: 0, severity_label: "未分類", status: "downgraded", resolved_at: null },
          { id: 2, severity: 2, severity_label: "Warning", resolved_at: null },
          { id: 3, severity: 4, severity_label: "High", resolved_at: "2026-12-31T10:00:00Z" },
        ],
        total: 3,
      },
    });
    const wrapper = mount(AlertLogHistory);
    await flushPromises();
    const rows = wrapper.findAll("tbody tr");
    expect(rows[0].text()).toContain("未分類");
    expect(rows[0].text()).toContain("已降級 · 尚未恢復");
    expect(rows[1].text()).toContain("持續中");
    expect(rows[2].text()).toContain("已恢復");
  });

  it("loads and displays durable High alert records", async () => {
    const wrapper = mount(AlertLogHistory);
    await flushPromises();

    expect(getMonitoringAlertLogsAPI).toHaveBeenCalledWith(expect.objectContaining({
      limit: 100,
      offset: 0,
    }));
    expect(wrapper.text()).toContain("VM-01");
    expect(wrapper.text()).toContain("CPU utilization is high");
    expect(wrapper.text()).toContain("持續中");
    expect(wrapper.text()).toContain("FortiGate SD-WAN 網路品質 Warning");
  });
});
