/**
 * Pebble AI — Backend API Client
 * Preserves all existing FastAPI routes, request/response shapes, and cookie credentials.
 */
(function () {
  // Match hostname (127.0.0.1 vs localhost) so SameSite=Lax session cookies always attach.
  const host = window.location.hostname === "localhost" ? "localhost" : "127.0.0.1";
  const API_BASE = `http://${host}:8000`;

  class ApiError extends Error {
    constructor(message, status = 0, payload = null) {
      super(message);
      this.name = "ApiError";
      this.status = status;
      this.payload = payload;
    }
  }

  async function request(path, options = {}) {
    let response;
    try {
      response = await fetch(`${API_BASE}${path}`, {
        credentials: "include",
        ...options
      });
    } catch (networkError) {
      throw new ApiError(
        "Unable to reach the FastAPI backend. Check that it is running.",
        0,
        networkError
      );
    }

    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail =
        typeof data.detail === "string"
          ? data.detail
          : `Request failed (${response.status})`;
      throw new ApiError(detail, response.status, data);
    }
    return data;
  }

  window.PebbleAPI = {
    baseUrl: API_BASE,
    ApiError,

    // Health
    checkHealth() {
      return request("/");
    },

    // Auth & Google OAuth
    getMe() {
      return request("/auth/me");
    },
    logout() {
      return request("/auth/logout", { method: "POST" });
    },
    googleLoginUrl() {
      return `${API_BASE}/auth/google/login`;
    },

    // Gmail OAuth
    getGmailStatus() {
      return request("/auth/gmail/status");
    },
    disconnectGmail() {
      return request("/auth/gmail/disconnect", { method: "POST" });
    },
    gmailConnectUrl() {
      return `${API_BASE}/auth/gmail/connect`;
    },

    // Resume RAG
    uploadResume(file) {
      const formData = new FormData();
      formData.append("file", file);
      return request("/upload-resume", {
        method: "POST",
        body: formData
      });
    },

    // Email generation & sending
    previewEmail(jobDescription, tone) {
      return request("/preview-email", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_description: jobDescription,
          tone
        })
      });
    },
    sendEmail(payload) {
      return request("/send-email", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
    },

    // Applications & Replies
    getApplications() {
      return request("/applications");
    },
    getApplicationReplies(applicationId) {
      return request(`/applications/${encodeURIComponent(applicationId)}/replies`);
    },
    getReplies() {
      return request("/replies");
    },

    // Notifications
    getNotifications(unreadOnly = false) {
      const query = unreadOnly ? "?unread_only=true" : "";
      return request(`/notifications${query}`);
    },
    getUnreadCount() {
      return request("/notifications/unread-count");
    },
    markNotificationRead(notificationId) {
      return request(`/notifications/${encodeURIComponent(notificationId)}/read`, {
        method: "PATCH"
      });
    },
    markAllNotificationsRead() {
      return request("/notifications/read-all", {
        method: "POST"
      });
    }
  };
})();
