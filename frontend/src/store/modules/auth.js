//store/modules/auth.js
import { postUserLogInAPI, postUserLogoutAPI } from "../../service/apis.js";

const state = {
  token: "",
  expiration: Date.now(),
  username: null,
};
const getters = {
  getToken: (state) => state.token,
  getUserId: (state) => state.id,
  getUsername: (state) => state.username,
  getFullname: (state) => state.fullname,
  getDepartment: (state) => state.department,
  getSuperUser: (state) => state.is_superuser,
  getMonitoringOnly: (state) => state.monitoring_only === true,
  getchecklistAll_permission: (state) => state.checklistAll_permission,
  isAuthenticated: (state) => state.token.length > 0,
};
const actions = {
  async LogIn({ commit }, model) {
    await postUserLogInAPI(model).then(function (response) {
      if (response.status == 200) {
        commit("LogIn", response.data);
      }
    });
  },
  async LogOut({ commit, state }) {
    try {
      if (state.token) await postUserLogoutAPI();
    } catch {
      // The local session must still end when the token is already invalid or
      // the API is unreachable.
    } finally {
      // Local cleanup must still happen if the token already expired or the
      // backend is temporarily unavailable.
      commit("LogOut");
    }
  },
};
const mutations = {
  RestoreToken(state, token) {
    state.token = token;
  },
  LogIn(state, data) {
    state.id = data.id;
    state.username = data.username;
    state.fullname = data.fullname;
    state.department = data.department;
    state.is_superuser = data.is_superuser;
    state.monitoring_only = data.monitoring_only === true;
    state.checklistAll_permission = data.checklistAll_permission;
    state.token = data.token;
    state.expiration = new Date(data.expiration);
  },
  LogOut(state) {
    state.id = null;
    state.username = null;
    state.fullname = null;
    state.department = null;
    state.is_superuser = null;
    state.monitoring_only = false;
    state.checklistAll_permission = null;
    state.token = "";
    state.expiration = Date.now();
    window.sessionStorage.removeItem("token");
  },
};
export default {
  state,
  getters,
  actions,
  mutations,
};
