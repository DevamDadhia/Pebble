
/**
 * Pebble AI — Backend API Client
 * Production backend hosted on Render.
 */
(function () {
  const API_BASE = "https://pebble-ai-backend.onrender.com";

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
        "Unable to reach the Pebble AI backend. Please try again.",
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
      return request(
        `/applications/${encodeURIComponent(applicationId)}/replies`
      );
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
      return request(
        `/notifications/${encodeURIComponent(notificationId)}/read`,
        { method: "PATCH" }
      );
    },

    markAllNotificationsRead() {
      return request("/notifications/read-all", {
        method: "POST"
      });
    },

    // JD Intelligence & Form Assistance
    analyzeJobDescription({ text = "", imageFile = null }) {
      const formData = new FormData();
      if (text && text.trim()) {
        formData.append("job_description", text.trim());
      }
      if (imageFile) {
        formData.append("image", imageFile);
      }
      return request("/jd/analyze", {
        method: "POST",
        body: formData
      });
    },

    generateFormAnswers(payload) {
      return request("/jd/form-assist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
    },

    // Cold Outreach Agent
    createOutreachCampaign(payload) {
      return request("/outreach/campaigns", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
    },
    getOutreachCampaigns() {
      return request("/outreach/campaigns");
    },
    discoverOutreachProspects(campaignId) {
      return request(`/outreach/campaigns/${encodeURIComponent(campaignId)}/discover`, {
        method: "POST"
      });
    },
    getOutreachProspects(campaignId) {
      return request(`/outreach/campaigns/${encodeURIComponent(campaignId)}/prospects`);
    },
    getOutreachAnalytics(campaignId) {
      return request(`/outreach/campaigns/${encodeURIComponent(campaignId)}/analytics`);
    },
    researchOutreachProspect(prospectId) {
      return request(`/outreach/prospects/${encodeURIComponent(prospectId)}/research`, {
        method: "POST"
      });
    },
    generateOutreachEmail(prospectId) {
      return request(`/outreach/prospects/${encodeURIComponent(prospectId)}/generate-email`, {
        method: "POST"
      });
    },
    updateOutreachDraft(draftId, payload) {
      return request(`/outreach/drafts/${encodeURIComponent(draftId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
    },
    approveOutreachDraft(draftId) {
      return request(`/outreach/drafts/${encodeURIComponent(draftId)}/approve`, {
        method: "POST"
      });
    },
    sendOutreachDraft(draftId) {
      return request(`/outreach/drafts/${encodeURIComponent(draftId)}/send`, {
        method: "POST"
      });
    }
  };
})();
