import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createApp, nextTick } from "vue";

import UserManagement from "../src/pages/UserManagement.vue";
import { createAdminUserAPI, getDepartmentsAPI, getUserAPI, updateAdminUserAPI } from "../src/service/apis";

vi.mock("../src/service/apis", () => ({
  createAdminUserAPI: vi.fn(),
  deleteAdminUserAPI: vi.fn(),
  getDepartmentsAPI: vi.fn(),
  getUserAPI: vi.fn(),
  updateAdminUserAPI: vi.fn(),
}));

function mountUserManagement() {
  const container = document.createElement("div");
  const app = createApp(UserManagement);
  app.config.globalProperties.$store = { getters: { getUserId: 1 } };
  app.mount(container);
  return { app, container };
}

function enterValue(field, value, eventType = "input") {
  field.value = value;
  field.dispatchEvent(new window.Event(eventType, { bubbles: true }));
}

describe("User management role selection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getDepartmentsAPI.mockResolvedValue({ data: [{ id: 1, department_name: "IT" }] });
    getUserAPI.mockResolvedValue({ data: [] });
  });

  it("creates a monitoring-only account from the new user form", async () => {
    const { app, container } = mountUserManagement();
    await flushPromises();
    container.querySelector(".users-page > header button").click();
    await nextTick();
    const editor = container.querySelector("form.editor");
    const roleSelect = editor.querySelector('select[name="role"]');
    expect([...roleSelect.options].map((option) => option.text)).toEqual([
      "一般使用者", "僅查看基礎設施監控", "IT 使用者", "系統管理員",
    ]);
    expect(roleSelect.value).toBe("general");

    const [username, fullName] = editor.querySelectorAll('input[type="text"], input:not([type])');
    enterValue(username, "monitoring-viewer");
    enterValue(fullName, "監控檢視帳號");
    enterValue(editor.querySelector('select:not([name="role"])'), "1", "change");
    enterValue(editor.querySelector('input[type="password"]'), "test-viewer-secret");
    enterValue(roleSelect, "it", "change");
    await nextTick();
    enterValue(roleSelect, "monitoring", "change");
    editor.dispatchEvent(new window.Event("submit", { bubbles: true, cancelable: true }));
    await flushPromises();

    expect(createAdminUserAPI).toHaveBeenCalledWith(expect.objectContaining({
      username: "monitoring-viewer",
      department_id: 1,
      is_active: true,
      is_superuser: false,
      checklistAll_permission: 0,
      monitoring_only: true,
    }));
    expect(container.querySelector("form.editor")).toBeNull();
    app.unmount();
  });

  it("preserves an existing administrator's flags when the role has not been edited", async () => {
    getUserAPI.mockResolvedValue({ data: [{
      id: 2, username: "existing-admin", fullname: "IT Admin",
      department_id: 1, is_active: true, is_superuser: true, checklistAll_permission: 1,
    }] });
    const { app, container } = mountUserManagement();
    await flushPromises();
    container.querySelector("button.edit").click();
    await nextTick();
    const editor = container.querySelector("form.editor");
    expect(editor.querySelector('select[name="role"]').value).toBe("admin");
    editor.dispatchEvent(new window.Event("submit", { bubbles: true, cancelable: true }));
    await flushPromises();

    expect(updateAdminUserAPI).toHaveBeenCalledWith(2, expect.objectContaining({
      is_superuser: true,
      checklistAll_permission: 1,
      monitoring_only: false,
    }));
    app.unmount();
  });
});
