import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import router, { canAccessPath, getAccessRole } from "../src/router";
import store from "../src/store";

describe("role-based route access", () => {
  it("limits general and IT users while preserving administrator access", () => {
    expect(canAccessPath("/home", "general")).toBe(true);
    expect(canAccessPath("/fetnetlist", "general")).toBe(true);
    expect(canAccessPath("/ipcamlist/add", "general")).toBe(true);
    expect(canAccessPath("/serverlist", "general")).toBe(false);
    expect(canAccessPath("/user-management", "general")).toBe(false);

    expect(canAccessPath("/serverlist", "it")).toBe(true);
    expect(canAccessPath("/serverlist/add", "it")).toBe(true);
    expect(canAccessPath("/monitoring", "it")).toBe(false);
    expect(canAccessPath("/user-management", "it")).toBe(false);

    expect(canAccessPath("/user-management", "admin")).toBe(true);
    expect(canAccessPath("/monitoring", "admin")).toBe(true);
  });

  it("derives roles from persisted account attributes", () => {
    const account = (isSuperuser, itPermission) => ({
      getters: {
        getSuperUser: isSuperuser,
        getchecklistAll_permission: itPermission,
      },
    });

    expect(getAccessRole(account(false, 0))).toBe("general");
    expect(getAccessRole(account(false, 1))).toBe("it");
    expect(getAccessRole(account(true, 0))).toBe("admin");
  });

  it("redirects monitoring-only accounts to monitoring from any other page", async () => {
    store.commit("LogIn", {
      token: "viewer-token",
      expiration: new Date().toISOString(),
      monitoring_only: true,
    });
    window.sessionStorage.setItem("token", "viewer-token");
    try {
      expect(getAccessRole()).toBe("monitoring");
      await router.push("/login");
      expect(router.currentRoute.value.path).toBe("/monitoring");
      for (const path of ["/home", "/serverlist", "/user-management", "/workhour/123"]) {
        expect(canAccessPath(path, "monitoring")).toBe(false);
        await router.push(path);
        expect(router.currentRoute.value.path).toBe("/monitoring");
      }
    } finally {
      store.commit("LogOut");
    }
  });

  it("shows camera credential reveal only to IT users and administrators", () => {
    const component = readFileSync(
      resolve("src/components/ipcamlist/IpCamListDetail.vue"),
      "utf8",
    );

    expect(component).toContain('v-if="canRevealCredentials"');
    expect(component).toContain("getchecklistAll_permission === 1");
    expect(component).toContain("getSuperUser");
  });
});
