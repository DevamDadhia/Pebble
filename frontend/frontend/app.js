
/**
 * Pebble AI — Frontend Application Controller
 * Pure vanilla JS · Connects directly to the existing FastAPI backend.
 */
(function () {
  "use strict";

  const API = window.PebbleAPI;
  const Icons = window.PebbleIcons;
  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Prevent multiple OAuth navigation requests.
  let oauthNavigationStarted = false;

  // ========================================================================
  // Application State (hydrated exclusively from real backend APIs)
  // ========================================================================

  const state = {
    activePage: "overview",
    backendOnline: false,
    user: null,
    authChecked: false,
    gmail: { connected: false, gmail_email: null, connected_at: null },
    applications: [],
    replies: [],
    replyDetailsCache: new Map(),
    expandedAppId: null,
    notifications: [],
    unreadCount: 0,
    notifFilter: "all",
    appSearch: "",
    appStatusFilter: "all",
    appSort: "newest",
    replyFilter: "all",
    generatedEmailReady: false,
    resumeSession: { uploaded: false, fileName: "", chunks: null, uploadedAt: null },
    lastDisplayedStats: { total: 0, sent: 0, replies: 0, interviews: 0 },
    pollTimer: null,
    confirmCallback: null
  };

  const PAGE_LABELS = {
    overview: "Overview",
    "new-application": "Email Studio",
    "jd-intelligence": "JD Intelligence",
    "cold-outreach": "Cold Outreach",
    applications: "Applications",
    replies: "Recruiter Replies",
    "job-boards": "Job Boards",
    settings: "Account & Gmail"
  };

  const JOB_BOARDS = [
    {
      name: "LinkedIn Jobs",
      description: "Browse internship and entry-level roles across global tech teams, startups, and enterprises.",
      tag: "Global Network",
      url: "https://www.linkedin.com/jobs/",
      abbr: "in",
      color: "linear-gradient(135deg, #0a66c2 0%, #004182 100%)"
    },
    {
      name: "Internshala",
      description: "Dedicated internship platform widely used by students and startups across India.",
      tag: "Internships · India",
      url: "https://internshala.com/internships/",
      abbr: "IS",
      color: "linear-gradient(135deg, #0ea5e9 0%, #0284c7 100%)"
    },
    {
      name: "Wellfound",
      description: "Connect directly with startup founders and hiring teams at early- and growth-stage companies.",
      tag: "Startups",
      url: "https://wellfound.com/jobs",
      abbr: "W",
      color: "linear-gradient(135deg, #1e293b 0%, #0f172a 100%)"
    },
    {
      name: "Indeed",
      description: "High-volume job search covering software, data, product, and corporate internships in India.",
      tag: "Broad Search",
      url: "https://in.indeed.com/",
      abbr: "i",
      color: "linear-gradient(135deg, #2557a7 0%, #164081 100%)"
    },
    {
      name: "Naukri",
      description: "One of India's largest career portals featuring corporate, IT, and graduate opportunities.",
      tag: "India Career",
      url: "https://www.naukri.com/",
      abbr: "N",
      color: "linear-gradient(135deg, #4f46e5 0%, #3730a3 100%)"
    },
    {
      name: "Glassdoor",
      description: "Explore open roles alongside company reviews, interview experiences, and compensation insights.",
      tag: "Roles & Reviews",
      url: "https://www.glassdoor.co.in/Job/index.htm",
      abbr: "GD",
      color: "linear-gradient(135deg, #0caa41 0%, #047857 100%)"
    }
  ];

  const STATUS_META = {
    Applied: { key: "applied", label: "Applied", order: 3 },
    Interview: { key: "interview", label: "Interview", order: 0 },
    Shortlisted: { key: "shortlisted", label: "Shortlisted", order: 1 },
    Assessment: { key: "assessment", label: "Assessment", order: 2 },
    "Action Required": { key: "action", label: "Action Required", order: 1 },
    "Information Requested": { key: "action", label: "Info Requested", order: 1 },
    Replied: { key: "replied", label: "Replied", order: 4 },
    Uncertain: { key: "replied", label: "Uncertain", order: 5 },
    Rejected: { key: "rejected", label: "Rejected", order: 6 }
  };

  // ========================================================================
  // DOM Helpers
  // ========================================================================

  const $ = (id) => document.getElementById(id);

  function esc(value = "") {
    return String(value).replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;"
    }[ch]));
  }

  function formatDate(value) {
    if (!value) return "—";
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return "—";
    return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  }

  function formatDateTime(value) {
    if (!value) return "—";
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return "—";
    return d.toLocaleString(undefined, {
      day: "numeric",
      month: "short",
      hour: "numeric",
      minute: "2-digit"
    });
  }

  function formatRelativeTime(value) {
    if (!value) return "";
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return "";
    const diffSec = Math.floor((Date.now() - d.getTime()) / 1000);
    if (diffSec < 60) return "Just now";
    if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
    if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
    if (diffSec < 604800) return `${Math.floor(diffSec / 86400)}d ago`;
    return formatDate(value);
  }

  function getStatusMeta(status) {
    const raw = (status || "Applied").trim();
    if (STATUS_META[raw]) return STATUS_META[raw];
    const lower = raw.toLowerCase();
    if (lower.includes("interview")) return STATUS_META.Interview;
    if (lower.includes("shortlist")) return STATUS_META.Shortlisted;
    if (lower.includes("assessment")) return STATUS_META.Assessment;
    if (lower.includes("info") || lower.includes("action")) return STATUS_META["Action Required"];
    if (lower.includes("reject")) return STATUS_META.Rejected;
    if (lower.includes("repl")) return STATUS_META.Replied;
    return STATUS_META.Applied;
  }

  function getInitials(name, email) {
    const source = (name || email || "?").trim();
    const parts = source.split(/[\s@._-]+/).filter(Boolean);
    if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
    return source.slice(0, 2).toUpperCase();
  }

  function renderAvatar(el, user) {
    if (!el) return;
    if (user && user.picture) {
      el.innerHTML = `<img src="${esc(user.picture)}" alt="${esc(user.name || "User avatar")}" referrerpolicy="no-referrer" />`;
      el.querySelector("img")?.addEventListener("error", () => {
        el.textContent = getInitials(user.name, user.email);
      });
    } else if (user) {
      el.textContent = getInitials(user.name, user.email);
    } else {
      el.textContent = "?";
    }
  }

  function setButtonLoading(button, isLoading, loadingText, defaultHTML) {
    if (!button) return;
    button.disabled = isLoading;
    if (isLoading) {
      button.innerHTML = `<span class="spinner" aria-hidden="true"></span><span>${esc(loadingText)}</span>`;
    } else {
      button.innerHTML = defaultHTML;
    }
  }

  function setInlineFeedback(el, message, type = "info") {
    if (!el) return;
    el.textContent = message;
    el.className = `inline-feedback ${type}`;
  }

  // ========================================================================
  // Toast & Confirmation Modal
  // ========================================================================

  function toast(message, type = "default", duration = 3600) {
    const stack = $("toast-stack");
    const existing = [...stack.querySelectorAll(".toast")].find(
      (node) => node.dataset.message === message
    );
    if (existing) return;

    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.dataset.message = message;
    const iconKey = type === "success" ? "check" : type === "error" ? "alertCircle" : type === "warning" ? "alertTriangle" : "info";
    el.innerHTML = `<span aria-hidden="true">${Icons.get(iconKey)}</span><span>${esc(message)}</span>`;
    stack.appendChild(el);
    setTimeout(() => {
      el.classList.add("leaving");
      setTimeout(() => el.remove(), 220);
    }, duration);
  }

  function openConfirmModal({ title, message, confirmLabel = "Confirm", onConfirm }) {
    $("confirm-modal-title").textContent = title;
    $("confirm-modal-message").textContent = message;
    $("confirm-modal-ok").textContent = confirmLabel;
    state.confirmCallback = onConfirm;
    $("confirm-modal").hidden = false;
    $("confirm-modal-cancel").focus();
  }

  function closeConfirmModal() {
    $("confirm-modal").hidden = true;
    state.confirmCallback = null;
  }

  // ========================================================================
  // Animated Stat Counter
  // ========================================================================

  function animateValue(el, start, end, duration = 480) {
    if (!el) return;
    el.classList.remove("is-empty");
    if (prefersReducedMotion || start === end) {
      el.textContent = String(end);
      return;
    }
    const startTime = performance.now();
    function tick(now) {
      const progress = Math.min((now - startTime) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = Math.round(start + (end - start) * eased);
      el.textContent = String(current);
      if (progress < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  // ========================================================================
  // Navigation & Mobile Drawer
  // ========================================================================

  function closeMobileDrawer() {
    $("sidebar").classList.remove("open");
    $("sidebar-backdrop").classList.remove("open");
    $("menu-toggle").setAttribute("aria-expanded", "false");
  }

  function openMobileDrawer() {
    $("sidebar").classList.add("open");
    $("sidebar-backdrop").classList.add("open");
    $("menu-toggle").setAttribute("aria-expanded", "true");
  }

  function showPage(name, updateHash = true) {
    const target = PAGE_LABELS[name] ? name : "overview";
    state.activePage = target;

    document.querySelectorAll(".page").forEach((p) => {
      p.classList.toggle("active", p.id === `page-${target}`);
    });
    document.querySelectorAll(".nav-link").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.page === target);
    });

    $("page-crumb").textContent = PAGE_LABELS[target];
    closeMobileDrawer();

    if (updateHash) {
      history.replaceState(null, "", `#${target}`);
    }

    if (target === "applications") renderApplications();
    if (target === "replies") renderReplies();
    if (target === "settings") renderSettings();
    window.scrollTo({ top: 0, behavior: prefersReducedMotion ? "auto" : "smooth" });
  }

  // ========================================================================
  // Backend Connectivity, Auth & Gmail Sync
  // ========================================================================

  function updateDiagnosticsUI() {
    $("diag-api-base").textContent = API.baseUrl;
    $("diag-origin").textContent = window.location.origin;
    $("offline-api-url").textContent = API.baseUrl;
    const badge = $("diag-status-badge");
    if (state.backendOnline) {
      badge.className = "status-badge interview";
      badge.textContent = "Online";
    } else {
      badge.className = "status-badge rejected";
      badge.textContent = "Offline";
    }
  }

  function setBackendStatus(online) {
    state.backendOnline = online;
    const dot = $("backend-dot");
    const text = $("backend-status-text");
    $("offline-banner").hidden = online;

    if (online) {
      dot.className = "status-dot online";
      text.textContent = "API Online";
    } else {
      dot.className = "status-dot offline";
      text.textContent = "API Offline";
    }
    updateDiagnosticsUI();
  }

  function updateAuthUI() {
    const signedIn = Boolean(state.user);
    $("auth-banner").hidden = !state.backendOnline || signedIn;

    renderAvatar($("sidebar-avatar"), state.user);
    renderAvatar($("top-avatar"), state.user);
    renderAvatar($("settings-avatar"), state.user);

    if (signedIn) {
      const displayName = state.user.name || state.user.email || "Signed in";
      $("sidebar-user-name").textContent = displayName;
      $("sidebar-user-email").textContent = state.user.email || "Google account";
      const firstName = displayName.split(/\s+/)[0];
      $("overview-subtitle").textContent = `Welcome back, ${firstName}. Here's the latest across your job outreach, replies, and upcoming interviews.`;
    } else {
      $("sidebar-user-name").textContent = "Not signed in";
      $("sidebar-user-email").textContent = "Connect Google account";
      $("overview-subtitle").textContent = "Craft tailored outreach emails, follow every recruiter reply, and stay ahead of interviews from one focused workspace.";
    }

    renderSettings();
  }

  function updateHeroAndReadinessUI() {
    const chipDot = $("hero-chip-dot");
    const chipText = $("hero-chip-text");

    if (!state.backendOnline) {
      chipDot.className = "hero-chip-dot offline";
      chipText.textContent = "Server offline";
    } else if (!state.user) {
      chipDot.className = "hero-chip-dot auth";
      chipText.textContent = "Sign in to sync";
    } else if (state.gmail.connected) {
      chipDot.className = "hero-chip-dot online";
      chipText.textContent = "Inbox monitoring live";
    } else {
      chipDot.className = "hero-chip-dot offline";
      chipText.textContent = "Gmail not linked";
    }

    const authSmall = $("hero-card-auth");
    const authPill = $("hero-card-auth-pill");
    const gmailSmall = $("hero-card-gmail");
    const gmailPill = $("hero-card-gmail-pill");
    const resumeSmall = $("hero-card-resume");
    const resumePill = $("hero-card-resume-pill");

    if (!state.backendOnline) {
      authSmall.textContent = "Server offline";
      authPill.className = "hc-pill warn";
      authPill.textContent = "Offline";
      gmailSmall.textContent = "Waiting for server";
      gmailPill.className = "hc-pill muted";
      gmailPill.textContent = "—";
    } else if (state.user) {
      authSmall.textContent = state.user.email || state.user.name || "Signed in";
      authPill.className = "hc-pill ok";
      authPill.textContent = "Active";
      if (state.gmail.connected) {
        gmailSmall.textContent = state.gmail.gmail_email || "Connected";
        gmailPill.className = "hc-pill ok";
        gmailPill.textContent = "Live";
      } else {
        gmailSmall.textContent = "Ready to connect";
        gmailPill.className = "hc-pill warn";
        gmailPill.textContent = "Setup";
      }
    } else {
      authSmall.textContent = "Sign in to continue";
      authPill.className = "hc-pill muted";
      authPill.textContent = "Needed";
      gmailSmall.textContent = "Requires sign-in";
      gmailPill.className = "hc-pill muted";
      gmailPill.textContent = "Locked";
    }

    if (state.resumeSession.uploaded) {
      resumeSmall.textContent = state.resumeSession.fileName;
      resumePill.className = "hc-pill ok";
      resumePill.textContent = "Ready";
    } else {
      resumeSmall.textContent = "Upload to personalize";
      resumePill.className = "hc-pill muted";
      resumePill.textContent = "Optional";
    }

    const googleDone = Boolean(state.user);
    const gmailDone = Boolean(state.user && state.gmail.connected);
    const resumeDone = Boolean(state.resumeSession.uploaded);

    $("ready-google").classList.toggle("done", googleDone);
    $("ready-google-dot").innerHTML = googleDone ? Icons.get("check") : "1";
    $("ready-google-sub").textContent = googleDone ? "Verified" : (state.backendOnline ? "Get started" : "Server offline");

    $("ready-gmail").classList.toggle("done", gmailDone);
    $("ready-gmail-dot").innerHTML = gmailDone ? Icons.get("check") : "2";
    $("ready-gmail-sub").textContent = gmailDone ? "Connected" : "Link account";

    $("ready-resume").classList.toggle("done", resumeDone);
    $("ready-resume-dot").innerHTML = resumeDone ? Icons.get("check") : "3";
    $("ready-resume-sub").textContent = resumeDone ? `${state.resumeSession.chunks ?? "—"} chunks` : "PDF or DOCX";
  }

  function updateGmailUI() {
    const dot = $("sidebar-gmail-dot");
    const title = $("sidebar-gmail-title");
    const sub = $("sidebar-gmail-sub");
    const warning = $("studio-gmail-warning");
    const qaHint = $("qa-gmail-hint");

    if (!state.backendOnline) {
      dot.className = "status-dot offline";
      title.textContent = "Server offline";
      sub.textContent = "Start FastAPI backend";
      warning.hidden = true;
      qaHint.textContent = "Server offline";
    } else if (!state.user) {
      dot.className = "status-dot muted";
      title.textContent = "Gmail Inbox";
      sub.textContent = "Sign in to link";
      warning.hidden = true;
      qaHint.textContent = "Sign in first";
    } else if (state.gmail.connected) {
      dot.className = "status-dot online";
      title.textContent = "Gmail Connected";
      sub.textContent = state.gmail.gmail_email || "Monitoring live";
      warning.hidden = true;
      qaHint.textContent = "Connected";
    } else {
      dot.className = "status-dot warning";
      title.textContent = "Gmail Not Linked";
      sub.textContent = "Click to connect";
      warning.hidden = false;
      qaHint.textContent = "Link account";
    }

    updateHeroAndReadinessUI();
    renderSettings();
  }

  async function refreshAllData(showToast = false) {
    const refreshBtn = $("refresh-btn");
    refreshBtn.classList.add("spinning");

    try {
      await API.checkHealth();
      setBackendStatus(true);
    } catch {
      setBackendStatus(false);
      state.user = null;
      state.authChecked = true;
      $("auth-banner").hidden = true;
      updateGmailUI();
      updateAuthUI();
      renderOfflineStates();
      refreshBtn.classList.remove("spinning");
      if (showToast) toast("FastAPI backend unreachable on port 8000.", "warning");
      return;
    }

    try {
      const me = await API.getMe();
      state.user = me;
      state.authChecked = true;
      updateAuthUI();
    } catch (err) {
      state.user = null;
      state.authChecked = true;
      state.gmail = { connected: false, gmail_email: null, connected_at: null };
      state.applications = [];
      state.replies = [];
      state.notifications = [];
      state.unreadCount = 0;
      updateAuthUI();
      updateGmailUI();
      renderSignedOutStates();
      refreshBtn.classList.remove("spinning");
      if (err.status !== 401 && showToast) {
        toast(`Session check failed: ${err.message}`, "error");
      }
      return;
    }

    const [gmailRes, appsRes, repliesRes, unreadRes, notifRes] = await Promise.allSettled([
      API.getGmailStatus(),
      API.getApplications(),
      API.getReplies(),
      API.getUnreadCount(),
      API.getNotifications()
    ]);

    if (gmailRes.status === "fulfilled") {
      state.gmail = gmailRes.value || { connected: false, gmail_email: null, connected_at: null };
    }
    if (appsRes.status === "fulfilled") {
      state.applications = Array.isArray(appsRes.value) ? appsRes.value : [];
    }
    if (repliesRes.status === "fulfilled") {
      state.replies = Array.isArray(repliesRes.value) ? repliesRes.value : [];
    }
    if (unreadRes.status === "fulfilled") {
      state.unreadCount = Number(unreadRes.value?.unread_count || 0);
    }
    if (notifRes.status === "fulfilled") {
      state.notifications = Array.isArray(notifRes.value?.notifications)
        ? notifRes.value.notifications
        : [];
      if (unreadRes.status !== "fulfilled") {
        state.unreadCount = state.notifications.filter((n) => !n.is_read).length;
      }
    }

    state.replyDetailsCache.clear();

    updateAuthUI();
    updateGmailUI();
    updateNavBadges();
    renderOverview();
    renderApplications();
    renderReplies();
    renderNotifications();

    refreshBtn.classList.remove("spinning");

    const failures = [appsRes, repliesRes, gmailRes].filter((r) => r.status === "rejected");
    if (failures.length) {
      toast("Some workspace data failed to load. Check the backend console.", "warning");
    } else if (showToast) {
      toast("Workspace refreshed.", "success", 2200);
    }
  }

  async function pollUnreadNotifications() {
    if (!state.backendOnline || !state.user) return;
    try {
      const data = await API.getUnreadCount();
      state.unreadCount = Number(data.unread_count || 0);
      updateUnreadBadge();
      if (!$("notification-panel").hidden) {
        await loadNotifications(false);
      }
    } catch {
      // Quietly skip transient poll errors
    }
  }

  function startNotificationPolling() {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = setInterval(pollUnreadNotifications, 30000);
  }

  function updateNavBadges() {
    $("app-nav-count").textContent = state.applications.length;
    $("reply-nav-count").textContent = state.replies.length;
    updateUnreadBadge();
  }

  function updateUnreadBadge() {
    const badge = $("notification-badge");
    badge.textContent = state.unreadCount > 99 ? "99+" : String(state.unreadCount);
    badge.hidden = state.unreadCount === 0;
    $("mark-all-read").disabled = state.unreadCount === 0;
    $("notification-summary").textContent = state.unreadCount
      ? `${state.unreadCount} unread notification${state.unreadCount === 1 ? "" : "s"}`
      : "You're all caught up.";
    $("overview-notif-sub").textContent = state.unreadCount
      ? `${state.unreadCount} unread alert${state.unreadCount === 1 ? "" : "s"}`
      : "All caught up";
  }

  // ========================================================================
  // Empty / Offline / Signed-Out Helpers
  // ========================================================================

  function emptyStateHTML(icon, title, message) {
    return `<div class="empty-state">
      <div class="empty-icon">${Icons.get(icon)}</div>
      <strong>${esc(title)}</strong>
      <p>${esc(message)}</p>
    </div>`;
  }

  function renderOfflineStates() {
    ["stat-total", "stat-sent", "stat-replies", "stat-interviews"].forEach((id) => {
      const el = $(id);
      el.textContent = "—";
      el.classList.add("is-empty");
    });
    $("status-response-rate").textContent = "API offline";
    $("pipeline-bar").innerHTML = `<div class="pipeline-empty">Backend offline</div>`;
    $("pipeline-legend").innerHTML = "";
    $("recent-applications").innerHTML = emptyStateHTML("alertCircle", "Backend unavailable", "Start the FastAPI server and click Retry.");
    $("recent-replies").innerHTML = emptyStateHTML("alertCircle", "Replies unavailable", "Reconnect to the backend to load recruiter replies.");
    $("overview-notifications").innerHTML = emptyStateHTML("bell", "Notifications unavailable", "Waiting for backend connection.");
    $("all-applications").innerHTML = emptyStateHTML("alertCircle", "Backend unavailable", "Could not fetch /applications.");
    $("all-replies").innerHTML = `<div class="card">${emptyStateHTML("alertCircle", "Backend unavailable", "Could not fetch /replies.")}</div>`;
    $("notification-list").innerHTML = emptyStateHTML("bell", "Offline", "Backend connection required.");
  }

  function renderSignedOutStates() {
    ["stat-total", "stat-sent", "stat-replies", "stat-interviews"].forEach((id) => {
      const el = $(id);
      el.textContent = "—";
      el.classList.add("is-empty");
    });
    state.lastDisplayedStats = { total: 0, sent: 0, replies: 0, interviews: 0 };
    $("app-nav-count").textContent = "0";
    $("reply-nav-count").textContent = "0";
    $("application-count-label").textContent = "Sign in with Google to view your applications.";
    $("reply-total-label").textContent = "Sign in to view recruiter replies";
    $("status-response-rate").textContent = "Sign in required";
    $("pipeline-bar").innerHTML = `<div class="pipeline-empty">Sign in to view pipeline</div>`;
    $("pipeline-legend").innerHTML = "";
    $("recent-applications").innerHTML = emptyStateHTML("shield", "Sign in required", "Log in with Google to load your recent internship applications.");
    $("recent-replies").innerHTML = emptyStateHTML("inbox", "Sign in required", "Recruiter replies will appear once you authenticate.");
    $("overview-notifications").innerHTML = emptyStateHTML("bell", "Sign in required", "Notifications are private to your account.");
    $("all-applications").innerHTML = emptyStateHTML("shield", "Sign in to track applications", "Click 'Sign in with Google' in the banner above or in Account & Gmail.");
    $("all-replies").innerHTML = `<div class="card">${emptyStateHTML("shield", "Sign in to view replies", "Recruiter reply intelligence requires an active Google session.")}</div>`;
    $("notification-list").innerHTML = emptyStateHTML("shield", "Not signed in", "Sign in with Google to see your notifications.");
    updateUnreadBadge();
  }

  // ========================================================================
  // Overview Rendering
  // ========================================================================

  function renderOverview() {
    if (!state.user) return;

    const total = state.applications.length;
    const sent = total;
    const repliesCount = state.replies.length;
    const uniqueRepliedApps = new Set(state.replies.map((r) => r.application_id).filter(Boolean));
    const interviewCount = state.applications.filter(
      (a) => (a.status || "").toLowerCase().includes("interview")
    ).length || state.replies.filter(
      (r) => (r.classification || "").toLowerCase().includes("interview")
    ).length;

    animateValue($("stat-total"), state.lastDisplayedStats.total, total);
    animateValue($("stat-sent"), state.lastDisplayedStats.sent, sent);
    animateValue($("stat-replies"), state.lastDisplayedStats.replies, repliesCount);
    animateValue($("stat-interviews"), state.lastDisplayedStats.interviews, interviewCount);
    state.lastDisplayedStats = { total, sent, replies: repliesCount, interviews: interviewCount };

    const rate = total > 0 ? Math.round((uniqueRepliedApps.size / total) * 100) : 0;
    $("status-response-rate").textContent = total > 0 ? `${rate}% response rate` : "No applications yet";

    renderPipelineBreakdown();

    const recentApps = state.applications.slice(0, 6);
    if (!recentApps.length) {
      $("recent-applications").innerHTML = emptyStateHTML(
        "briefcase",
        "No applications yet",
        "Head to Email Studio to draft and send your first personalized internship application."
      );
    } else {
      $("recent-applications").innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>Company &amp; role</th>
              <th>Applied</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            ${recentApps.map((a) => {
              const meta = getStatusMeta(a.status);
              return `<tr>
                <td>
                  <span class="cell-primary">${esc(a.company || "Unknown")}</span>
                  <span class="cell-secondary">${esc(a.job_title || "Role")}</span>
                </td>
                <td class="cell-date">${esc(formatDate(a.applied_at))}</td>
                <td><span class="status-badge ${meta.key}">${esc(a.status || "Applied")}</span></td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>`;
    }

    const recentReplies = state.replies.slice(0, 4);
    if (!recentReplies.length) {
      $("recent-replies").innerHTML = emptyStateHTML(
        "inbox",
        "No recruiter replies yet",
        "Pebble AI monitors your sent Gmail threads every minute for new responses."
      );
    } else {
      $("recent-replies").innerHTML = recentReplies.map((r) => {
        const meta = getStatusMeta(r.classification);
        const iconKey = meta.key === "interview" ? "calendar" : meta.key === "assessment" ? "clipboard" : meta.key === "rejected" ? "xCircle" : "messageSquare";
        const colorCls = meta.key === "interview" ? "emerald" : meta.key === "assessment" ? "amber" : meta.key === "rejected" ? "rose" : meta.key === "shortlisted" ? "violet" : "indigo";
        return `<div class="feed-item">
          <div class="feed-icon ${colorCls}">${Icons.get(iconKey)}</div>
          <div class="feed-copy">
            <strong>${esc(r.subject || r.classification || "Recruiter reply")}</strong>
            <p>${esc(r.sender || "Recruiter")} · ${esc(r.classification || "Replied")}</p>
            <small>${esc(formatRelativeTime(r.received_at))}</small>
          </div>
        </div>`;
      }).join("");
    }

    const recentNotifs = state.notifications.slice(0, 3);
    if (!recentNotifs.length) {
      $("overview-notifications").innerHTML = emptyStateHTML(
        "bell",
        "You're all caught up",
        "Alerts for interviews, assessments, and replies will appear here."
      );
    } else {
      $("overview-notifications").innerHTML = recentNotifs.map((n) => {
        const style = getNotificationStyle(n.notification_type);
        return `<div class="feed-item">
          <div class="feed-icon ${style.color}">${Icons.get(style.icon)}</div>
          <div class="feed-copy">
            <strong>${esc(n.title || "Update")}</strong>
            <p>${esc(n.message || "")}</p>
            <small>${esc(formatRelativeTime(n.created_at))}${n.is_read ? "" : " · Unread"}</small>
          </div>
        </div>`;
      }).join("");
    }
  }

  function renderPipelineBreakdown() {
    const total = state.applications.length;
    if (!total) {
      $("pipeline-bar").innerHTML = `<div class="pipeline-empty">No applications yet</div>`;
      $("pipeline-legend").innerHTML = "";
      return;
    }

    const buckets = [
      { label: "Applied", key: "applied", color: "#3b82f6", count: 0 },
      { label: "Replied", key: "replied", color: "#6366f1", count: 0 },
      { label: "Action Required", key: "action", color: "#ea580c", count: 0 },
      { label: "Assessment", key: "assessment", color: "#f59e0b", count: 0 },
      { label: "Shortlisted", key: "shortlisted", color: "#8b5cf6", count: 0 },
      { label: "Interview", key: "interview", color: "#10b981", count: 0 },
      { label: "Rejected", key: "rejected", color: "#ef4444", count: 0 }
    ];

    state.applications.forEach((app) => {
      const key = getStatusMeta(app.status).key;
      const bucket = buckets.find((b) => b.key === key) || buckets[0];
      bucket.count += 1;
    });

    const active = buckets.filter((b) => b.count > 0);
    $("pipeline-bar").innerHTML = active
      .map((b) => `<div class="pipeline-seg ${b.key}" style="width:${(b.count / total) * 100}%" title="${esc(b.label)}: ${b.count}"></div>`)
      .join("");

    $("pipeline-legend").innerHTML = active
      .map((b) => `<span class="legend-item"><span class="legend-swatch" style="background:${b.color}"></span>${esc(b.label)} <strong>${b.count}</strong></span>`)
      .join("");
  }

  // ========================================================================
  // Email Studio (Resume Upload + Generation + Composer + Approval Send)
  // ========================================================================

  function updateStepperState() {
    const s1 = $("step-1");
    const s2 = $("step-2");
    const s3 = $("step-3");
    s1.classList.toggle("done", state.resumeSession.uploaded);
    s1.classList.toggle("active", !state.resumeSession.uploaded && !state.generatedEmailReady);
    s2.classList.toggle("done", state.generatedEmailReady);
    s2.classList.toggle("active", !state.generatedEmailReady);
    s3.classList.toggle("active", state.generatedEmailReady);
  }

  function updateWordCount() {
    const text = $("email-body").value.trim();
    const words = text ? text.split(/\s+/).length : 0;
    $("composer-word-count").textContent = `${words} word${words === 1 ? "" : "s"}`;
  }

  function parseSubjectAndBody(rawText, fallbackSubject) {
    const text = (rawText || "").trim();
    const match = text.match(/^(?:\*\*)?Subject:(?:\*\*)?\s*(.+?)(?:\r?\n){1,2}([\s\S]*)$/i);
    if (match) {
      return {
        subject: match[1].replace(/^\*\*|\*\*$/g, "").trim() || fallbackSubject,
        body: match[2].trim()
      };
    }
    return { subject: fallbackSubject, body: text };
  }

  async function handleResumeUpload(file) {
    if (!file) return;
    if (!state.user) {
      toast("Please sign in with Google before uploading your resume.", "warning");
      return;
    }

    const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (![".pdf", ".docx"].includes(ext)) {
      toast("Only PDF and DOCX files are supported.", "error");
      return;
    }

    $("resume-status-dot").className = "status-dot warning";
    $("resume-status-title").textContent = `Uploading ${file.name}…`;
    $("resume-status-meta").textContent = "Extracting text and indexing chunks into ChromaDB.";

    try {
      const result = await API.uploadResume(file);
      state.resumeSession = {
        uploaded: true,
        fileName: file.name,
        chunks: result.total_chunks ?? null,
        uploadedAt: new Date().toISOString()
      };
      $("resume-status-dot").className = "status-dot online";
      $("resume-status-title").textContent = `${file.name} indexed`;
      $("resume-status-meta").textContent = `${result.total_chunks ?? "—"} semantic chunks ready for email personalization.`;
      $("step-1-sub").textContent = `${file.name} ready`;
      updateStepperState();
      updateHeroAndReadinessUI();
      renderSettings();
      toast("Resume uploaded and indexed successfully.", "success");
    } catch (error) {
      $("resume-status-dot").className = "status-dot offline";
      $("resume-status-title").textContent = "Upload failed";
      $("resume-status-meta").textContent = error.message;
      toast(`Resume upload failed: ${error.message}`, "error");
    }
  }

  async function handleGenerateEmail() {
    if (!state.user) {
      toast("Please sign in with Google to generate emails.", "warning");
      return;
    }

    const company = $("company").value.trim();
    const jobTitle = $("job-title").value.trim();
    const recruiterEmail = $("recruiter-email").value.trim();
    const jd = $("job-description").value.trim();
    const tone = $("email-tone").value;

    const fb = $("generate-feedback");
    if (!company || !jobTitle || !recruiterEmail || !jd) {
      setInlineFeedback(fb, "Please complete company, job title, recruiter email, and job description.", "error");
      toast("Complete all required role details first.", "warning");
      return;
    }

    const btn = $("generate-btn");
    const defaultHTML = btn.innerHTML;
    setButtonLoading(btn, true, "Generating draft…", defaultHTML);
    setInlineFeedback(fb, "Retrieving resume context and generating a tailored email with Groq…", "info");

    try {
      const result = await API.previewEmail(jd, tone);
      const fallbackSubject = `Application for ${jobTitle} at ${company}`;
      const parsed = parseSubjectAndBody(result.generated_email || "", fallbackSubject);

      $("composer-to-display").value = recruiterEmail;
      $("email-subject").value = parsed.subject;
      $("email-body").value = parsed.body;
      updateWordCount();

      $("approve-send").checked = false;
      $("send-btn").disabled = true;
      state.generatedEmailReady = true;
      $("preview-panel").hidden = false;
      setInlineFeedback(fb, "Draft generated. Review and approve below before sending.", "success");
      setInlineFeedback($("send-feedback"), "Tick the approval box to enable sending.", "info");
      updateStepperState();

      $("preview-panel").scrollIntoView({
        behavior: prefersReducedMotion ? "auto" : "smooth",
        block: "start"
      });
      toast("Your personalized draft is ready to review.", "success");
    } catch (error) {
      setInlineFeedback(fb, `Generation failed: ${error.message}`, "error");
      toast(`Email generation failed: ${error.message}`, "error");
    } finally {
      setButtonLoading(btn, false, "", defaultHTML);
    }
  }

  async function handleSendEmail() {
    if (!state.user) {
      toast("Please sign in with Google first.", "warning");
      return;
    }
    if (!state.gmail.connected) {
      toast("Connect your Gmail account in Account & Gmail before sending.", "warning");
      setInlineFeedback($("send-feedback"), "Gmail is not connected yet.", "error");
      return;
    }
    if (!$("approve-send").checked) {
      toast("Please approve the email before sending.", "warning");
      return;
    }

    const payload = {
      to: $("recruiter-email").value.trim(),
      subject: $("email-subject").value.trim(),
      body: $("email-body").value,
      approved: true,
      company: $("company").value.trim(),
      job_title: $("job-title").value.trim(),
      job_description: $("job-description").value.trim()
    };

    if (!payload.to || !payload.subject || !payload.body.trim()) {
      setInlineFeedback($("send-feedback"), "Recipient, subject, and message body are required.", "error");
      return;
    }

    const btn = $("send-btn");
    const defaultHTML = btn.innerHTML;
    setButtonLoading(btn, true, "Sending via Gmail…", defaultHTML);
    setInlineFeedback($("send-feedback"), "Sending approved email and recording application…", "info");

    try {
      const result = await API.sendEmail(payload);
      toast(result.message || "Email sent and application saved!", "success");

      $("application-form").reset();
      $("jd-char-count").textContent = "0 characters";
      $("preview-panel").hidden = true;
      $("approve-send").checked = false;
      state.generatedEmailReady = false;
      setInlineFeedback($("generate-feedback"), "", "info");
      setInlineFeedback($("send-feedback"), "", "info");
      updateStepperState();

      await refreshAllData(false);
      showPage("applications");
    } catch (error) {
      setInlineFeedback($("send-feedback"), `Failed to send: ${error.message}`, "error");
      toast(`Couldn't send email: ${error.message}`, "error");
      setButtonLoading(btn, false, "", defaultHTML);
      btn.disabled = !$("approve-send").checked;
    }
  }

  // ========================================================================
  // Application Tracker (Search, Filter, Sort, Expandable Details)
  // ========================================================================

  function getLatestReplyForApp(appId) {
    return state.replies.find((r) => r.application_id === appId) || null;
  }

  function getFilteredApplications() {
    const query = state.appSearch.trim().toLowerCase();
    const statusFilter = state.appStatusFilter;

    let list = state.applications.filter((app) => {
      if (statusFilter !== "all" && (app.status || "Applied").toLowerCase() !== statusFilter.toLowerCase()) {
        return false;
      }
      if (!query) return true;
      const latestReply = getLatestReplyForApp(app.id);
      const haystack = [
        app.company,
        app.job_title,
        app.recruiter_email,
        app.status,
        latestReply?.subject
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(query);
    });

    list = [...list].sort((a, b) => {
      if (state.appSort === "oldest") {
        return new Date(a.applied_at || 0) - new Date(b.applied_at || 0);
      }
      if (state.appSort === "company-asc") {
        return (a.company || "").localeCompare(b.company || "");
      }
      if (state.appSort === "status") {
        return getStatusMeta(a.status).order - getStatusMeta(b.status).order;
      }
      return new Date(b.applied_at || 0) - new Date(a.applied_at || 0);
    });

    return list;
  }

  function renderApplicationDetailsHTML(app, detailData, loading) {
    const latestFromList = getLatestReplyForApp(app.id);
    const repliesList = detailData?.replies ?? (latestFromList ? [latestFromList] : []);
    const interviewInfo = repliesList
      .map((r) => r.analysis?.interview_datetime)
      .find(Boolean);
    const assessmentInfo = repliesList
      .map((r) => r.analysis?.assessment_deadline)
      .find(Boolean);

    let repliesSection = "";
    if (loading) {
      repliesSection = `<div class="skeleton-row"></div>`;
    } else if (!repliesList.length) {
      repliesSection = `<div class="reply-thread-box">
        <small style="color:var(--ink-muted)">No recruiter response recorded yet for this application thread.</small>
      </div>`;
    } else {
      repliesSection = repliesList.map((r) => {
        const a = r.analysis || {};
        const instructions = Array.isArray(a.important_instructions) ? a.important_instructions : [];
        const actions = Array.isArray(a.next_actions) ? a.next_actions : [];
        const meta = getStatusMeta(r.classification);
        return `<div class="reply-thread-box">
          <div class="reply-thread-head">
            <div>
              <strong>${esc(r.subject || "Recruiter response")}</strong>
              <small>${esc(r.sender || "Unknown sender")} · ${esc(formatDateTime(r.received_at))}</small>
            </div>
            <span class="status-badge ${meta.key}">${esc(r.classification || "Replied")}</span>
          </div>
          <div class="reply-thread-body">${esc(r.body || "No message body available.")}</div>
          ${instructions.length ? `<div class="insight-callout" style="margin-top:10px"><strong>Important instructions</strong><ul>${instructions.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>` : ""}
          ${actions.length ? `<div class="insight-callout" style="margin-top:8px"><strong>Next actions</strong><ul>${actions.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>` : ""}
        </div>`;
      }).join("");
    }

    return `<div class="app-details">
      <div class="app-details-meta">
        <div class="mini-stat"><small>Recruiter email</small><strong>${esc(app.recruiter_email || "Not recorded")}</strong></div>
        <div class="mini-stat"><small>Application ID</small><strong>#${esc(app.id)}</strong></div>
        <div class="mini-stat"><small>Interview details</small><strong>${esc(interviewInfo || "Not scheduled")}</strong></div>
        <div class="mini-stat"><small>Assessment deadline</small><strong>${esc(assessmentInfo || "None mentioned")}</strong></div>
      </div>
      ${repliesSection}
    </div>`;
  }

  function renderApplications() {
    if (!state.user) return;

    const total = state.applications.length;
    const filtered = getFilteredApplications();
    $("application-count-label").textContent =
      filtered.length === total
        ? `${total} application${total === 1 ? "" : "s"} in your workspace`
        : `Showing ${filtered.length} of ${total} application${total === 1 ? "" : "s"}`;

    if (!total) {
      $("all-applications").innerHTML = emptyStateHTML(
        "briefcase",
        "No applications yet",
        "Create your first personalized internship email in Email Studio to start tracking your pipeline."
      );
      return;
    }

    if (!filtered.length) {
      $("all-applications").innerHTML = emptyStateHTML(
        "search",
        "No matching applications",
        "Try clearing your search query or switching to a different status filter."
      );
      return;
    }

    const header = `<div class="tracker-head-row" aria-hidden="true">
      <span>Company &amp; role</span>
      <span>Recruiter email</span>
      <span>Reply subject</span>
      <span>Date applied</span>
      <span>Status</span>
      <span></span>
    </div>`;

    const rows = filtered.map((app) => {
      const meta = getStatusMeta(app.status);
      const latestReply = getLatestReplyForApp(app.id);
      const isExpanded = state.expandedAppId === app.id;
      const cached = state.replyDetailsCache.get(app.id);

      return `<div class="app-row-card ${isExpanded ? "expanded" : ""}" data-app-id="${Number(app.id)}">
        <button class="app-row-trigger" type="button" data-toggle-app="${Number(app.id)}" aria-expanded="${isExpanded}">
          <div class="app-company">
            <strong>${esc(app.company || "Unknown")}</strong>
            <small>${esc(app.job_title || "Role not specified")}</small>
          </div>
          <div class="app-email-cell">
            <span class="app-col-label">Recruiter</span>
            <span class="app-email" title="${esc(app.recruiter_email || "")}">${esc(app.recruiter_email || "—")}</span>
          </div>
          <div class="app-subject-cell">
            <span class="app-col-label">Subject</span>
            <span class="app-subject ${latestReply?.subject ? "" : "muted"}" title="${esc(latestReply?.subject || "")}">${esc(latestReply?.subject || "Awaiting reply")}</span>
          </div>
          <div class="app-date-cell">
            <span class="app-col-label">Applied</span>
            <span class="cell-date">${esc(formatDate(app.applied_at))}</span>
          </div>
          <div class="app-status-cell">
            <span class="status-badge ${meta.key}">${esc(app.status || "Applied")}</span>
          </div>
          <span class="app-chevron">${Icons.get("chevronDown")}</span>
        </button>
        ${isExpanded ? renderApplicationDetailsHTML(app, cached?.data, cached?.loading) : ""}
      </div>`;
    }).join("");

    $("all-applications").innerHTML = header + rows;
  }

  async function toggleApplicationExpand(appId) {
    if (state.expandedAppId === appId) {
      state.expandedAppId = null;
      renderApplications();
      return;
    }

    state.expandedAppId = appId;
    if (!state.replyDetailsCache.has(appId)) {
      state.replyDetailsCache.set(appId, { loading: true, data: null });
      renderApplications();
      try {
        const data = await API.getApplicationReplies(appId);
        state.replyDetailsCache.set(appId, { loading: false, data });
      } catch (err) {
        state.replyDetailsCache.set(appId, { loading: false, data: null });
        toast(`Couldn't load thread replies: ${err.message}`, "error");
      }
    }
    if (state.expandedAppId === appId) renderApplications();
  }

  // ========================================================================
  // Recruiter Replies Page
  // ========================================================================

  function renderReplies() {
    if (!state.user) return;

    const total = state.replies.length;
    const filtered = state.replyFilter === "all"
      ? state.replies
      : state.replies.filter((r) => (r.classification || "").toLowerCase() === state.replyFilter.toLowerCase());

    $("reply-total-label").textContent = `${total} repl${total === 1 ? "y" : "ies"} processed`;
    $("reply-nav-count").textContent = total;

    if (!total) {
      $("all-replies").innerHTML = `<div class="card" style="grid-column:1/-1">${emptyStateHTML(
        "inbox",
        "No recruiter replies processed yet",
        "Once recruiters respond to your sent Gmail threads, Pebble AI classifies each message and extracts key dates here."
      )}</div>`;
      return;
    }

    if (!filtered.length) {
      $("all-replies").innerHTML = `<div class="card" style="grid-column:1/-1">${emptyStateHTML(
        "search",
        `No "${state.replyFilter}" replies`,
        "Switch the filter above to see all recruiter responses."
      )}</div>`;
      return;
    }

    $("all-replies").innerHTML = filtered.map((r) => {
      const a = r.analysis || {};
      const meta = getStatusMeta(r.classification);
      const instructions = Array.isArray(a.important_instructions) ? a.important_instructions : [];
      const actions = Array.isArray(a.next_actions) ? a.next_actions : [];
      return `<article class="card reply-card">
        <div class="reply-card-head">
          <div>
            <h3>${esc(r.subject || "Recruiter reply")}</h3>
            <div class="reply-sender">${esc(r.sender || "Unknown sender")} · ${esc(formatDateTime(r.received_at))}</div>
          </div>
          <span class="status-badge ${meta.key}">${esc(r.classification || "Uncertain")}</span>
        </div>
        <div class="reply-body">${esc(r.body || "No message body available.")}</div>
        <div class="insight-grid">
          <div class="insight-box">
            <small>Interview date &amp; time</small>
            <strong>${esc(a.interview_datetime || "Not mentioned")}</strong>
          </div>
          <div class="insight-box">
            <small>Assessment deadline</small>
            <strong>${esc(a.assessment_deadline || "Not mentioned")}</strong>
          </div>
        </div>
        ${instructions.length ? `<div class="insight-callout"><strong>Important instructions</strong><ul>${instructions.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>` : ""}
        ${actions.length ? `<div class="insight-callout"><strong>Recommended next step</strong><ul>${actions.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>` : ""}
      </article>`;
    }).join("");
  }

  // ========================================================================
  // Notifications
  // ========================================================================

  function getNotificationStyle(type = "general") {
    const t = (type || "").toLowerCase();
    if (t.includes("interview")) return { icon: "calendar", color: "emerald" };
    if (t.includes("shortlist")) return { icon: "award", color: "violet" };
    if (t.includes("assessment")) return { icon: "clipboard", color: "amber" };
    if (t.includes("reject")) return { icon: "xCircle", color: "rose" };
    if (t.includes("info")) return { icon: "alertTriangle", color: "amber" };
    return { icon: "bell", color: "indigo" };
  }

  function renderNotifications() {
    updateUnreadBadge();
    const list = state.notifFilter === "unread"
      ? state.notifications.filter((n) => !n.is_read)
      : state.notifications;

    if (!state.user) {
      $("notification-list").innerHTML = emptyStateHTML("shield", "Not signed in", "Sign in with Google to see your notifications.");
      return;
    }

    if (!list.length) {
      $("notification-list").innerHTML = emptyStateHTML(
        "bell",
        state.notifFilter === "unread" ? "No unread notifications" : "No notifications yet",
        "Recruiter reply updates and interview alerts will appear here."
      );
      return;
    }

    $("notification-list").innerHTML = list.map((n) => {
      const style = getNotificationStyle(n.notification_type);
      return `<article class="notification-item ${n.is_read ? "is-read" : "is-unread"}">
        <span class="notif-icon-box ${style.color}">${Icons.get(style.icon)}</span>
        <div class="notification-copy">
          <strong>${esc(n.title || "Pebble AI update")}</strong>
          <p>${esc(n.message || "")}</p>
          <small>${esc(formatRelativeTime(n.created_at))}</small>
        </div>
        ${n.is_read ? "" : `<button class="notif-read-btn" type="button" data-read-notification="${Number(n.id)}" title="Mark as read" aria-label="Mark notification as read">${Icons.get("check")}</button>`}
      </article>`;
    }).join("");
  }

  async function loadNotifications(showErrors = false) {
    if (!state.user) return;
    try {
      const unreadOnly = state.notifFilter === "unread";
      const result = await API.getNotifications(unreadOnly);
      if (!unreadOnly) {
        state.notifications = Array.isArray(result.notifications) ? result.notifications : [];
        state.unreadCount = state.notifications.filter((n) => !n.is_read).length;
      } else {
        const unreadRes = Array.isArray(result.notifications) ? result.notifications : [];
        state.unreadCount = unreadRes.length;
        state.notifications = [
          ...unreadRes,
          ...state.notifications.filter((existing) => !unreadRes.some((u) => u.id === existing.id))
        ];
      }
      renderNotifications();
      if (state.activePage === "overview") renderOverview();
    } catch (error) {
      $("notification-list").innerHTML = emptyStateHTML("alertCircle", "Couldn't load notifications", error.message);
      if (showErrors) toast(`Notifications unavailable: ${error.message}`, "error");
    }
  }

  async function markNotificationRead(id) {
    try {
      await API.markNotificationRead(id);
      const target = state.notifications.find((n) => String(n.id) === String(id));
      if (target && !target.is_read) {
        target.is_read = true;
        state.unreadCount = Math.max(0, state.unreadCount - 1);
      }
      renderNotifications();
      if (state.activePage === "overview") renderOverview();
    } catch (error) {
      toast(`Couldn't update notification: ${error.message}`, "error");
    }
  }

  async function markAllNotificationsRead() {
    try {
      await API.markAllNotificationsRead();
      state.notifications.forEach((n) => { n.is_read = true; });
      state.unreadCount = 0;
      renderNotifications();
      if (state.activePage === "overview") renderOverview();
      toast("All notifications marked as read.", "success");
    } catch (error) {
      toast(`Couldn't update notifications: ${error.message}`, "error");
    }
  }

  // ========================================================================
  // Job Boards (Quick-Access External Links Only)
  // ========================================================================

  function renderJobBoards() {
    $("job-boards-grid").innerHTML = JOB_BOARDS.map((board) => `
      <article class="board-card">
        <div class="board-card-top">
          <span class="board-logo" style="background:${board.color}" aria-hidden="true">${esc(board.abbr)}</span>
          <span class="board-tag">${esc(board.tag)}</span>
        </div>
        <div>
          <h3>${esc(board.name)}</h3>
        </div>
        <p>${esc(board.description)}</p>
        <a class="board-link" href="${esc(board.url)}" target="_blank" rel="noopener noreferrer">
          <span>Open ${esc(board.name)}</span>
          ${Icons.get("externalLink")}
        </a>
      </article>`).join("");
  }

  // ========================================================================
  // Account & Gmail Settings Page
  // ========================================================================

  function renderSettings() {
    const signedIn = Boolean(state.user);

    const gBadge = $("google-status-badge");
    if (!state.backendOnline) {
      gBadge.className = "status-badge neutral";
      gBadge.textContent = "Offline";
    } else if (signedIn) {
      gBadge.className = "status-badge interview";
      gBadge.textContent = "Connected";
    } else {
      gBadge.className = "status-badge neutral";
      gBadge.textContent = "Not signed in";
    }

    $("settings-user-name").textContent = signedIn ? (state.user.name || "Google User") : "Not signed in";
    $("settings-user-email").textContent = signedIn ? (state.user.email || "") : "Sign in with your Google account to access Pebble AI.";
    const idEl = $("settings-user-id");
    if (signedIn && state.user.id != null) {
      idEl.hidden = false;
      idEl.textContent = `Workspace User ID: ${state.user.id}`;
    } else {
      idEl.hidden = true;
    }

    $("google-login-btn").hidden = signedIn;
    $("logout-btn").hidden = !signedIn;

    const gmBadge = $("gmail-status-badge");
    if (!signedIn) {
      gmBadge.className = "status-badge neutral";
      gmBadge.textContent = "Sign in first";
      $("gmail-detail-status").textContent = "Requires Google sign-in";
      $("gmail-detail-email").textContent = "—";
      $("gmail-detail-date").textContent = "—";
      $("gmail-connect-btn").disabled = true;
      $("gmail-connect-btn").hidden = false;
      $("gmail-disconnect-btn").hidden = true;
    } else if (state.gmail.connected) {
      gmBadge.className = "status-badge interview";
      gmBadge.textContent = "Connected";
      $("gmail-detail-status").textContent = "Connected & monitoring active";
      $("gmail-detail-email").textContent = state.gmail.gmail_email || "—";
      $("gmail-detail-date").textContent = formatDateTime(state.gmail.connected_at);
      $("gmail-connect-btn").disabled = false;
      $("gmail-connect-btn").hidden = false;
      $("gmail-connect-btn").innerHTML = `${Icons.get("refresh")}<span>Reconnect Gmail</span>`;
      $("gmail-disconnect-btn").hidden = false;
    } else {
      gmBadge.className = "status-badge assessment";
      gmBadge.textContent = "Not connected";
      $("gmail-detail-status").textContent = "Disconnected";
      $("gmail-detail-email").textContent = "None linked";
      $("gmail-detail-date").textContent = "—";
      $("gmail-connect-btn").disabled = false;
      $("gmail-connect-btn").hidden = false;
      $("gmail-connect-btn").innerHTML = `${Icons.get("mail")}<span>Connect Gmail</span>`;
      $("gmail-disconnect-btn").hidden = true;
    }

    const rBadge = $("settings-resume-badge");
    if (state.resumeSession.uploaded) {
      rBadge.className = "status-badge interview";
      rBadge.textContent = "Uploaded";
      $("settings-resume-name").textContent = state.resumeSession.fileName;
      $("settings-resume-chunks").textContent = state.resumeSession.chunks != null ? `${state.resumeSession.chunks} chunks` : "—";
      $("settings-resume-time").textContent = formatDateTime(state.resumeSession.uploadedAt);
    } else {
      rBadge.className = "status-badge neutral";
      rBadge.textContent = "Session only";
      $("settings-resume-name").textContent = "None in current session";
      $("settings-resume-chunks").textContent = "—";
      $("settings-resume-time").textContent = "—";
    }

    updateDiagnosticsUI();
  }

  // ========================================================================
  // OAuth Navigation — Same-tab flow to preserve the OAuth session cookie
  // ========================================================================

  function openOAuthFlow(url, label) {
    if (oauthNavigationStarted) return;

    oauthNavigationStarted = true;

    const gmailButton = $("gmail-connect-btn");
    if (gmailButton) {
      gmailButton.disabled = true;
    }

    toast(`Redirecting to ${label}...`, "info", 1800);
    window.location.assign(url);
  }

  // ========================================================================
  // Event Binding
  // ========================================================================

  function bindEvents() {
    document.querySelectorAll("[data-page]").forEach((el) => {
      el.addEventListener("click", (e) => {
        if (el.tagName === "A") e.preventDefault();
        showPage(el.dataset.page);
      });
    });
    document.querySelectorAll("[data-go]").forEach((el) => {
      el.addEventListener("click", () => showPage(el.dataset.go));
    });

    $("menu-toggle").addEventListener("click", openMobileDrawer);
    $("sidebar-close").addEventListener("click", closeMobileDrawer);
    $("sidebar-backdrop").addEventListener("click", closeMobileDrawer);

    $("refresh-btn").addEventListener("click", () => refreshAllData(true));
    $("applications-refresh").addEventListener("click", () => refreshAllData(true));
    $("replies-refresh").addEventListener("click", () => refreshAllData(true));
    $("settings-refresh-btn").addEventListener("click", () => refreshAllData(true));
    $("offline-retry-btn").addEventListener("click", () => refreshAllData(true));

    // Google sign-in actions
    $("auth-banner-login-btn").addEventListener("click", () => {
      openOAuthFlow(API.googleLoginUrl(), "Google sign-in");
    });
    $("auth-recheck-btn").addEventListener("click", () => refreshAllData(true));

    $("google-login-btn").addEventListener("click", () => {
      openOAuthFlow(API.googleLoginUrl(), "Google sign-in");
    });

    // Gmail OAuth: same tab, single request, protected against repeated clicks.
    $("gmail-connect-btn").addEventListener("click", (event) => {
      event.preventDefault();

      if (oauthNavigationStarted) return;

      openOAuthFlow(API.gmailConnectUrl(), "Gmail connection");
    });

    $("gmail-disconnect-btn").addEventListener("click", () => {
      openConfirmModal({
        title: "Disconnect Gmail?",
        message: "Pebble AI will stop sending emails and monitoring replies for your connected Gmail address until you reconnect it.",
        confirmLabel: "Disconnect Gmail",
        onConfirm: async () => {
          try {
            await API.disconnectGmail();
            state.gmail = { connected: false, gmail_email: null, connected_at: null };
            updateGmailUI();
            toast("Gmail disconnected successfully.", "success");
          } catch (err) {
            toast(`Failed to disconnect Gmail: ${err.message}`, "error");
          }
        }
      });
    });

    $("logout-btn").addEventListener("click", () => {
      openConfirmModal({
        title: "Log out of Pebble AI?",
        message: "This clears your active session cookie. You can sign back in with Google anytime.",
        confirmLabel: "Log out",
        onConfirm: async () => {
          try {
            await API.logout();
            state.user = null;
            state.gmail = { connected: false, gmail_email: null, connected_at: null };
            state.applications = [];
            state.replies = [];
            state.notifications = [];
            state.unreadCount = 0;
            state.expandedAppId = null;
            state.replyDetailsCache.clear();
            updateAuthUI();
            updateGmailUI();
            renderSignedOutStates();
            toast("Logged out successfully.", "success");
          } catch (err) {
            toast(`Logout failed: ${err.message}`, "error");
          }
        }
      });
    });

    // Notification panel
    $("notification-toggle").addEventListener("click", async () => {
      const panel = $("notification-panel");
      const opening = panel.hidden;
      panel.hidden = !opening;
      $("notification-toggle").setAttribute("aria-expanded", String(opening));
      if (opening) await loadNotifications(true);
    });

    $("overview-open-notifs").addEventListener("click", async () => {
      const panel = $("notification-panel");
      panel.hidden = false;
      $("notification-toggle").setAttribute("aria-expanded", "true");
      await loadNotifications(true);
      $("notification-toggle").scrollIntoView({ behavior: prefersReducedMotion ? "auto" : "smooth", block: "nearest" });
    });

    $("notification-list").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-read-notification]");
      if (btn) markNotificationRead(btn.dataset.readNotification);
    });

    $("mark-all-read").addEventListener("click", markAllNotificationsRead);

    document.querySelectorAll("[data-notif-filter]").forEach((tab) => {
      tab.addEventListener("click", () => {
        state.notifFilter = tab.dataset.notifFilter;
        document.querySelectorAll("[data-notif-filter]").forEach((t) => t.classList.toggle("active", t === tab));
        renderNotifications();
      });
    });

    document.addEventListener("click", (e) => {
      const wrap = $("notification-wrap");
      if (wrap && !wrap.contains(e.target) && !e.target.closest("#overview-open-notifs")) {
        $("notification-panel").hidden = true;
        $("notification-toggle").setAttribute("aria-expanded", "false");
      }
    });

    // Email Studio events
    $("job-description").addEventListener("input", () => {
      const len = $("job-description").value.length;
      $("jd-char-count").textContent = `${len.toLocaleString()} character${len === 1 ? "" : "s"}`;
    });

    $("resume-file").addEventListener("change", (e) => {
      const file = e.target.files?.[0];
      if (file) handleResumeUpload(file);
    });

    const dropZone = $("upload-zone");
    ["dragenter", "dragover"].forEach((evt) => {
      dropZone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropZone.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((evt) => {
      dropZone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropZone.classList.remove("dragover");
      });
    });
    dropZone.addEventListener("drop", (e) => {
      const file = e.dataTransfer?.files?.[0];
      if (file) handleResumeUpload(file);
    });

    $("generate-btn").addEventListener("click", handleGenerateEmail);
    $("regenerate-btn").addEventListener("click", handleGenerateEmail);
    $("email-body").addEventListener("input", updateWordCount);
    $("recruiter-email").addEventListener("input", () => {
      if (state.generatedEmailReady) $("composer-to-display").value = $("recruiter-email").value.trim();
    });

    $("copy-draft-btn").addEventListener("click", async () => {
      const full = `Subject: ${$("email-subject").value}\n\n${$("email-body").value}`;
      try {
        await navigator.clipboard.writeText(full);
        toast("Draft copied to clipboard.", "success", 2200);
      } catch {
        toast("Couldn't access clipboard.", "error");
      }
    });

    $("approve-send").addEventListener("change", () => {
      $("send-btn").disabled = !$("approve-send").checked || !state.generatedEmailReady;
    });
    $("send-btn").addEventListener("click", handleSendEmail);

    // Application tracker filters
    $("app-search").addEventListener("input", (e) => {
      state.appSearch = e.target.value;
      renderApplications();
    });
    $("app-sort").addEventListener("change", (e) => {
      state.appSort = e.target.value;
      renderApplications();
    });
    $("app-status-filters").addEventListener("click", (e) => {
      const pill = e.target.closest("[data-status]");
      if (!pill) return;
      state.appStatusFilter = pill.dataset.status;
      document.querySelectorAll("#app-status-filters .filter-pill").forEach((p) => {
        p.classList.toggle("active", p === pill);
      });
      renderApplications();
    });
    $("all-applications").addEventListener("click", (e) => {
      const trigger = e.target.closest("[data-toggle-app]");
      if (trigger) toggleApplicationExpand(Number(trigger.dataset.toggleApp));
    });

    // Recruiter replies filters
    $("reply-filters").addEventListener("click", (e) => {
      const pill = e.target.closest("[data-reply-filter]");
      if (!pill) return;
      state.replyFilter = pill.dataset.replyFilter;
      document.querySelectorAll("#reply-filters .filter-pill").forEach((p) => {
        p.classList.toggle("active", p === pill);
      });
      renderReplies();
    });

    // Modal events
    $("confirm-modal-close").addEventListener("click", closeConfirmModal);
    $("confirm-modal-cancel").addEventListener("click", closeConfirmModal);
    $("confirm-modal").addEventListener("click", (e) => {
      if (e.target === $("confirm-modal")) closeConfirmModal();
    });
    $("confirm-modal-ok").addEventListener("click", async () => {
      const cb = state.confirmCallback;
      closeConfirmModal();
      if (typeof cb === "function") await cb();
    });

    // Keyboard Escape closes overlays
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      closeConfirmModal();
      closeMobileDrawer();
      $("notification-panel").hidden = true;
      $("notification-toggle").setAttribute("aria-expanded", "false");
    });

    // Refresh auth/Gmail status when returning to the page.
    window.addEventListener("focus", () => {
      if (document.visibilityState === "visible" && state.backendOnline && (!state.user || !state.gmail.connected)) {
        refreshAllData(false);
      }
    });
  }

  // ========================================================================
  // Boot
  // ========================================================================

  function init() {
    Icons.hydrate(document);
    renderJobBoards();

    const now = new Date();
    $("overview-date").textContent = now
      .toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })
      .toUpperCase();

    updateDiagnosticsUI();
    updateStepperState();
    bindEvents();
    initJdIntelligence();
    initColdOutreach();

    const initialHash = window.location.hash.replace("#", "");
    if (PAGE_LABELS[initialHash]) {
      showPage(initialHash, false);
    }

    refreshAllData(false);
    startNotificationPolling();
  }

  // =========================================================
  // JD INTELLIGENCE & APPLICATION FORM ASSISTANCE
  // =========================================================
  function initJdIntelligence() {
    const textInput = $("jd-intel-text");
    const fileInput = $("jd-intel-image");
    const dropzone = $("jd-dropzone");
    const previewWrap = $("jd-image-preview-wrap");
    const previewImg = $("jd-image-preview");
    const clearBtn = $("jd-clear-image");
    const analyzeBtn = $("jd-analyze-btn");
    const statusEl = $("jd-analyze-status");
    const resultsContainer = $("jd-results-container");
    const assistCard = $("jd-form-assist-card");

    if (!analyzeBtn || !textInput || !fileInput) return;

    let selectedImageFile = null;
    let lastExtractedJd = "";

    function setImageFile(file) {
      if (!file) return;
      const allowed = ["image/png", "image/jpeg", "image/webp"];
      if (!allowed.includes(file.type)) {
        statusEl.textContent = "Unsupported format. Use PNG, JPEG, or WEBP.";
        return;
      }
      if (file.size > 5 * 1024 * 1024) {
        statusEl.textContent = "Image exceeds 5 MB limit.";
        return;
      }
      selectedImageFile = file;
      const reader = new FileReader();
      reader.onload = (e) => {
        previewImg.src = e.target.result;
        previewWrap.hidden = false;
      };
      reader.readAsDataURL(file);
      statusEl.textContent = "";
    }

    dropzone.addEventListener("click", (e) => {
      if (e.target === clearBtn) return;
      fileInput.click();
    });

    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    });

    dropzone.addEventListener("dragleave", () => {
      dropzone.classList.remove("is-dragover");
    });

    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-dragover");
      if (e.dataTransfer.files && e.dataTransfer.files[0]) {
        setImageFile(e.dataTransfer.files[0]);
      }
    });

    fileInput.addEventListener("change", () => {
      if (fileInput.files && fileInput.files[0]) {
        setImageFile(fileInput.files[0]);
      }
    });

    clearBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      selectedImageFile = null;
      fileInput.value = "";
      previewImg.src = "";
      previewWrap.hidden = true;
    });

    function renderBulletList(el, items, emptyText) {
      el.innerHTML = "";
      if (!items || !items.length) {
        const li = document.createElement("li");
        li.className = "muted";
        li.textContent = emptyText;
        el.appendChild(li);
        return;
      }
      items.forEach((item) => {
        const li = document.createElement("li");
        li.textContent = item;
        el.appendChild(li);
      });
    }

    function renderSkillGroup(container, title, items) {
      if (!items || !items.length) return;
      const wrap = document.createElement("div");
      wrap.className = "jd-skill-group";
      const label = document.createElement("strong");
      label.textContent = title;
      const tags = document.createElement("div");
      tags.className = "jd-tags";
      items.forEach((s) => {
        const span = document.createElement("span");
        span.className = "jd-tag";
        span.textContent = s;
        tags.appendChild(span);
      });
      wrap.appendChild(label);
      wrap.appendChild(tags);
      container.appendChild(wrap);
    }

    function renderAnalysis(data) {
      lastExtractedJd = data.extracted_jd_text || textInput.value.trim();

      // 1. Role Overview
      const ro = data.role_overview || {};
      const roEl = $("jd-role-overview");
      roEl.innerHTML = "";
      [
        ["Job Title", ro.job_title],
        ["Company", ro.company_name],
        ["Type", ro.employment_type],
        ["Location", ro.location],
        ["Duration", ro.duration],
        ["Work Mode", ro.work_mode]
      ].forEach(([k, v]) => {
        const row = document.createElement("div");
        row.className = "jd-kv-row";
        row.innerHTML = `<span class="jd-kv-key"></span><span class="jd-kv-val"></span>`;
        row.querySelector(".jd-kv-key").textContent = k;
        row.querySelector(".jd-kv-val").textContent = v || "Not specified";
        roEl.appendChild(row);
      });

      // 2. Required Skills
      const reqEl = $("jd-required-skills");
      reqEl.innerHTML = "";
      const rs = data.required_skills || {};
      renderSkillGroup(reqEl, "Programming Languages", rs.programming_languages);
      renderSkillGroup(reqEl, "Technical Skills", rs.technical_skills);
      renderSkillGroup(reqEl, "Frameworks & Libraries", rs.frameworks_and_libraries);
      renderSkillGroup(reqEl, "Tools & Technologies", rs.tools_and_technologies);
      renderSkillGroup(reqEl, "Education", rs.educational_qualifications);
      if (rs.required_experience && rs.required_experience !== "Not specified") {
        const exp = document.createElement("p");
        exp.className = "jd-exp-note";
        exp.textContent = `Experience: ${rs.required_experience}`;
        reqEl.appendChild(exp);
      }
      if (!reqEl.children.length) {
        reqEl.innerHTML = `<p class="muted">No specific required skills listed.</p>`;
      }

      // 3. Preferred Skills
      const prefEl = $("jd-preferred-skills");
      prefEl.innerHTML = "";
      renderSkillGroup(prefEl, "Optional / Good to Have", rs.preferred_skills);
      if (!prefEl.children.length) {
        prefEl.innerHTML = `<p class="muted">No optional or preferred skills listed.</p>`;
      }

      // 4-6. Lists
      renderBulletList($("jd-responsibilities"), data.responsibilities, "No responsibilities extracted.");
      renderBulletList($("jd-app-requirements"), data.application_requirements, "No specific submission requirements listed.");
      renderBulletList($("jd-instructions"), data.important_instructions, "No special instructions detected.");

      // 7. External Application Forms
      const formsEl = $("jd-forms-list");
      formsEl.innerHTML = "";
      assistCard.hidden = true;
      const forms = data.external_application_forms || [];

      if (!forms.length) {
        formsEl.innerHTML = `<p class="muted">No external application form was detected in this job description.</p>`;
      } else {
        forms.forEach((form) => {
          const item = document.createElement("div");
          item.className = "jd-form-item";

          const info = document.createElement("div");
          info.className = "jd-form-info";
          const title = document.createElement("strong");
          title.textContent = form.portal_name || "Application Form";
          if (!form.verified) {
            const badge = document.createElement("span");
            badge.className = "jd-unverified-badge";
            badge.textContent = "Unverified URL";
            title.appendChild(badge);
          }
          const purpose = document.createElement("p");
          purpose.className = "muted";
          purpose.textContent = form.purpose || "";
          const urlText = document.createElement("code");
          urlText.className = "jd-form-url";
          urlText.textContent = form.url;

          info.appendChild(title);
          info.appendChild(purpose);
          info.appendChild(urlText);

          const actions = document.createElement("div");
          actions.className = "jd-form-actions";

          if (form.verified) {
            const openLink = document.createElement("a");
            openLink.href = form.url;
            openLink.target = "_blank";
            openLink.rel = "noopener noreferrer";
            openLink.className = "btn-secondary btn-sm";
            openLink.textContent = "Open Application Form";
            actions.appendChild(openLink);
          }

          const assistBtn = document.createElement("button");
          assistBtn.type = "button";
          assistBtn.className = "btn-primary btn-sm";
          assistBtn.textContent = "Help Me Fill This Form";
          assistBtn.addEventListener("click", () => handleFormAssist(form, assistBtn));
          actions.appendChild(assistBtn);

          item.appendChild(info);
          item.appendChild(actions);
          formsEl.appendChild(item);
        });
      }

      resultsContainer.hidden = false;
    }

    async function handleFormAssist(form, btn) {
      const originalText = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Generating...";
      try {
        const res = await window.PebbleAPI.generateFormAnswers({
          job_description: lastExtractedJd,
          form_url: form.url,
          form_name: form.portal_name || "Application Form"
        });

        const missingEl = $("jd-missing-info");
        if (res.missing_information && res.missing_information.length) {
          missingEl.hidden = false;
          missingEl.innerHTML = `<strong>Missing from your resume/profile:</strong> ${res.missing_information.join(", ")}`;
        } else {
          missingEl.hidden = true;
        }

        const listEl = $("jd-suggestions-list");
        listEl.innerHTML = "";
        (res.suggestions || []).forEach((s) => {
          const card = document.createElement("div");
          card.className = "jd-suggestion-item";

          const header = document.createElement("div");
          header.className = "jd-suggestion-head";
          const label = document.createElement("strong");
          label.textContent = s.field_name;
          const copyBtn = document.createElement("button");
          copyBtn.type = "button";
          copyBtn.className = "btn-ghost btn-sm";
          copyBtn.textContent = "Copy";

          const textarea = document.createElement("textarea");
          textarea.rows = s.suggested_answer && s.suggested_answer.length > 90 ? 3 : 2;
          textarea.value = s.suggested_answer || "";
          textarea.placeholder = s.note || "Not found in resume — enter manually";

          copyBtn.addEventListener("click", async () => {
            await navigator.clipboard.writeText(textarea.value);
            copyBtn.textContent = "Copied!";
            setTimeout(() => { copyBtn.textContent = "Copy"; }, 1500);
          });

          header.appendChild(label);
          header.appendChild(copyBtn);
          card.appendChild(header);
          card.appendChild(textarea);
          listEl.appendChild(card);
        });

        const copyAllBtn = $("jd-copy-all-btn");
        if (copyAllBtn) {
          copyAllBtn.onclick = async () => {
            const items = Array.from(listEl.querySelectorAll(".jd-suggestion-item"));
            const formatted = items
              .map((item) => {
                const field = item.querySelector("strong")?.textContent || "";
                const val = item.querySelector("textarea")?.value.trim() || "";
                return `${field}:\n${val || "[Not provided]"}`;
              })
              .join("\n\n");
            await navigator.clipboard.writeText(formatted);
            copyAllBtn.textContent = "Copied All!";
            setTimeout(() => { copyAllBtn.textContent = "Copy All Answers"; }, 1500);
          };
        }

        assistCard.hidden = false;
        assistCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
      } catch (err) {
        statusEl.textContent = err.message || "Could not generate form answers.";
      } finally {
        btn.disabled = false;
        btn.textContent = originalText;
      }
    }

    analyzeBtn.addEventListener("click", async () => {
      const text = textInput.value.trim();
      if (!text && !selectedImageFile) {
        statusEl.textContent = "Please paste a job description or upload a screenshot.";
        return;
      }

      analyzeBtn.disabled = true;
      analyzeBtn.textContent = "Analyzing...";
      statusEl.textContent = selectedImageFile
        ? "Extracting text from screenshot and analyzing..."
        : "Analyzing job description...";

      try {
        const result = await window.PebbleAPI.analyzeJobDescription({
          text,
          imageFile: selectedImageFile
        });
        renderAnalysis(result);
        statusEl.textContent = "Analysis complete.";
      } catch (err) {
        statusEl.textContent = err.message || "Failed to analyze job description.";
      } finally {
        analyzeBtn.disabled = false;
        analyzeBtn.textContent = "Analyze Job Description";
      }
    });
  }

  // =========================================================
  // COLD OUTREACH AGENT
  // =========================================================
  function initColdOutreach() {
    const createBtn = $("co-create-btn");
    const statusEl = $("co-status");
    const analyticsCard = $("co-analytics-card");
    const analyticsGrid = $("co-analytics-grid");
    const prospectsCard = $("co-prospects-card");
    const prospectsList = $("co-prospects-list");
    const draftCard = $("co-draft-card");
    const draftSubject = $("co-draft-subject");
    const draftBody = $("co-draft-body");
    const draftReason = $("co-draft-reason");
    const saveDraftBtn = $("co-save-draft-btn");
    const approveSendBtn = $("co-approve-send-btn");
    const draftStatus = $("co-draft-status");

    if (!createBtn) return;

    let activeCampaignId = null;
    let activeDraftId = null;

    async function loadCampaignData(campaignId) {
      try {
        const [analytics, prospects] = await Promise.all([
          window.PebbleAPI.getOutreachAnalytics(campaignId),
          window.PebbleAPI.getOutreachProspects(campaignId)
        ]);
        analyticsCard.hidden = false;
        analyticsGrid.innerHTML = [
          ["Prospects Discovered", analytics.prospects_discovered],
          ["Companies Researched", analytics.companies_researched],
          ["Public Contacts Found", analytics.public_contacts_found],
          ["Emails Generated", analytics.emails_generated],
          ["Emails Sent", analytics.emails_sent]
        ].map(([k, v]) => `<div class="jd-kv-row"><span class="jd-kv-key">${k}</span><span class="jd-kv-val">${v}</span></div>`).join("");

        prospectsCard.hidden = false;
        prospectsList.innerHTML = "";
        if (!prospects.length) {
          prospectsList.innerHTML = `<p class="muted">Discovery is running or no prospects found yet. Refresh in a few seconds.</p>`;
          return;
        }
        prospects.forEach((p) => {
          const row = document.createElement("div");
          row.className = "jd-form-item";
          row.innerHTML = `
            <div class="jd-form-info">
              <strong>${p.company_name}</strong>
              <p class="muted">${p.website} • ${p.internship_status} • Status: ${p.status}${p.match_score != null ? ` • Match: ${p.match_score}/100` : ""}</p>
              <p class="muted">${p.contact_email ? `Contact: ${p.contact_email} (${p.contact_confidence})` : `Careers/Contact: ${p.careers_url || p.website}`}</p>
            </div>
            <div class="jd-form-actions"></div>
          `;
          const actions = row.querySelector(".jd-form-actions");

          const resBtn = document.createElement("button");
          resBtn.type = "button";
          resBtn.className = "btn-secondary btn-sm";
          resBtn.textContent = "Research & Match";
          resBtn.onclick = async () => {
            resBtn.disabled = true;
            resBtn.textContent = "Researching...";
            try {
              await window.PebbleAPI.researchOutreachProspect(p.id);
              await loadCampaignData(activeCampaignId);
            } finally {
              resBtn.disabled = false;
              resBtn.textContent = "Research & Match";
            }
          };

          const genBtn = document.createElement("button");
          genBtn.type = "button";
          genBtn.className = "btn-primary btn-sm";
          genBtn.textContent = "Generate Email";
          genBtn.onclick = async () => {
            genBtn.disabled = true;
            genBtn.textContent = "Generating...";
            try {
              const d = await window.PebbleAPI.generateOutreachEmail(p.id);
              activeDraftId = d.id;
              draftSubject.value = d.subject || "";
              draftBody.value = d.body || "";
              draftReason.textContent = d.personalization_reason || "";
              draftCard.hidden = false;
              draftCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
              await loadCampaignData(activeCampaignId);
            } catch (err) {
              statusEl.textContent = err.message || "Failed to generate email.";
            } finally {
              genBtn.disabled = false;
              genBtn.textContent = "Generate Email";
            }
          };

          actions.appendChild(resBtn);
          actions.appendChild(genBtn);
          prospectsList.appendChild(row);
        });
      } catch (err) {
        statusEl.textContent = err.message || "Could not load campaign data.";
      }
    }

    createBtn.addEventListener("click", async () => {
      const name = $("co-name").value.trim();
      const objective = $("co-objective").value.trim();
      if (!name || !objective) {
        statusEl.textContent = "Campaign name and objective are required.";
        return;
      }
      createBtn.disabled = true;
      statusEl.textContent = "Creating campaign and starting discovery...";
      try {
        const c = await window.PebbleAPI.createOutreachCampaign({
          campaign_name: name,
          objective,
          target_location: $("co-location").value.trim() || null,
          preferred_technologies: $("co-tech").value.trim() || null,
          max_prospects: parseInt($("co-max").value, 10) || 10
        });
        activeCampaignId = c.id;
        await window.PebbleAPI.discoverOutreachProspects(c.id);
        statusEl.textContent = "Discovery started! Loading prospects...";
        setTimeout(() => loadCampaignData(c.id), 3000);
      } catch (err) {
        statusEl.textContent = err.message || "Failed to create campaign.";
      } finally {
        createBtn.disabled = false;
      }
    });

    saveDraftBtn.addEventListener("click", async () => {
      if (!activeDraftId) return;
      await window.PebbleAPI.updateOutreachDraft(activeDraftId, {
        subject: draftSubject.value,
        body: draftBody.value
      });
      draftStatus.textContent = "Draft saved.";
    });

    approveSendBtn.addEventListener("click", async () => {
      if (!activeDraftId) return;
      approveSendBtn.disabled = true;
      draftStatus.textContent = "Approving and sending via Gmail...";
      try {
        await window.PebbleAPI.updateOutreachDraft(activeDraftId, {
          subject: draftSubject.value,
          body: draftBody.value
        });
        await window.PebbleAPI.approveOutreachDraft(activeDraftId);
        await window.PebbleAPI.sendOutreachDraft(activeDraftId);
        draftStatus.textContent = "Sent via Gmail!";
        await loadCampaignData(activeCampaignId);
      } catch (err) {
        draftStatus.textContent = err.message || "Failed to send.";
      } finally {
        approveSendBtn.disabled = false;
      }
    });
  }

  init();
})();
